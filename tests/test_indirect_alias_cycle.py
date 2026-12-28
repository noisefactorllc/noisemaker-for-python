"""A bare alias chain back to the let being declared fails at compile time.

`let a = noise` binds `a` to the effect itself, so `let noise = a` declares
`noise` through an alias of the name it declares and never reaches an effect.
The pinned engine reports S001 `Automation cycle detected: noise -> a -> noise`
at the declaration (line 4, column 13), even when neither let is used. A copy of
an already-bound name or a call-valued alias still compiles, and an ordinary
distinct-name copy still draws the effect.

The same shapes are pinned for `perlin` and for a first declaration whose
value is an effect partial (`let noise = blendMode(blendTex: a)`), each with
the distinct-name control that must compile and draw what it drew before.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

HEADER = "search synth, mixer\nseed 7\n"


def _compile(body):
    return compile_dsl(f"{HEADER}{body}\nrender(o0)\n", _meta()["effects"])


def _drawn(program):
    return [
        (step["effect_id"], step["params"].get("seed"))
        for chain in program["chains"]
        for step in chain["steps"]
        if step["kind"] == "effect"
    ]


class IndirectAliasCycleTest(unittest.TestCase):
    def test_a_bare_alias_cycle_reports_s001_at_the_declaration(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = noise\nlet noise = a\nnoise().write(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual((error.line, error.column), (4, 13))
        self.assertIn("Automation cycle detected: noise -> a -> noise", str(error))

    def test_an_unused_bare_alias_cycle_is_still_refused(self):
        # The cycle is decided where `noise` is declared, so no chain has to
        # use either binding for the program to be rejected.
        with self.assertRaises(DslError) as caught:
            _compile("let a = noise\nlet noise = a")
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: noise -> a -> noise", str(caught.exception))

    def test_the_declaration_fires_before_the_call_site(self):
        # `noise` closes on `a` at its own declaration on line 4, so the error
        # lands there and not on the `noise()` call site on line 5: the same
        # program without the call reports the same code and location.
        with self.assertRaises(DslError) as caught:
            _compile("let a = noise\nlet noise = a\nnoise().write(o0)")
        with_call = caught.exception
        self.assertEqual(with_call.code, "S001")
        self.assertEqual((with_call.line, with_call.column), (4, 13))
        self.assertIn("Automation cycle detected: noise -> a -> noise", str(with_call))
        with self.assertRaises(DslError) as declined:
            _compile("let a = noise\nlet noise = a")
        unused = declined.exception
        self.assertEqual((unused.code, unused.line, unused.column), ("S001", 4, 13))

    def test_rebinding_the_alias_name_is_not_a_cycle(self):
        # `b` is first declared on line 3, so `let b = c` on line 5 is a
        # redeclaration that keeps the earlier capture and still draws.
        self.assertEqual(
            _drawn(_compile("let b = noise\nlet c = b\nlet b = c\nb().write(o0)")),
            [("synth/noise", 8)],
        )

    def test_a_two_step_alias_chain_reports_the_cycle(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = noise\nlet b = a\nlet noise = b\nsolid().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertEqual((caught.exception.line, caught.exception.column), (5, 13))
        self.assertIn("Automation cycle detected: noise -> b -> noise", str(caught.exception))

    def test_a_distinct_name_copy_still_draws_the_effect(self):
        self.assertEqual(
            _drawn(_compile("let a = noise\nlet b = a\nb().write(o0)")),
            [("synth/noise", 8)],
        )

    def test_a_call_valued_alias_is_a_copy_not_a_cycle(self):
        self.assertEqual(
            _drawn(_compile("let a = noise()\nlet noise = a\nnoise().write(o0)")),
            [("synth/noise", 96)],
        )

    def test_an_already_bound_name_is_a_copy_not_a_cycle(self):
        # Only the first declaration of `noise` cycles; here `noise` is bound
        # to a partial first, so the alias copies it instead. The final call
        # re-declares the partial and draws under the first declaration, which
        # is the same seed the pre-fix compiler gives this program.
        self.assertEqual(
            _drawn(_compile("let noise = noise()\nlet a = noise\nlet noise = a\nnoise().write(o0)")),
            [("synth/noise", 8)],
        )

    def test_a_bare_perlin_alias_cycle_reports_s001_at_the_declaration(self):
        with self.assertRaises(DslError) as caught:
            _compile("let c = perlin\nlet perlin = c\nnoise().write(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual((error.line, error.column), (4, 14))
        self.assertIn("Automation cycle detected: perlin -> c -> perlin", str(error))

    def test_a_bare_perlin_alias_of_a_distinct_name_still_draws_noise(self):
        self.assertEqual(
            _drawn(_compile("let c = perlin\nlet d = c\nnoise().write(o0)")),
            [("synth/noise", 8)],
        )

    def test_a_bare_alias_pair_leaves_a_separate_output_unchanged(self):
        # The pair from the cycle above with a distinct second name, drawn
        # through neither let: perlin still draws its usual first seed.
        self.assertEqual(
            _drawn(_compile("let a = noise\nlet b = a\nperlin().write(o0)")),
            [("synth/perlin", 60)],
        )

    def test_a_blend_cycle_declaring_the_noise_name_reports_s001(self):
        # `noise` is declared for the first time through `a`, whose blendTex
        # reads `noise`; neither let is used, so only the declaration can fail.
        with self.assertRaises(DslError) as caught:
            _compile("let a = blendMode(blendTex: noise)\nlet noise = blendMode(blendTex: a)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual((error.line, error.column), (4, 33))
        self.assertIn("Automation cycle detected: noise -> a -> noise", str(error))

    def test_a_blend_cycle_declaring_the_perlin_name_reports_s001(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = blendMode(blendTex: perlin)\nlet perlin = blendMode(blendTex: a)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual((error.line, error.column), (4, 34))
        self.assertIn("Automation cycle detected: perlin -> a -> perlin", str(error))

    def test_distinct_blend_alias_names_are_not_a_cycle(self):
        self.assertEqual(
            _drawn(_compile("let a = blendMode(blendTex: noise)\nlet b = blendMode(blendTex: a)")),
            [],
        )

    def test_a_captured_blend_alias_still_draws_its_partial(self):
        self.assertEqual(
            _drawn(_compile("let a = noise()\nlet b = blendMode(blendTex: a)\nnoise().b().write(o0)")),
            [("synth/noise", 22), ("mixer/blendMode", None)],
        )

    def test_a_bare_self_declaration_of_an_effect_name_reports_s001(self):
        # `noise` is not bound yet, so this is not a copy of anything: the let
        # reads the name it declares and can never resolve, exactly as the
        # pinned CPU compiler refuses it (`let b = b` at 3:9 likewise).
        with self.assertRaises(DslError) as caught:
            _compile("let noise = noise\nnoise().write(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual(str(error), "<dsl>:3:13: Automation cycle detected: noise -> noise")
        self.assertEqual((error.line, error.column), (3, 13))


if __name__ == "__main__":
    unittest.main()
