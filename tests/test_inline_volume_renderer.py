"""A volume renderer after a 2D inline starter must be rejected at compile time.

On 2.x an inline starter (`solid()` written after a volume generator) opens a
new 2D segment: the runtime bundle after it carries no volume or geometry
(`renderer._effect_step_inputs` releases them, `_chain_bundle` reports volume
None). The compiler now matches that guard, so a volume renderer/filter later
in the segment reports the same diagnostic as CPU d529088c:

    volume renderer render/renderLandscape3d requires a volume input
    (line 2, column 34 -- the `renderLandscape3d` call)

Programs compile against the shipped effect catalog (`renderer._meta()`); no
kernels run here, so the file stays fast and needs only numpy's metadata.
"""

import unittest

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

SEARCH = "search synth, synth3d, render\n"
FILTER_SEARCH = "search synth, synth3d, filter3d\n"
# The rendered statement sits on line 2; `renderLandscape3d` starts at column 34.
BODY = "noise3d(volumeSize: x16).solid().renderLandscape3d().write(o0)\nrender(o0)\n"
PROGRAM = SEARCH + BODY
DIRECT = SEARCH + "noise3d(volumeSize: x16).renderLandscape3d().write(o0)\nrender(o0)\n"


class InlineVolumeRendererGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.effects = _meta()["effects"]

    def test_shipped_effects_carry_the_domains_under_test(self):
        self.assertEqual(self.effects["synth/solid"]["domain"], "image")
        self.assertEqual(self.effects["synth3d/noise3d"]["domain"], "volume-generator")
        self.assertEqual(
            self.effects["render/renderLandscape3d"]["domain"], "volume-renderer"
        )

    def test_solid_then_render_landscape_rejects_the_2d_input(self):
        with self.assertRaises(DslError) as caught:
            compile_dsl(PROGRAM, self.effects)
        error = caught.exception
        self.assertEqual(error.line, 2)
        self.assertEqual(error.column, 34)
        self.assertEqual(
            str(error).split(": ", 1)[-1],
            "volume renderer render/renderLandscape3d requires a volume input",
        )

    def test_solid_then_volume_renderer_and_filter_reject(self):
        for call, search, message in (
            (
                "render3d",
                SEARCH,
                "volume renderer render/render3d requires a volume input",
            ),
            (
                "renderLit3d",
                SEARCH,
                "volume renderer render/renderLit3d requires a volume input",
            ),
            (
                "flow3d",
                FILTER_SEARCH,
                "volume filter filter3d/flow3d requires a volume input",
            ),
        ):
            with self.subTest(call=call):
                program = search + f"noise3d(volumeSize: x16).solid().{call}().write(o0)\nrender(o0)\n"
                with self.assertRaises(DslError) as caught:
                    compile_dsl(program, self.effects)
                self.assertIn(message, str(caught.exception))

    def test_direct_x16_without_solid_compiles(self):
        plan = compile_dsl(DIRECT, self.effects)
        steps = plan["chains"][0]["steps"]
        self.assertEqual(
            [step.get("effect_id") for step in steps],
            ["synth3d/noise3d", "render/renderLandscape3d", None],
        )
        self.assertEqual(steps[2]["kind"], "write")
        self.assertEqual(plan["render_surface"], "o0")
        self.assertIn("volumeSize", steps[0]["params"])
        self.assertIsNone(steps[1].get("inline_starter"))

    def test_reentering_a_volume_generator_restores_the_guard_input(self):
        # The rejection is scoped to the inline starter's 2D segment: a second
        # 3D generator re-authors a volume, so the renderer compiles again.
        program = SEARCH + (
            "noise3d(volumeSize: x16).solid().noise3d(volumeSize: x16)"
            ".renderLandscape3d().write(o0)\nrender(o0)\n"
        )
        steps = compile_dsl(program, self.effects)["chains"][0]["steps"]
        self.assertEqual(
            [step.get("effect_id") for step in steps],
            [
                "synth3d/noise3d",
                "synth/solid",
                "synth3d/noise3d",
                "render/renderLandscape3d",
                None,
            ],
        )


if __name__ == "__main__":
    unittest.main()
