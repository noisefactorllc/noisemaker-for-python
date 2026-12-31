"""Calling a bare-name effect alias (`let a = noise` then `a()`) resolves to the
effect, never to an unknown effect named after the alias (stdlib unittest)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.dsl.error import DslError

HEADER = "search synth\nseed 7\n"


def _compile(body, header=HEADER):
    return compile_dsl(f"{header}{body}\nrender(o0)\n", renderer._meta()["effects"])


def _effect_steps(body):
    program = _compile(body)
    return [step for chain in program["chains"] for step in chain["steps"] if step["kind"] == "effect"]


class BareAliasCallTest(unittest.TestCase):
    def test_bare_alias_call_compiles_to_the_effect(self):
        steps = _effect_steps("let a = noise\nlet d = a()\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])

    def test_seed_matches_the_engine_draw(self):
        alias_seed = _effect_steps("let a = noise\nlet d = a()\nd().write(o0)")[0]["params"]["seed"]
        direct_seed = _effect_steps("let d = noise()\nd().write(o0)")[0]["params"]["seed"]
        partial_seed = _effect_steps("let a = noise()\nlet d = a()\nd().write(o0)")[0]["params"]["seed"]
        self.assertEqual(alias_seed, direct_seed)
        self.assertEqual(alias_seed, partial_seed)
        self.assertEqual(alias_seed, 50)

    def test_bare_name_does_not_count_as_a_declaration(self):
        # `let d = noise` binds an alias; only the `noise()` call draws. Counting
        # the bare name as a call would shift these seeds to 49 and 47.
        bare = _effect_steps("let d = noise\nlet d = noise()\nd().write(o0)")
        prefixed = _effect_steps("let a = noise()\nlet d = noise\nlet d = noise()\nd().write(o0)")
        self.assertEqual([step["params"]["seed"] for step in bare], [50])
        self.assertEqual([step["params"]["seed"] for step in prefixed], [71])

    def test_alias_of_an_alias_still_resolves(self):
        # `let b = a` copies the alias binding, so `b()` must reach the effect
        # rather than becoming an unknown effect named `b`.
        steps = _effect_steps("let a = noise\nlet b = a\nlet d = b()\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])

    def test_alias_survives_a_later_value_rebinding_the_effect_name(self):
        # `let noise = 5` binds a value, not an effect, so the earlier alias
        # `a` still names the built-in `synth/noise`.
        steps = _effect_steps("let a = noise\nlet noise = 5\nlet d = a()\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])

    def test_alias_draws_the_same_seeds_as_the_equivalent_partial(self):
        # Each `a()` use is its own declaration, exactly like `noise()`.
        alias = _effect_steps(
            "let a = noise\nlet d = a()\nd().write(o0)\nlet e = a()\ne().write(o1)"
        )
        partial = _effect_steps(
            "let d = noise()\nd().write(o0)\nlet e = noise()\ne().write(o1)"
        )
        self.assertEqual([step["params"]["seed"] for step in alias], [50, 78])
        self.assertEqual([step["params"]["seed"] for step in alias], [step["params"]["seed"] for step in partial])

    def test_later_surface_binding_replaces_the_bare_alias(self):
        # The alias only forwards until a later `let` binds the same name to a
        # written surface; then `blendTex: a` is that surface, not `noise`.
        program = _compile(
            "let a = noise\nlet a = o0\nnoise().blendMode(blendTex: a).write(o1)",
            header="search synth, mixer\nseed 7\n",
        )
        steps = [step for chain in program["chains"] for step in chain["steps"] if step["kind"] == "effect"]
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise", "mixer/blendMode"])
        self.assertEqual(steps[1]["surfaces"]["blendTex"], ("surface", "o0"))

    def test_called_alias_keeps_explicit_arguments(self):
        steps = _effect_steps("let a = noise\nlet d = a(scaleX: 2)\nd().write(o0)")
        self.assertEqual(steps[0]["effect_id"], "synth/noise")
        self.assertEqual(steps[0]["params"]["scaleX"], 2)
        self.assertIn("scaleX", steps[0]["explicit_params"])

    def test_explicit_override_still_wins(self):
        steps = _effect_steps("let a = noise\nlet d = a(seed: 3)\nd().write(o0)")
        self.assertEqual(steps[0]["effect_id"], "synth/noise")
        self.assertEqual(steps[0]["params"]["seed"], 3)
        self.assertEqual(steps[0]["explicit_params"], ["seed"])

    def test_alias_chain_of_four_links_still_resolves(self):
        # Each extra link copies the alias: the chain resolves to `synth/noise`
        # and draws exactly what the one-link alias draws, in both call shapes.
        chain = "let a = noise\nlet b = a\nlet c = b\nlet d = c\n"
        for tail in ("d().write(o0)", "let e = d()\ne().write(o0)"):
            with self.subTest(tail=tail):
                steps = _effect_steps(chain + tail)
                one = _effect_steps("let a = noise\n" + tail.replace("d()", "a()"))
                self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])
                self.assertEqual([step["params"]["seed"] for step in steps], [step["params"]["seed"] for step in one])

    def test_alias_copy_survives_rebinding_its_own_name(self):
        # `b` captured the alias; `let a = 5` rebinds `a` only, so `b()` still
        # reaches `synth/noise` and draws the same seed as a direct call.
        steps = _effect_steps("let a = noise\nlet b = a\nlet a = 5\nlet d = b()\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])
        self.assertEqual(steps[0]["params"]["seed"], 50)

    def test_rebinding_the_alias_to_a_value_makes_calls_uncallable(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = noise\nlet a = 3\na().write(o0)")
        self.assertIn('Binding "a" is not callable', str(caught.exception))

    def test_self_referential_alias_reports_an_automation_cycle(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = a\na().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: a -> a", str(caught.exception))

    def test_two_call_names_of_one_alias_draw_independent_seeds(self):
        # `a` and `b` copy one alias: each call is its own declaration and draws
        # the same seeds as two direct `noise()` calls, not one shared seed.
        steps = _effect_steps("let a = noise\nlet b = a\na().write(o0)\nb().write(o1)")
        direct = _effect_steps("noise().write(o0)\nnoise().write(o1)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise", "synth/noise"])
        self.assertEqual([step["params"]["seed"] for step in steps], [8, 22])
        self.assertEqual([step["params"]["seed"] for step in steps], [step["params"]["seed"] for step in direct])

    def test_alias_name_is_not_a_texture_reference(self):
        # A bare alias names an effect, not a surface: passing it to a texture
        # parameter is rejected instead of becoming a surface marker.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = noise\nnoise().blendMode(blendTex: a).write(o0)",
                header="search synth, mixer\nseed 7\n",
            )
        self.assertIn('Parameter "blendTex" must be a surface reference', str(caught.exception))

    def test_forward_alias_is_rejected_not_silently_rebound(self):
        # Bindings are resolved when declared, so an alias naming a binding that
        # does not exist yet is reported instead of resolving through the later
        # `let b` (which would make the order of `let`s meaningless).
        with self.assertRaises(DslError) as caught:
            _compile("let a = b\nlet noise = a\nnoise().write(o0)")
        self.assertIn("Variable used before assignment: 'b'", str(caught.exception))

    def test_padded_surface_ref_alias_keeps_the_verbatim_name(self):
        # Zero-padded surface refs stay verbatim, so an alias of `o00` binds
        # `o00` and never the canonical `o0` (which a separate chain writes).
        program = _compile("let a = o00\nnoise().write(o00)\nnoise().lighting(heightTex: a).write(o0)",
                           header="search synth, filter\nseed 7\n")
        marker = [s for ch in program["chains"] for s in ch["steps"]
                  if s["kind"] == "effect" and "heightTex" in s.get("surfaces", {})][-1]
        self.assertEqual(marker["surfaces"]["heightTex"], ("surface", "o00"))
        written = [s.get("surface") for ch in program["chains"] for s in ch["steps"] if s["kind"] == "write"]
        self.assertEqual(written, ["o00", "o0"])

    def test_alias_chain_past_the_parser_recursion_guard_still_resolves(self):
        # Hundreds of alias links must not fall out as an unknown effect: the
        # walk is iterative per link and each link copies the alias binding.
        depth = 400
        chain = "let a0 = noise\n" + "".join(f"let a{i} = a{i - 1}\n" for i in range(1, depth + 1))
        steps = _effect_steps(chain + f"let d = a{depth}()\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])

    def test_long_alias_cycle_is_a_located_error_not_a_recursion_failure(self):
        # The cycle walk follows every link, so a chain past the interpreter's
        # default recursion limit must still end in a located DslError. A bare
        # RecursionError would escape the DSL error contract entirely.
        depth = 2000
        chain = "let a0 = noise\n" + "".join(f"let a{i} = a{i - 1}\n" for i in range(1, depth + 1))
        with self.assertRaises(DslError) as caught:
            _compile(chain + f"let noise = a{depth}\nnoise().write(o0)")
        self.assertEqual(getattr(caught.exception, "code", None), "S001")
        self.assertIn("Automation cycle detected", str(caught.exception))

    def test_padded_alias_resolves_at_a_lowered_digit_budget(self):
        # A host may lower the int() string-conversion budget far below the
        # 4300 default. Padding in front of an in-range digit inside the
        # reference cap must still bind, and the alias must keep the verbatim
        # padded name.
        original = sys.get_int_max_str_digits()
        try:
            for budget in (0, 640):
                sys.set_int_max_str_digits(budget)
                token = "o" + "0" * 900 + "7"
                with self.subTest(budget=budget):
                    program = _compile(f"let a = {token}\nnoise().write({token})")
                    written = [
                        step.get("surface")
                        for chain in program["chains"]
                        for step in chain["steps"]
                        if step["kind"] == "write"
                    ]
                    self.assertEqual(written, [token])
        finally:
            sys.set_int_max_str_digits(original)

    def test_padded_surface_ref_reaches_the_eight_slot_boundary(self):
        # Padding is not a range escape: only o0..o7 resolve, however padded.
        # A run longer than the host digit budget is a located error, so this
        # uses a budget-independent boundary: 7 digits of padding still parses.
        for token, index in (("o" + "0" * 7 + "7", 7), ("o" + "0" * 7 + "8", None)):
            with self.subTest(index=index):
                if index is None:
                    with self.assertRaises(DslError) as caught:
                        _compile(f"noise().write({token})")
                    self.assertIn("Surface reference must be o0 through o7", str(caught.exception))
                else:
                    surfaces = [s.get("surface") for s in _compile(f"noise().write({token})")
                                ["chains"][0]["steps"] if s["kind"] == "write"]
                    self.assertEqual(surfaces, [token])

    def test_zero_padded_surface_digit_run_keeps_the_length_cap(self):
        # Padding may spell a valid slot (`o007` binds), but it never buys a
        # longer digit run: the cap is a length contract, so 4300 digits bind
        # and 4301 are rejected. A run of 5000 zeros is therefore not a way to
        # spell `o0`, and an alias cannot smuggle that spelling past the cap.
        longest = "o" + "0" * 4299 + "7"
        program = _compile(f"let a = {longest}\nnoise().write({longest})")
        written = [step.get("surface") for chain in program["chains"]
                   for step in chain["steps"] if step["kind"] == "write"]
        self.assertEqual(written, [longest])
        for token in ("o" + "0" * 4300 + "7", "o" + "0" * 4999):
            with self.subTest(digits=len(token) - 1):
                with self.assertRaises(DslError) as caught:
                    _compile(f"let a = {token}\nnoise().write(o0)")
                self.assertIn("Surface reference must be o0 through o7", str(caught.exception))
                self.assertEqual(getattr(caught.exception, "code", None), None)

    def test_surface_alias_beside_similar_names_selects_its_own_source(self):
        # `a` aliases o0 while `a0` names the padded o00 and `a1` names o1.
        # A bare `blendTex: a` must select a's own source (o0) exactly, never
        # the longer names that only share its prefix, and must agree with the
        # direct `blendTex: o0` reference written at the argument site.
        header = "search synth, mixer\nseed 7\n"
        body = (
            "let a = o0\nlet a0 = o00\nlet a1 = o1\n"
            "noise().write(o00)\nnoise().write(o1)\nnoise().write(o0)\n"
            "noise().blendMode(blendTex: a).write(o2)"
        )
        direct = body.replace("blendTex: a)", "blendTex: o0)")
        aliased = [
            step for chain in _compile(body, header=header)["chains"]
            for step in chain["steps"] if step["kind"] == "effect"
        ][-1]
        reference = [
            step for chain in _compile(direct, header=header)["chains"]
            for step in chain["steps"] if step["kind"] == "effect"
        ][-1]
        self.assertEqual(aliased["effect_id"], "mixer/blendMode")
        self.assertEqual(aliased["surfaces"], {"blendTex": ("surface", "o0")})
        self.assertEqual(aliased["surfaces"], reference["surfaces"])

    def test_alias_of_a_padded_surface_keeps_the_verbatim_name(self):
        # The same shape with the alias pointing at the padded spelling: o00
        # stays distinct from o0 even though a similar `a`-prefixed binding and
        # a plain o0 write are both present.
        header = "search synth, mixer\nseed 7\n"
        body = (
            "let a = o00\nlet a0 = o0\nlet a1 = o1\n"
            "noise().write(o0)\nnoise().write(o00)\n"
            "noise().blendMode(blendTex: a).write(o2)"
        )
        steps = [
            step for chain in _compile(body, header=header)["chains"]
            for step in chain["steps"] if step["kind"] == "effect"
        ]
        self.assertEqual(steps[-1]["surfaces"], {"blendTex": ("surface", "o00")})


if __name__ == "__main__":
    unittest.main()
