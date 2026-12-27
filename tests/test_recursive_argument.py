"""An unbound recursive texture argument fails at compile time (stdlib unittest).

`let c = blendMode(blendTex: c)` reads the binding it is declaring, so expanding
`c` recurses through its own argument without end. Engine pre.47 reports the
self-cycle instead of overflowing: a bare identifier is the automation cycle
path (S001), `c()` in value position is the texture recursion (S005). A `c` that
was bound before the declaration is captured under a private alias, so that
program still compiles.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta


def _effects():
    return _meta()["effects"]


def _compile(*statements, seed=7):
    source = "\n".join(("search synth, mixer", f"seed {seed}", *statements, "render(o0)"))
    return compile_dsl(source, _effects())


def _steps(program):
    return [step for chain in program["chains"] for step in chain["steps"]]


class UnboundRecursiveArgumentTest(unittest.TestCase):
    def test_bare_recursive_texture_argument_reports_an_automation_cycle(self):
        with self.assertRaises(DslError) as caught:
            _compile("let c = blendMode(blendTex: c)", "noise().c().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: c -> c", str(caught.exception))

    def test_called_recursive_texture_argument_reports_s005(self):
        with self.assertRaises(DslError) as caught:
            _compile("let c = blendMode(blendTex: c())", "noise().c().write(o0)")
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("c -> c", str(caught.exception))

    def test_a_previously_bound_c_is_captured_not_a_cycle(self):
        program = _compile(
            "let c = noise()", "let c = blendMode(blendTex: c)", "noise().c().write(o0)"
        )
        blend = [step for step in _steps(program) if step.get("effect_id") == "mixer/blendMode"]
        self.assertEqual(len(blend), 1)
        inline = blend[0].get("inlineChains") or []
        self.assertEqual(len(inline), 1)
        self.assertEqual(
            [step["effect_id"] for step in inline[0]["chain"]["steps"] if step["kind"] == "effect"],
            ["synth/noise"],
        )

    def test_an_unused_self_reference_is_rejected_at_declaration(self):
        # The blendTex read of `b` happens where `b` is declared, so the cycle is
        # reported even though no chain ever expands `b`.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let b = blendMode(blendTex: b)",
                "let c = noise()",
                "c().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: b -> b", str(caught.exception))

    def test_mutually_unused_lets_report_the_chain(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = blendMode(blendTex: b)",
                "let b = blendMode(blendTex: a)",
            )
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: b -> a -> b", str(caught.exception))

    def test_an_earlier_b_is_still_captured_and_the_draw_order_is_unchanged(self):
        # `b` is bound before the redeclaration, so the blendTex read captures it
        # and the program compiles. The control declares `b` once: the redeclared
        # let must add no draw slot, so `c` still draws the same seed.
        control = self._seeds(
            _compile("let b = noise()", "let c = noise()", "c().write(o0)", seed=8)
        )
        program = self._seeds(
            _compile(
                "let b = noise()",
                "let b = blendMode(blendTex: b)",
                "let c = noise()",
                "c().write(o0)",
                seed=8,
            )
        )
        self.assertEqual(program, control)
        self.assertEqual(program, [("synth/noise", 57)])

    def test_an_unused_called_self_reference_is_not_validated_eagerly(self):
        # `c()` in the unused let is only a texture recursion when that chain is
        # expanded, so this program still compiles; the noise draw is unchanged
        # from the same program without the let.
        control = self._seeds(_compile("noise().write(o0)", seed=8))
        program = self._seeds(
            _compile(
                "let c = blendMode(blendTex: c())",
                "noise().write(o0)",
                seed=8,
            )
        )
        self.assertEqual(program, control)
        self.assertEqual(program, [("synth/noise", 27)])

    def test_an_unused_non_surface_self_reference_compiles(self):
        # `colorMode` is an int, not a surface, so the self-read is not a texture
        # cycle: the unused let compiles and the program still draws once.
        program = _compile(
            "let mono = noise(colorMode: mono)",
            "noise().write(o0)",
            seed=8,
        )
        self.assertEqual([step["effect_id"] for step in _steps(program) if step["kind"] == "effect"],
                         ["synth/noise"])

    def test_a_forward_surface_read_is_resolved_by_a_later_redeclaration(self):
        # `a` reads `b` before `b` exists, but the `b` that is current when `a`
        # would expand is `noise()`, so no cycle is reported at declaration; a
        # later `b` reading `a` is a redeclaration and keeps its capture.
        program = _compile(
            "let a = blendMode(blendTex: b)",
            "let b = noise()",
            "let b = blendMode(blendTex: a)",
            "noise().write(o0)",
            seed=8,
        )
        self.assertEqual([step["effect_id"] for step in _steps(program) if step["kind"] == "effect"],
                         ["synth/noise"])

    @staticmethod
    def _seeds(program):
        return [
            (step["effect_id"], step["params"]["seed"])
            for step in _steps(program)
            if step["kind"] == "effect"
        ]


if __name__ == "__main__":
    unittest.main()
