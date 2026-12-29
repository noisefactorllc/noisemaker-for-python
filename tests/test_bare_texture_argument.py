"""An unresolved bare texture argument is left unset (stdlib unittest).

The CPU compiler (eb7fa907) and engine 2.0.0-pre.27 accept `blendTex: a` when
no let binds `a`: the token is a surface name the chain may never write, so the
parameter stays unset instead of becoming a surface marker or a compile error.
Python wrongly reported `must be a surface reference`. `none` and `inputTex`
keep their own lowering, quoted strings and `let`-bound values are still
rejected, `s0`..`s7` are still rejected, and `a()` stays an unknown effect.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import render_dsl

HEADER = "search synth, mixer\nseed 7\n"


def _compile(*statements, header=HEADER):
    source = "\n".join((header.rstrip("\n"), *statements, "render(o0)"))
    return compile_dsl(f"{source}\n", renderer._meta()["effects"])


def _effect_steps(program):
    return [step for chain in program["chains"] for step in chain["steps"] if step["kind"] == "effect"]


def _render(blend_tex):
    source = (
        f"{HEADER}noise().blendMode(blendTex: {blend_tex}).write(o0)\nrender(o0)\n"
    )
    return render_dsl(source, width=16, height=16).to_rgba8()


class BareTextureArgumentTest(unittest.TestCase):
    def test_inline_bare_texture_argument_compiles_unset(self):
        program = _compile("noise().blendMode(blendTex: a).write(o0)")
        steps = _effect_steps(program)
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise", "mixer/blendMode"])
        self.assertEqual(steps[0]["params"]["seed"], 8)
        self.assertNotIn("blendTex", steps[1]["surfaces"])

    def test_let_bare_texture_argument_compiles_unset(self):
        program = _compile("let c = blendMode(blendTex: a)", "noise().c().write(o0)")
        steps = _effect_steps(program)
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise", "mixer/blendMode"])
        self.assertEqual(steps[0]["params"]["seed"], 8)
        self.assertNotIn("blendTex", steps[1]["surfaces"])

    def test_bare_and_none_render_identically(self):
        bare = _render("a")
        unset = _render("none")
        self.assertEqual(len(bare), 16 * 16 * 4)
        self.assertEqual(bare, unset)

    def test_none_and_input_tex_keep_their_lowering(self):
        unbound = _effect_steps(_compile("noise().blendMode(blendTex: none).write(o0)"))[1]
        self.assertNotIn("blendTex", unbound["surfaces"])
        current = _effect_steps(_compile("noise().blendMode(blendTex: inputTex).write(o0)"))[1]
        self.assertEqual(current["surfaces"]["blendTex"], "@current")

    def test_surface_slots_stay_rejected(self):
        for slot in ("s0", "s1", "s7"):
            with self.subTest(slot=slot):
                with self.assertRaises(DslError) as caught:
                    _compile(f"noise().blendMode(blendTex: {slot}).write(o0)")
                self.assertIn('Parameter "blendTex" must be a surface reference', str(caught.exception))

    def test_bare_tokens_that_name_effects_are_left_unset(self):
        # A bare token that happens to be an effect name is still a surface
        # name here, not a producer reference, so it stays unset.
        for token in ("noise", "blur", "blendTex", "s8", "s09"):
            with self.subTest(token=token):
                steps = _effect_steps(_compile(f"noise().blendMode(blendTex: {token}).write(o0)"))
                self.assertEqual([step["effect_id"] for step in steps], ["synth/noise", "mixer/blendMode"])
                self.assertNotIn("blendTex", steps[1]["surfaces"])

    def test_bare_token_bound_later_to_a_surface_is_a_real_reference(self):
        # The bare-token rule only covers names no let binds. Once `a` holds a
        # written surface, `blendTex: a` must resolve to that surface.
        steps = _effect_steps(_compile("let c = blendMode(blendTex: a)", "let a = noise()", "noise().c().write(o0)"))
        self.assertIn("blendTex", steps[-1]["surfaces"])
        self.assertEqual(steps[-1]["surfaces"]["blendTex"], ("surface", "inline:0"))

    def test_written_surface_name_used_as_texture_binds_the_surface(self):
        steps = _effect_steps(_compile("noise().write(o0)", "noise().blendMode(blendTex: o0).write(o1)"))
        self.assertEqual(steps[-1]["surfaces"]["blendTex"], ("surface", "o0"))

    def test_bare_token_stays_unset_beside_a_step_id_in_either_order(self):
        # A bare token is not a marker, so it must not displace or depend on the
        # step's `_id`: both argument orders keep `blendTex` unset and still give
        # the step its state key.
        for args in ('blendTex: a, _id: "k"', '_id: "k", blendTex: a'):
            with self.subTest(args=args):
                steps = _effect_steps(_compile(f"noise().blendMode({args}).write(o0)"))
                self.assertEqual(steps[-1]["effect_id"], "mixer/blendMode")
                self.assertNotIn("blendTex", steps[-1]["surfaces"])
                self.assertEqual(steps[-1]["state_key"], "id_k@mixer.blendMode")

    def test_bare_token_bound_by_a_later_value_let_is_still_rejected(self):
        # The bare-token rule covers names no let binds at all; a value let
        # declared after the use still makes the token a non-surface value.
        with self.assertRaises(DslError) as caught:
            _compile("let c = blendMode(blendTex: a)", "let a = 3", "noise().c().write(o0)")
        self.assertIn('Parameter "blendTex" must be a surface reference', str(caught.exception))

    def test_quoted_bare_texture_argument_still_errors(self):
        with self.assertRaises(DslError) as caught:
            _compile('noise().blendMode(blendTex: "a").write(o0)')
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("String literal not allowed for surface parameter 'blendTex'", str(caught.exception))

    def test_let_bound_value_is_still_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = 3", "let c = blendMode(blendTex: a)", "noise().c().write(o0)")
        self.assertIn('Parameter "blendTex" must be a surface reference', str(caught.exception))

    def test_bare_value_binding_is_still_rejected(self):
        with self.assertRaises(DslError):
            _compile("let c = a", "noise().c().write(o0)")

    def test_called_bare_token_is_an_unknown_effect(self):
        with self.assertRaises(DslError) as caught:
            _compile("noise().blendMode(blendTex: a()).write(o0)")
        self.assertIn('Unknown effect "a"', str(caught.exception))

    def test_recursive_argument_cycle_is_preserved(self):
        with self.assertRaises(DslError) as caught:
            _compile("let c = blendMode(blendTex: c)", "noise().c().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: c -> c", str(caught.exception))

    def test_written_surface_range_stops_at_o7(self):
        # A bare token is any name no let binds (`s8`, `zz`); a token that parses
        # as a written surface is range-checked, so o7 binds and o8 does not.
        last = _effect_steps(_compile("noise().blendMode(blendTex: o7).write(o0)"))[-1]
        self.assertEqual(last["surfaces"]["blendTex"], ("surface", "o7"))
        with self.assertRaises(DslError) as caught:
            _compile("noise().blendMode(blendTex: o8).write(o0)")
        self.assertIn("must be o0 through o7", str(caught.exception))

    def test_bare_token_beside_a_written_surface_keeps_its_own_lowering(self):
        # One surface argument binds, the other stays an unset bare token: the
        # lowering is per argument, not per call.
        program = _compile("noise().alphaMask(baseTex: a, blendTex: o0).write(o0)")
        blend = _effect_steps(program)[-1]
        self.assertEqual(blend["effect_id"], "mixer/alphaMask")
        self.assertNotIn("baseTex", blend["surfaces"])
        self.assertEqual(blend["surfaces"]["blendTex"], ("surface", "o0"))

    def test_surface_alias_binds_the_surface_in_a_filter_texture(self):
        program = _compile(
            "let a = o0",
            "noise().lighting(heightTex: a).write(o0)",
            header="search synth, mixer, filter\nseed 7\n",
        )
        self.assertEqual(_effect_steps(program)[-1]["surfaces"]["heightTex"], ("surface", "o0"))

    def test_uncalled_partial_as_texture_is_an_inline_chain(self):
        # `let t = noise(seed: 3)` then `blendTex: t` expands the partial inline
        # and keeps its explicit seed, rather than treating `t` as a bare token.
        program = _compile("let t = noise(seed: 3)", "noise().blendMode(blendTex: t).write(o0)")
        blend = _effect_steps(program)[-1]
        inline = blend["surfaces"]["blendTex"]
        self.assertEqual(inline[0], "surface")
        chains = blend.get("inlineChains") or ()
        seeds = [
            step["params"]["seed"]
            for chain in chains
            for step in chain["chain"]["steps"]
            if step["kind"] == "effect"
        ]
        self.assertEqual(seeds, [3.0])


if __name__ == "__main__":
    unittest.main()
