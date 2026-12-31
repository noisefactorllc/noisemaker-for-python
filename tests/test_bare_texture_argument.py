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

    def test_bare_texture_alias_beside_a_similarly_named_binding_binds_like_the_direct_ref(self):
        # `t` is an alias of the surface `o4`; `t0`, `t1` and `tag` are separate
        # bindings whose names prefix-extend `t`. A prefix or substring match on
        # the bare token would select one of them (or the wrong `oN`), so the
        # selection is pinned against the same program written with the direct
        # reference `blendTex: o4`.
        header = "search synth, mixer\nseed 7\n"
        prefix = (
            "let t0 = o0",
            "let tag = o1",
            "let t1 = o1",
            "let t = o4",
            "solid(color: #ff0000).write(o0)",
            "solid(color: #0000ff).write(o1)",
            "solid(color: #00ff00).write(o4)",
        )
        alias = _compile(
            *prefix,
            "noise().blendMode(blendTex: t).write(o2)",
            header=header,
        )
        direct = _compile(
            *prefix[:-1],
            "solid(color: #00ff00).write(o4)",
            "noise().blendMode(blendTex: o4).write(o2)",
            header=header,
        )
        self.assertEqual(
            _effect_steps(alias)[-1]["surfaces"],
            _effect_steps(direct)[-1]["surfaces"],
        )
        self.assertEqual(_effect_steps(alias)[-1]["surfaces"]["blendTex"], ("surface", "o4"))
        # Rendering agrees too: the alias frame must equal the direct frame and
        # differ from the frame that would come from the colliding `t0`.
        source = header + "\n".join(prefix) + "\n%s\nrender(o2)\n"
        rendered_alias = render_dsl(source % "noise().blendMode(blendTex: t).write(o2)", width=8, height=8).to_rgba8()
        rendered_direct = render_dsl(source % "noise().blendMode(blendTex: o4).write(o2)", width=8, height=8).to_rgba8()
        rendered_collision = render_dsl(source % "noise().blendMode(blendTex: t0).write(o2)", width=8, height=8).to_rgba8()
        self.assertEqual(rendered_alias, rendered_direct)
        self.assertNotEqual(rendered_alias, rendered_collision)

    def test_overlong_padded_texture_argument_is_a_located_error(self):
        # The digit cap holds in the argument position too: a padded run past
        # 4300 digits is rejected rather than collapsing to `o0`, while a
        # 4300-digit padded `o7` still binds verbatim under its own name.
        longest = "o" + "0" * 4299 + "7"
        step = _effect_steps(_compile(f"noise().blendMode(blendTex: {longest}).write(o0)"))[-1]
        self.assertEqual(step["surfaces"]["blendTex"], ("surface", longest))
        for token in ("o" + "0" * 4300 + "8", "o" + "0" * 5000):
            with self.subTest(digits=len(token) - 1):
                with self.assertRaises(DslError) as caught:
                    _compile(f"noise().blendMode(blendTex: {token}).write(o0)")
                self.assertIn("o0 through o7", str(caught.exception))
                self.assertGreater(caught.exception.column, 1)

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

    def test_padded_surface_ref_never_leaks_a_bare_value_error(self):
        # A digit run past the reference cap is a located DSL error, not a bare
        # ValueError, and that holds when a host lowers the int() string
        # conversion budget below the 4300 the parser used to hardcode. The
        # cap itself is the pre-existing surface-ref contract, so the over-long
        # padded run is rejected rather than canonicalised to `o0`.
        original = sys.get_int_max_str_digits()
        try:
            for budget in (0, 640, 4300):
                sys.set_int_max_str_digits(budget)
                for digits in (4301, 5000):
                    token = "o" + "0" * digits + "8"
                    with self.subTest(budget=budget, digits=digits):
                        with self.assertRaises(DslError) as caught:
                            _compile(f"noise().write({token})")
                        self.assertIn("Surface reference must be o0 through o7", str(caught.exception))
                        # DslError subclasses SyntaxError, so `not isinstance(...,
                        # ValueError)` would hold for any DslError and never fail.
                        # Assert the contract the guard owes callers instead: the
                        # failure is located, and the message carries that location.
                        self.assertIsInstance(caught.exception, DslError)
                        self.assertGreater(caught.exception.column, 1)
                        self.assertIn(
                            f":{caught.exception.line}:{caught.exception.column}:",
                            str(caught.exception),
                        )
                    # Zero padding in front of a digit is a spelling difference
                    # only, so a run inside the cap resolves verbatim even when
                    # the host budget would reject int() on the whole run.
                    token = "o" + "0" * 900 + "7"
                    with self.subTest(budget=budget, padded_in_range=True):
                        written = [
                            step.get("surface")
                            for chain in _compile(f"noise().write({token})")["chains"]
                            for step in chain["steps"]
                            if step["kind"] == "write"
                        ]
                        self.assertEqual(written, [token])
        finally:
            sys.set_int_max_str_digits(original)

    def test_padded_keyword_ref_matches_a_padded_write_target(self):
        # The keyword spelling and the write target must agree on the verbatim
        # name at a host-lowered digit budget: both keep `o007`, neither
        # canonicalises it to `o7` (which a second chain owns here).
        original = sys.get_int_max_str_digits()
        try:
            sys.set_int_max_str_digits(640)
            program = _compile(
                "noise().write(o007)",
                "noise().blendMode(blendTex: o007).write(o0)",
            )
        finally:
            sys.set_int_max_str_digits(original)
        written = [step.get("surface") for chain in program["chains"] for step in chain["steps"] if step["kind"] == "write"]
        self.assertEqual(written, ["o007", "o0"])
        self.assertEqual(_effect_steps(program)[-1]["surfaces"]["blendTex"], ("surface", "o007"))

    def test_padded_refs_render_the_same_as_their_canonical_spelling(self):
        # Padding is only a spelling difference as far as rendering goes: a
        # program written entirely in `o007` must produce the same pixels as the
        # same program written in `o7`, at both the default and the floor budget.
        def render(name, budget):
            previous = sys.get_int_max_str_digits()
            try:
                sys.set_int_max_str_digits(budget)
                source = (
                    f"{HEADER}noise().write({name})\n"
                    f"noise().blendMode(blendTex: {name}).write(o0)\nrender(o0)\n"
                )
                return render_dsl(source, width=8, height=8).to_rgba8()
            finally:
                sys.set_int_max_str_digits(previous)

        for budget in (0, 640):
            with self.subTest(budget=budget):
                padded = render("o007", budget)
                canonical = render("o7", budget)
                self.assertEqual(len(padded), 8 * 8 * 4)
                self.assertEqual(padded, canonical)

    def test_render_target_position_holds_at_a_lowered_digit_budget(self):
        # The write target, the keyword argument and the render() target all
        # consume a surface ref, and each must survive a host budget low enough
        # that converting the padded run would raise on its own. Padding in front
        # of an in-range digit is a spelling difference only; padding in front of
        # an out-of-range digit stays a located error in every position.
        original = sys.get_int_max_str_digits()
        try:
            for budget in (0, 640):
                sys.set_int_max_str_digits(budget)
                good, bad = "o" + "0" * 900 + "7", "o" + "0" * 900 + "8"
                with self.subTest(budget=budget, position="render"):
                    program = compile_dsl(
                        f"{HEADER}noise().write({good})\nrender({good})\n",
                        renderer._meta()["effects"],
                    )
                    self.assertEqual(program["render_surface"], good)
                with self.subTest(budget=budget, position="render_out_of_range"):
                    with self.assertRaises(DslError) as caught:
                        _compile("noise().write(o0)", f"render({bad})", header=HEADER)
                    self.assertIn("o0 through o7", str(caught.exception))
                with self.subTest(budget=budget, position="write_out_of_range"):
                    with self.assertRaises(DslError) as caught:
                        _compile(f"noise().write({bad})")
                    self.assertIn("o0 through o7", str(caught.exception))
        finally:
            sys.set_int_max_str_digits(original)

    def test_migration_revision_never_leaks_a_digit_budget_error(self):
        # `migration <digits>` is range-checked the same way: a run past the digit
        # cap is a located P013-style error rather than a bare ValueError, and a
        # padded spelling inside the cap still reaches its revision, whatever the
        # host's budget is.
        original = sys.get_int_max_str_digits()
        try:
            for budget in (0, 640):
                sys.set_int_max_str_digits(budget)
                for revision in ("9" * 5000, "0" * 4300 + "4294967296"):
                    with self.subTest(budget=budget, digits=len(revision)):
                        with self.assertRaises(DslError) as caught:
                            _compile("noise().write(o0)", header=HEADER + f"migration {revision}\n")
                        self.assertIn("migration revision must be a whole number", str(caught.exception))
                # Zero padding ahead of an in-range revision is a spelling
                # difference only, so a padded maximum still resolves.
                for padded, value in (("0" * 600 + "1", 1), ("0" * 4290 + "4294967295", 4294967295)):
                    with self.subTest(budget=budget, value=value):
                        program = _compile("noise().write(o0)", header=HEADER + f"migration {padded}\n")
                        self.assertEqual(program["migration"], value)
        finally:
            sys.set_int_max_str_digits(original)


if __name__ == "__main__":
    unittest.main()
