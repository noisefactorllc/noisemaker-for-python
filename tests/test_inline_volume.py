"""Inline volume replacement at the compiler boundary.

A 3D generator opens a chain with a volume; a 2D starter written after it
(inline) must replace the current image, so the final write consumes the 2D
solid -- flagged as the chain's inline starter, carrying no volumeSize from the
3D input and, having no surface-typed input, no volume binding at all.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

SEARCH = "search synth, synth3d\n"
# The same program with the volume filter and renderer namespaces open.
SEARCH_3D = "search synth, synth3d, filter3d, render\n"
PROGRAM = (
    SEARCH
    + "noise3d(volumeSize: x16).solid(color: #00ff00).write(o0)\n"
    + "render(o0)\n"
)
# A surface-typed 2D starter: its unset seedTex must stay unbound, never
# inheriting the stale volume through "@current".
PROBE = SEARCH + "noise3d(volumeSize: x16).cellularAutomata().write(o0)\nrender(o0)\n"


class InlineVolumeReplacementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.effects = _meta()["effects"]
        cls.plan = compile_dsl(PROGRAM, cls.effects)
        cls.steps = cls.plan["chains"][0]["steps"]

    def test_chain_lowers_to_volume_then_2d_starter_then_2d_write(self):
        self.assertEqual([step["kind"] for step in self.steps], ["effect", "effect", "write"])
        self.assertEqual(
            [step["effect_id"] for step in self.steps if step["kind"] == "effect"],
            ["synth3d/noise3d", "synth/solid"],
        )
        self.assertNotIn("write3d", [step["kind"] for step in self.steps])
        self.assertEqual(self.steps[-1]["surface"], "o0")
        self.assertEqual(self.plan["render_surface"], "o0")

    def test_3d_input_and_final_writer_are_distinct_effects(self):
        volume_step, solid_step = self.steps[0], self.steps[1]
        self.assertEqual(self.effects[volume_step["effect_id"]]["domain"], "volume-generator")
        self.assertEqual(self.effects[solid_step["effect_id"]]["domain"], "image")
        # Only the volume generator carries volume sizing; render_effect coerces
        # its literal, the compiler passes it through as written.
        self.assertIn("volumeSize", volume_step["params"])
        self.assertNotIn("volumeSize", solid_step["params"])

    def test_final_write_uses_2d_solid_without_prior_volume_binding(self):
        solid_step, write_step = self.steps[1], self.steps[2]
        self.assertIs(solid_step.get("inline_starter"), True)
        self.assertEqual(solid_step["params"]["color"], [0.0, 1.0, 0.0])
        self.assertEqual(solid_step["surfaces"], {})
        self.assertNotIn("inlineChains", solid_step)
        self.assertIs(write_step, self.steps[-1])

    def test_surface_typed_starter_does_not_inherit_volume(self):
        plan = compile_dsl(PROBE, self.effects)
        steps = plan["chains"][0]["steps"]
        cell_step = steps[1]
        self.assertEqual(cell_step["effect_id"], "synth/cellularAutomata")
        self.assertIs(cell_step.get("inline_starter"), True)
        self.assertEqual(cell_step["surfaces"], {})
        self.assertIn("volumeSize", steps[0]["params"])
        self.assertEqual(plan["render_surface"], "o0")

    def test_volume_consumer_after_inline_starter_is_rejected(self):
        # An inline 2D starter ends the volume segment, so a volume filter or
        # renderer after it has no volume to read and must fail, not silently
        # consume the replaced volume.
        for call, message in (
            ("flow3d()", "volume filter filter3d/flow3d requires a volume input"),
            ("render3d()", "volume renderer render/render3d requires a volume input"),
        ):
            with self.subTest(call=call):
                source = SEARCH_3D + f"noise3d(volumeSize: x16).solid().{call}.write(o0)\nrender(o0)\n"
                with self.assertRaises(DslError) as raised:
                    compile_dsl(source, self.effects)
                self.assertIn(message, str(raised.exception))
                # Reported at the call that needs the volume (line 2, the
                # column of the name after the dot), not at the chain start.
                self.assertEqual((raised.exception.line, raised.exception.column), (2, 34))

    def test_new_volume_after_inline_starter_reopens_the_volume(self):
        # The inverse boundary: a 3D generator later in the chain is itself an
        # inline starter but restores the volume, so a renderer after it works.
        source = SEARCH_3D + "noise3d(volumeSize: x16).solid().fractal3d(volumeSize: x16).render3d().write(o0)\nrender(o0)\n"
        steps = compile_dsl(source, self.effects)["chains"][0]["steps"]
        self.assertEqual(
            [step["effect_id"] for step in steps if step["kind"] == "effect"],
            ["synth3d/noise3d", "synth/solid", "synth3d/fractal3d", "render/render3d"],
        )
        fractal, renderer = steps[2], steps[3]
        self.assertIs(fractal.get("inline_starter"), True)
        self.assertIn("volumeSize", fractal["params"])
        self.assertEqual(renderer["surfaces"], {})
        self.assertNotIn("inline_starter", renderer)


if __name__ == "__main__":
    unittest.main()
