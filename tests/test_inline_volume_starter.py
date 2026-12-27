"""Volume-to-inline-starter transition, measured on the 2.x CPU compiler.

The three-step program

    search synth, synth3d, render
    noise3d(volumeSize: x16).solid(color: #00ff00).write(o0)
    render(o0)

lowers to volume generator -> 2D inline starter -> 2D write. The `solid` is a
fresh inline starter: it does not carry the upstream volume or geometry and
reports no volumeSize, and it still holds the authored constant green color.
`o0` stays the single final output and the render surface.

This file is compile-time only: no kernels run and no rendered pixels are
inspected. Hardware render checks (the separate render requirement) are not
replaced or weakened here. Catalog metadata comes from `_meta()`, as in
tests/test_inline_volume.py.
"""

import unittest

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _effect_step_inputs, _meta
from noisemaker_cpu.surface import Surface

SEARCH = "search synth, synth3d, render\n"
PROGRAM = (
    SEARCH
    + "noise3d(volumeSize: x16).solid(color: #00ff00).write(o0)\n"
    + "render(o0)\n"
)
GREEN = [0.0, 1.0, 0.0]


def _upstream_bundle(volume_width=16):
    """A synthetic step-boundary input: image + x16 volume/geometry."""
    return {
        "image": Surface(8, 8),
        "volume": Surface(volume_width, volume_width**2),
        "geometry": Surface(volume_width, volume_width**2),
        "volumeSize": volume_width,
    }


class InlineVolumeStarterTransitionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.effects = _meta()["effects"]
        cls.plan = compile_dsl(PROGRAM, cls.effects)
        cls.chains = cls.plan["chains"]
        cls.steps = cls.chains[0]["steps"]

    def test_lowers_to_the_measured_three_steps(self):
        self.assertEqual(len(self.chains), 1)
        self.assertEqual(
            [(step["kind"], step.get("effect_id")) for step in self.steps],
            [
                ("effect", "synth3d/noise3d"),
                ("effect", "synth/solid"),
                ("write", None),
            ],
        )
        self.assertEqual(self.plan["diagnostics"], [])

    def test_volume_generator_owns_the_only_volume_size(self):
        volume_step, solid_step = self.steps[0], self.steps[1]
        self.assertEqual(
            self.effects[volume_step["effect_id"]]["domain"], "volume-generator"
        )
        self.assertEqual(volume_step["params"]["volumeSize"], "x16")
        self.assertNotIn("volumeSize", solid_step["params"])
        self.assertEqual(solid_step["explicit_params"], ["color"])

    def test_solid_is_a_fresh_inline_starter(self):
        solid_step = self.steps[1]
        self.assertIs(solid_step.get("inline_starter"), True)
        self.assertEqual(solid_step["effect_id"], "synth/solid")
        self.assertEqual(self.effects["synth/solid"]["domain"], "image")
        self.assertEqual(solid_step["surfaces"], {})
        self.assertNotIn("inlineChains", solid_step)

    def test_inline_starter_takes_no_volume_inputs(self):
        solid_step = self.steps[1]
        inputs = _effect_step_inputs(
            solid_step,
            _upstream_bundle(),
            {},
            None,
            effect=self.effects["synth/solid"],
        )
        self.assertIn("inputTex", inputs)
        self.assertNotIn("inputTex3d", inputs)
        self.assertNotIn("inputGeo", inputs)

    def test_solid_keeps_the_green_constant_color(self):
        solid_step = self.steps[1]
        self.assertEqual(solid_step["params"]["color"], GREEN)
        self.assertEqual(solid_step["explicit_params"], ["color"])
        # Pixels are not inferred: only the authored color constant is checked.

    def test_o0_is_the_single_final_output(self):
        writes = [step for step in self.steps if step["kind"] == "write"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0]["surface"], "o0")
        self.assertIs(writes[0], self.steps[-1])
        self.assertEqual(self.plan["render_surface"], "o0")
        self.assertEqual(self.plan["search"], ["synth", "synth3d", "render"])


if __name__ == "__main__":
    unittest.main()
