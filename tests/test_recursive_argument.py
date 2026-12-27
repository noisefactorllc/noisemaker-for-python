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


def _compile(*statements):
    source = "\n".join(("search synth, mixer", "seed 7", *statements, "render(o0)"))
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


if __name__ == "__main__":
    unittest.main()
