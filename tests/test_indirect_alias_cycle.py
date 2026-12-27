"""A bare alias chain back to the let being declared fails at compile time.

`let a = noise` binds `a` to the effect itself, so `let noise = a` declares
`noise` through an alias of the name it declares and never reaches an effect.
The pinned engine reports S001 `Automation cycle detected: noise -> a -> noise`
at the declaration (line 4, column 13), even when neither let is used. A copy of
an already-bound name or a call-valued alias still compiles, and an ordinary
distinct-name copy still draws the effect.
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

    def test_a_bare_self_declaration_of_an_effect_name_still_compiles(self):
        # Unchanged control: `noise` is not bound yet, so this copies the effect.
        self.assertEqual(
            _drawn(_compile("let noise = noise\nnoise().write(o0)")),
            [("synth/noise", 8)],
        )


if __name__ == "__main__":
    unittest.main()
