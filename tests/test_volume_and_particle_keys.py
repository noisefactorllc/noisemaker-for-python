"""Focused 2.x key checks: volume buffers and labelled emitter state.

The compiler assertions read the shipped compiler (`compile_dsl` over the real
``_meta()["effects"]`` catalogue) and the shipped per-step key spelling
(`CpuRenderer.state_keys_of`). The runtime volume check drives the shipped
``render_dsl`` surface map with a two-effect stub catalogue (the pattern used by
tests/test_volume_effects.py) so the write3d/read3d resolution is exercised in
milliseconds instead of rendering a real noise volume.

Every check carries a negative control (`*_aliased`, duplicate label, unlabelled
emitter), so a compiler that collapsed the keys would fail these tests.
"""

import unittest

import numpy as np

from noisemaker_cpu import renderer as renderer_mod
from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import CpuRenderer, _meta, render_dsl

VOLUME_SOURCE = (
    "search synth3d, render\n"
    "noise3d(volumeSize: 16, scale: 1).write3d(vol0, geo0)\n"
    "noise3d(volumeSize: 16, scale: 6).write3d(vol1, geo1)\n"
    "read3d(vol0, geo0).render3d().write(o0)\n"
    "read3d(vol1, geo1).render3d().write(o1)\n"
    "render(o0)\n"
)

PARTICLE_SOURCE = (
    "search synth, points, render\n"
    "seed 7\n"
    'let e1 = pointsEmit(_id: "first")\n'
    'let e2 = pointsEmit(_id: "second")\n'
    "noise().e1().life().write(o0)\n"
    "noise().e2().life().write(o1)\n"
    "render(o0)\n"
)

UNLABELLED_PARTICLE_SOURCE = PARTICLE_SOURCE.replace('(_id: "first")', "()").replace(
    '(_id: "second")', "()"
)

DUPLICATE_LABEL_SOURCE = PARTICLE_SOURCE.replace('_id: "second"', '_id: "first"')

EMITTER = "render/pointsEmit"
PARTICLE_TEXTURES = ("global_rgba", "global_vel", "global_xyz")


def _compile(source):
    return compile_dsl(source, _meta()["effects"])


def _io_steps(plan, kind):
    return [step for chain in plan["chains"] for step in chain["steps"] if step["kind"] == kind]


def _emitters(plan):
    return [
        step
        for chain in plan["chains"]
        for step in chain["steps"]
        if step["kind"] == "effect" and step["effect_id"] == EMITTER
    ]


class VolumeBufferPlanTests(unittest.TestCase):
    """write3d/read3d keep their own buffer per volume name."""

    def test_distinct_volume_names_stay_isolated(self):
        plan = _compile(VOLUME_SOURCE)
        self.assertEqual(plan["diagnostics"], [])

        writes = [(step["volume"], step["geometry"]) for step in _io_steps(plan, "write3d")]
        reads = [(step["volume"], step["geometry"]) for step in _io_steps(plan, "read3d")]
        self.assertEqual(writes, [("vol0", "geo0"), ("vol1", "geo1")])
        self.assertEqual(reads, [("vol0", "geo0"), ("vol1", "geo1")])
        # Each write lands in its own chain, so the second write cannot clobber
        # the first volume before its reader runs.
        self.assertEqual(len(plan["chains"]), 4)

    def test_aliased_names_would_share_one_buffer(self):
        # Negative control: one name for both writers collapses to one target,
        # which is exactly what the distinct-name plan above must not do.
        aliased = _compile(
            VOLUME_SOURCE.replace("write3d(vol1, geo1)", "write3d(vol0, geo0)").replace(
                "read3d(vol1, geo1)", "read3d(vol0, geo0)"
            )
        )
        self.assertEqual(
            [step["volume"] for step in _io_steps(aliased, "read3d")], ["vol0", "vol0"]
        )
        self.assertEqual(
            [step["volume"] for step in _io_steps(aliased, "write3d")], ["vol0", "vol0"]
        )


