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

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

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

    def test_guard_diagnostic_tracks_the_rendered_statement_line(self):
        # The diagnostic location is the `renderLandscape3d` call, not the search
        # header: shifting the body down three lines moves line and column with
        # it while the message stays the same.
        program = SEARCH + "\n\n" + BODY
        with self.assertRaises(DslError) as caught:
            compile_dsl(program, self.effects)
        error = caught.exception
        self.assertEqual((error.line, error.column), (4, 34))
        self.assertEqual(
            str(error),
            "<dsl>:4:34: volume renderer render/renderLandscape3d requires a volume input",
        )

    def test_cold_renderer_without_any_volume_rejects_at_the_call(self):
        # The same guard covers the no-volume-at-all path: a 2D chain straight
        # into a volume renderer/filter fails at the renderer call (column 9),
        # so the diagnostic does not depend on an upstream inline starter.
        for program, message, column in (
            (
                SEARCH + "noise().renderLandscape3d().write(o0)\nrender(o0)\n",
                "volume renderer render/renderLandscape3d requires a volume input",
                9,
            ),
            (
                FILTER_SEARCH + "noise().flow3d().write(o0)\nrender(o0)\n",
                "volume filter filter3d/flow3d requires a volume input",
                9,
            ),
        ):
            with self.subTest(message=message):
                with self.assertRaises(DslError) as caught:
                    compile_dsl(program, self.effects)
                error = caught.exception
                self.assertEqual((error.line, error.column), (2, column))
                self.assertEqual(str(error).split(": ", 1)[-1], message)

    def test_renderer_after_a_volume_renderer_still_compiles(self):
        # Without an inline starter the volume survives a renderer: every
        # shipped volume renderer declares outputTex3d == "inputTex3d", so
        # `_bundle_output` hands the volume back unchanged (renderer.py:87-91)
        # and the next renderer reads it. Only geometry is rebound
        # (outputGeo == "screenGeoBuffer"); the compiler must not reject this.
        for renderer in (
            "render3d",
            "renderCubemap3d",
            "renderCubemapSurface",
            "renderLandscape3d",
            "renderLit3d",
        ):
            self.assertEqual(
                self.effects[f"render/{renderer}"]["outputTex3d"], "inputTex3d", renderer
            )
            with self.subTest(renderer=renderer):
                program = SEARCH + (
                    f"noise3d(volumeSize: x16).{renderer}().renderLandscape3d()"
                    ".write(o0)\nrender(o0)\n"
                )
                steps = compile_dsl(program, self.effects)["chains"][0]["steps"]
                self.assertEqual(
                    [step.get("effect_id") for step in steps],
                    [
                        "synth3d/noise3d",
                        f"render/{renderer}",
                        "render/renderLandscape3d",
                        None,
                    ],
                )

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
