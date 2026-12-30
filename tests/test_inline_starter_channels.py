"""Inline starter channel release at the step boundary.

A 2.x inline starter opens a new chain segment: it authors its own output and
must not inherit the upstream volume/geometry (nor their volumeSize). The
canonical 2.x CPU output for ``noise3d(volumeSize: x16).solid(...)`` is an image
bundle with a null volume/geometry and a null volumeSize. Explicit inputs, newly
authored 3D outputs, and non-starter pass-through are covered as controls.

Runs the production binding path (`_effect_step_inputs`, `_bundle_output`,
`Surface`, `_meta`) -- no kernels, no rendering, no NumPy use in this file.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import compile_dsl  # noqa: E402
from noisemaker_cpu.renderer import (
    _bundle_output,
    _effect_step_inputs,
    _meta,
    _render_effect_once,
    _chain_bundle,
)
from noisemaker_cpu.surface import Surface

SEARCH = "search synth, synth3d\n"
PROGRAM = (
    SEARCH
    + "noise3d(volumeSize: x16).solid(color: #00ff00).write(o0)\n"
    + "render(o0)\n"
)
PROBE = SEARCH + "noise3d(volumeSize: x16).cellularAutomata().write(o0)\nrender(o0)\n"

# Sentinel for "the step dict has no `surfaces` key at all", distinct from an
# explicit ``None``.
_OMITTED = object()


def _synthetic_bundle(volume_width=16):
    """A small synthetic input bundle at the step boundary: image + volume
    sized like an x16 noise3d atlas (16 x 256) + geometry."""
    return {
        "image": Surface(8, 8),
        "volume": Surface(volume_width, volume_width**2),
        "geometry": Surface(volume_width, volume_width**2),
        "volumeSize": volume_width,
    }


class InlineStarterChannelsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.effects = _meta()["effects"]
        cls.steps = compile_dsl(PROGRAM, cls.effects)["chains"][0]["steps"]
        cls.solid_step = cls.steps[1]

    def test_program_lowers_with_inline_starter_at_boundary(self):
        self.assertEqual(
            [step["kind"] for step in self.steps], ["effect", "effect", "write"]
        )
        self.assertIs(self.solid_step.get("inline_starter"), True)
        self.assertEqual(self.solid_step["effect_id"], "synth/solid")
        self.assertEqual(self.solid_step["surfaces"], {})

    def test_inline_starter_releases_volume_and_geometry(self):
        inputs = _effect_step_inputs(
            self.solid_step,
            _synthetic_bundle(),
            {},
            None,
            effect=self.effects["synth/solid"],
        )
        self.assertIn("inputTex", inputs)
        self.assertNotIn("inputTex3d", inputs)
        self.assertNotIn("inputGeo", inputs)

    def test_surface_typed_starter_releases_volume(self):
        step = compile_dsl(PROBE, self.effects)["chains"][0]["steps"][1]
        self.assertIs(step.get("inline_starter"), True)
        inputs = _effect_step_inputs(
            step,
            _synthetic_bundle(),
            {},
            None,
            effect=self.effects[step["effect_id"]],
        )
        self.assertNotIn("inputTex3d", inputs)
        self.assertNotIn("inputGeo", inputs)

    def test_explicit_surface_inputs_survive_the_starter(self):
        # A starter that authors a surface-typed arg keeps it: the release only
        # drops the implicit @current inheritance.
        step = dict(self.solid_step)
        explicit = Surface(4, 4)
        step["surfaces"] = {"inputTex": ("surface", "o7")}
        step["kind"] = "effect"
        inputs = _effect_step_inputs(
            step, _synthetic_bundle(), {"o7": explicit}, None,
            effect=self.effects["synth/solid"],
        )
        self.assertIs(inputs["inputTex"], explicit)
        self.assertNotIn("inputTex3d", inputs)

    def test_non_starter_passthrough_keeps_volume_and_geometry(self):
        bundle = _synthetic_bundle()
        step = {"kind": "effect", "effect_id": "filter/bulge", "params": {}, "surfaces": {}}
        inputs = _effect_step_inputs(
            step, bundle, {}, None, effect=self.effects["filter/bulge"]
        )
        self.assertIs(inputs["inputTex"], bundle["image"])
        self.assertIs(inputs["inputTex3d"], bundle["volume"])
        self.assertIs(inputs["inputGeo"], bundle["geometry"])

    def test_step_without_a_surfaces_key_binds_no_extra_channels(self):
        # A hand-built or 1.x-shaped step may omit "surfaces" entirely, and a
        # starter may carry an explicit null. Neither may raise KeyError or bind
        # a surface the step never named.
        for surfaces in (_OMITTED, None):
            with self.subTest(surfaces=surfaces):
                step = {"kind": "effect", "effect_id": "filter/bulge", "params": {}}
                if surfaces is not _OMITTED:
                    step["surfaces"] = surfaces
                inputs = _effect_step_inputs(
                    step, _synthetic_bundle(), {}, None, effect=self.effects["filter/bulge"]
                )
                self.assertEqual(sorted(inputs), ["inputGeo", "inputTex", "inputTex3d"])

    def test_starter_without_a_surfaces_key_still_releases_volume(self):
        for surfaces in (_OMITTED, None):
            with self.subTest(surfaces=surfaces):
                step = {"kind": "effect", "effect_id": "synth/solid", "params": {},
                        "inline_starter": True}
                if surfaces is not _OMITTED:
                    step["surfaces"] = surfaces
                inputs = _effect_step_inputs(
                    step, _synthetic_bundle(), {}, None, effect=self.effects["synth/solid"]
                )
                self.assertEqual(sorted(inputs), ["inputTex"])

    def test_string_surface_binding_keeps_a_two_character_name_whole(self):
        # A hand-built or reloaded step may name the surface directly ("o7")
        # instead of the compiled ("surface", "o7") pair. Unpacking a bare name
        # as a two-tuple would silently bind "o" and raise for a written "o7".
        explicit = Surface(4, 4)
        for marker in ("o7", ("surface", "o7"), ["surface", "o7"]):
            with self.subTest(marker=marker):
                step = {"kind": "effect", "effect_id": "filter/bulge", "params": {},
                        "surfaces": {"inputTex": marker}}
                inputs = _effect_step_inputs(
                    step, _synthetic_bundle(), {"o7": explicit}, None,
                    effect=self.effects["filter/bulge"],
                )
                self.assertIs(inputs["inputTex"], explicit)
                # A non-starter still inherits the upstream 3D channels.
                self.assertEqual(sorted(inputs), ["inputGeo", "inputTex", "inputTex3d"])

    def test_unwritten_surface_binding_still_raises(self):
        # The boundary relaxations must not turn a typo into a silent blank: a
        # binding that names a surface nobody wrote is still an error, in every
        # marker shape.
        for marker in ("o9", ("surface", "o9"), ["surface", "o9"]):
            with self.subTest(marker=marker):
                step = {"kind": "effect", "effect_id": "filter/bulge", "params": {},
                        "surfaces": {"inputTex": marker}}
                with self.assertRaises(ValueError):
                    _effect_step_inputs(
                        step, _synthetic_bundle(), {}, None,
                        effect=self.effects["filter/bulge"],
                    )

    def test_legacy_1x_style_step_without_flag_keeps_volume(self):
        step = {"kind": "effect", "effect_id": "synth/solid", "params": {}, "surfaces": {}}
        inputs = _effect_step_inputs(
            step, _synthetic_bundle(), {}, None, effect=self.effects["synth/solid"]
        )
        self.assertIn("inputTex3d", inputs)

    def test_starter_with_no_current_bundle_binds_no_stale_channels(self):
        # A starter that opens the chain (nothing upstream yet) must not raise
        # and must not synthesize an inputTex / 3D channel out of nothing.
        inputs = _effect_step_inputs(
            self.solid_step, None, {}, None, effect=self.effects["synth/solid"]
        )
        self.assertEqual(inputs, {})

    def test_explicit_volume_input_survives_the_starter(self):
        # The release drops only the implicit @current inheritance; a starter
        # that names a volume/geometry surface keeps that binding.
        volume = Surface(16, 256)
        step = {
            "kind": "effect",
            "effect_id": "synth/solid",
            "params": {},
            "surfaces": {"inputTex3d": ("surface", "o1"), "inputGeo": ("surface", "o2")},
            "inline_starter": True,
        }
        inputs = _effect_step_inputs(
            step,
            _synthetic_bundle(),
            {"o1": volume, "o2": volume},
            None,
            effect=self.effects["synth/solid"],
        )
        self.assertIs(inputs["inputTex3d"], volume)
        self.assertIs(inputs["inputGeo"], volume)

    def test_new_authored_volume_output_is_reported(self):
        authored = Surface(16, 256)
        out = _bundle_output("volumeCache", None, {"volumeCache": authored})
        self.assertIs(out, authored)
        # The volume generator's own outputTex3d is not an inherited channel.
        effect = self.effects["synth3d/noise3d"]
        self.assertNotIn(effect["outputTex3d"], {"inputTex", "inputTex3d", "inputGeo"})

    def test_bundle_output_releases_stale_channel_names(self):
        stale = Surface(16, 256)
        for name in ("inputTex", "inputTex3d", "inputGeo", None):
            self.assertIs(_bundle_output(name, stale, {}), stale)

    def test_render_effect_once_after_starter_drops_stale_volume(self):
        # Production end-of-step bundle for the solid: no authored outputTex3d /
        # outputGeo, so the stale inherited channels must not resurface.
        result = _render_effect_once(
            "synth/solid",
            {"color": [0.0, 1.0, 0.0]},
            inputs={"inputTex": Surface(8, 8)},
            width=8,
            height=8,
            seed=1,
        )
        bundle = _chain_bundle(result)
        self.assertIsNotNone(bundle["image"])
        self.assertIsNone(bundle["volume"])
        self.assertIsNone(bundle["geometry"])
        self.assertIsNone(bundle["volumeSize"])


if __name__ == "__main__":
    unittest.main()