class VolumeRenderIsolationTest(unittest.TestCase):
    """The renderer resolves each read3d to the surface its own write3d stored."""

    VOLUME_SIZE = 2
    ATLAS_HEIGHT = 4  # volumeSize ** 2, the canonical atlas height

    def setUp(self):
        self._orig_meta = renderer_mod._meta
        self._orig_kernel_for = renderer_mod._kernel_for
        sizes = (self.VOLUME_SIZE, self.ATLAS_HEIGHT)
        atlas = {"width": {"param": "volumeSize"}, "height": {"param": "volumeSize", "power": 2}}
        effects = {
            "synth3d/probe3d": {
                "namespace": "synth3d",
                "kind": "generator",
                "domain": "volume-generator",
                "params": {
                    "volumeSize": {"type": "int", "default": 2, "uniform": "volumeSize"},
                    "scale": {"type": "float", "default": 1, "min": 0, "max": 100, "uniform": "scale"},
                },
                "textures": {
                    "volumeCache": dict(atlas, format="rgba32f"),
                    "geoBuffer": dict(atlas, format="rgba32f"),
                },
                "passes": [
                    {
                        "name": "seed",
                        "program": "seed",
                        "key": "synth3d/probe3d:seed",
                        "inputs": {},
                        "outputs": {"fragColor": "volumeCache", "geoOut": "geoBuffer"},
                        "drawBuffers": 2,
                    }
                ],
                "outputTex3d": "volumeCache",
                "outputGeo": "geoBuffer",
            },
            "render/probeRender3d": {
                "namespace": "render",
                "kind": "filter",
                "domain": "volume-renderer",
                "params": {"volumeSize": {"type": "int", "default": 2, "uniform": "volumeSize"}},
                "textures": {
                    "screenGeoBuffer": {"width": "resolution", "height": "resolution", "format": "rgba32f"}
                },
                "passes": [
                    {
                        "name": "render",
                        "program": "render",
                        "key": "render/probeRender3d:render",
                        "inputs": {"volumeCache": "inputTex3d"},
                        "outputs": {"fragColor": "outputTex", "geoOut": "screenGeoBuffer"},
                        "drawBuffers": 2,
                    }
                ],
                "outputTex3d": "inputTex3d",
                "outputGeo": "screenGeoBuffer",
            },
        }
        self.assertIn(self.ATLAS_HEIGHT, sizes)

        def seed(ctx, out):
            out[0][:] = [ctx.uniforms["scale"], 0.0, 0.0, 1.0]
            out[1][:] = [1.0, 0.0, 0.0, 1.0]

        seed.output_names = ("fragColor", "geoOut")

        def render_probe(ctx, out):
            volume = ctx.textures["volumeCache"]
            out[0][:] = [volume.data[0], float(volume.width), 0.0, 1.0]
            out[1][:] = [0.0, 0.0, 0.0, 1.0]

        render_probe.output_names = ("fragColor", "geoOut")

        kernels = {"synth3d/probe3d:seed": seed, "render/probeRender3d:render": render_probe}
        renderer_mod._meta = lambda: {"effects": effects}
        renderer_mod._kernel_for = kernels.__getitem__

    def tearDown(self):
        renderer_mod._meta = self._orig_meta
        renderer_mod._kernel_for = self._orig_kernel_for

    def _source(self, tail, aliased=False):
        second_write = "write3d(volA, geoA)" if aliased else "write3d(volB, geoB)"
        second_read = "read3d(volA, geoA)" if aliased else "read3d(volB, geoB)"
        return (
            "search synth3d, render\n"
            "probe3d(volumeSize: 2, scale: 3).write3d(volA, geoA)\n"
            f"probe3d(volumeSize: 2, scale: 9).{second_write}\n"
            "read3d(volA, geoA).probeRender3d().write(o0)\n"
            f"{second_read}.probeRender3d().write(o1)\n"
            f"render({tail})\n"
        )

    def test_each_read3d_sees_only_its_own_volume(self):
        first = render_dsl(self._source("o0"), width=1, height=1, seed=1, time=0.0)
        second = render_dsl(self._source("o1"), width=1, height=1, seed=1, time=0.0)
        np.testing.assert_allclose(first.data[:4], [3.0, 2.0, 0.0, 1.0])
        np.testing.assert_allclose(second.data[:4], [9.0, 2.0, 0.0, 1.0])

    def test_aliased_volume_name_shares_one_buffer(self):
        # Negative control: with a single volume name the second writer's data
        # is what both readers see, so the isolation check above can fail.
        aliased = render_dsl(self._source("o0", aliased=True), width=1, height=1, seed=1, time=0.0)
        np.testing.assert_allclose(aliased.data[:4], [9.0, 2.0, 0.0, 1.0])


class LabelledEmitterKeysTest(unittest.TestCase):
    def test_labelled_emitters_get_independent_state_keys(self):
        plan = _compile(PARTICLE_SOURCE)
        self.assertEqual(plan["diagnostics"], [])

        emitters = _emitters(plan)
        self.assertEqual([step.get("element_id") for step in emitters], ["first", "second"])
        # The compiler stamps the per-element state key on the step itself.
        self.assertEqual(
            [step.get("state_key") for step in emitters],
            ["id_first@render.pointsEmit", "id_second@render.pointsEmit"],
        )

        renderer = CpuRenderer()
        keys = [renderer.state_keys_of(step, step["stepIndex"]) for step in emitters]
        for key_set in keys:
            self.assertEqual(sorted(key_set), list(PARTICLE_TEXTURES))
        first, second = keys
        for texture in PARTICLE_TEXTURES:
            self.assertEqual(first[texture], f"id_first@render.pointsEmit_{texture}")
            self.assertEqual(second[texture], f"id_second@render.pointsEmit_{texture}")
            self.assertNotEqual(first[texture], second[texture])

    def test_element_keys_track_each_label(self):
        element_keys = _compile(PARTICLE_SOURCE)["elementKeys"]
        self.assertEqual(sorted(element_keys), ["first", "second"])
        self.assertEqual(element_keys["first"]["key"], "id_first@render.pointsEmit")
        self.assertEqual(element_keys["second"]["key"], "id_second@render.pointsEmit")
        self.assertNotEqual(element_keys["first"], element_keys["second"])

    def test_duplicate_label_falls_back_to_positional_key(self):
        # Negative control: distinctness comes from distinct labels, not from
        # the key format — a repeated label collapses back onto one identity.
        plan = _compile(DUPLICATE_LABEL_SOURCE)
        self.assertEqual(
            [diag["code"] for diag in plan["diagnostics"]], ["S010"]
        )
        emitters = _emitters(plan)
        self.assertEqual([step.get("element_id") for step in emitters], ["first", None])
        self.assertIsNone(emitters[1].get("state_key"))
        self.assertEqual(sorted(plan["elementKeys"]), ["first"])

    def test_unlabelled_emitters_key_by_step_index(self):
        plan = _compile(UNLABELLED_PARTICLE_SOURCE)
        emitters = _emitters(plan)
        self.assertEqual([step.get("element_id") for step in emitters], [None, None])
        renderer = CpuRenderer()
        keys = [renderer.state_keys_of(step, step["stepIndex"]) for step in emitters]
        self.assertNotEqual(keys[0]["global_xyz"], keys[1]["global_xyz"])
        self.assertTrue(keys[0]["global_xyz"].startswith("node_"))
        self.assertNotIn("elementKeys", plan)


if __name__ == "__main__":
    unittest.main()
