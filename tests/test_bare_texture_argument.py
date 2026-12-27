"""An unresolved bare texture argument is left unset (stdlib unittest).

The CPU compiler (eb7fa907) and engine 2.0.0-pre.27 accept `blendTex: a` when
no let binds `a`: the token is a surface name the chain may never write, so the
parameter stays unset instead of becoming a surface marker or a compile error.
Python wrongly reported `must be a surface reference`. `none` and `inputTex`
keep their own lowering, quoted strings and `let`-bound values are still
rejected, `s0`..`s7` are still rejected, and `a()` stays an unknown effect.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import render_dsl

HEADER = "search synth, mixer\nseed 7\n"


def _compile(*statements):
    source = "\n".join((HEADER.rstrip("\n"), *statements, "render(o0)"))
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


if __name__ == "__main__":
    unittest.main()
