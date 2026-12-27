"""Explicit lighting heightTex routing: read(o1) must reach the compiled surface.

Real compile_dsl (noisemaker_cpu.dsl.compiler) against the real catalog
(_meta()["effects"]) plus real render_dsl execution. The lighting effect
declares heightTex as {type: surface, default: inputTex}, so an omitted
argument lowers to '@current' while an explicit read(oN) lowers to
("surface", "oN") and must be the surface the kernel samples.
"""

import unittest

import numpy as np

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl
import noisemaker_cpu.renderer as renderer

EXPLICIT = """
search synth, filter
noise(seed: 9).write(o1)
solid(color: #808080).lighting(heightTex: read(o1)).write(o0)
render(o0)
"""

FALLBACK = """
search synth, filter
noise(seed: 9).write(o1)
solid(color: #808080).lighting().write(o0)
render(o0)
"""

# Same chain with a different named surface written by another generator.
OTHER_SURFACE = """
search synth, filter
noise(seed: 9).write(o1)
noise(seed: 99).write(o2)
solid(color: #808080).lighting(heightTex: read(o2)).write(o0)
render(o0)
"""

HEIGHT_ONLY = """
search synth
noise(seed: 9).write(o0)
render(o0)
"""


def _effects():
    return _meta()["effects"]


def _lighting_steps(plan):
    return [
        step
        for chain in plan["chains"]
        for step in chain["steps"]
        if step.get("kind") == "effect" and step["effect_id"] == "filter/lighting"
    ]


def _pixels(surface):
    return np.frombuffer(surface.to_rgba8(), dtype=np.uint8)


class LightingHeightTexSurfaceTest(unittest.TestCase):
    def setUp(self):
        self.effects = _effects()
        spec = self.effects["filter/lighting"]
        self.assertEqual("surface", spec["params"]["heightTex"]["type"])
        self.assertEqual("inputTex", spec["params"]["heightTex"]["default"])

    def test_compile_lowers_explicit_height_tex_to_named_surface(self):
        explicit = _lighting_steps(compile_dsl(EXPLICIT, self.effects))
        self.assertEqual(1, len(explicit))
        self.assertEqual({"heightTex": ("surface", "o1")}, explicit[0]["surfaces"])
        self.assertEqual(["heightTex"], explicit[0]["explicit_params"])

    def test_compile_lowers_omitted_height_tex_to_current(self):
        fallback = _lighting_steps(compile_dsl(FALLBACK, self.effects))
        self.assertEqual({"heightTex": "@current"}, fallback[0]["surfaces"])
        self.assertNotIn("explicit_params", fallback[0])

    def test_renderer_binds_o1_pixels_to_lighting_height_tex(self):
        seen = {}
        original = renderer.render_effect

        def spy(effect_id, params, inputs, **kwargs):
            if effect_id == "filter/lighting":
                seen["heightTex"] = inputs.get("heightTex")
                seen["inputTex"] = inputs.get("inputTex")
            return original(effect_id, params, inputs, **kwargs)

        renderer.render_effect = spy
        try:
            render_dsl(EXPLICIT, width=32, height=32, seed=1)
        finally:
            renderer.render_effect = original

        self.assertIsNotNone(seen.get("heightTex"))
        self.assertIsNot(seen["inputTex"], seen["heightTex"])
        height = _pixels(seen["heightTex"])
        expected = _pixels(render_dsl(HEIGHT_ONLY, width=32, height=32, seed=1))
        self.assertEqual(expected.shape, height.shape)
        self.assertTrue(np.array_equal(expected, height))

    def test_explicit_height_tex_changes_rendered_output(self):
        explicit = _pixels(render_dsl(EXPLICIT, width=32, height=32, seed=1))
        fallback = _pixels(render_dsl(FALLBACK, width=32, height=32, seed=1))
        self.assertEqual(explicit.shape, fallback.shape)
        self.assertFalse(np.array_equal(explicit, fallback))

    def test_routing_follows_the_named_surface(self):
        o1 = _pixels(render_dsl(EXPLICIT, width=24, height=24, seed=1))
        o2 = _pixels(render_dsl(OTHER_SURFACE, width=24, height=24, seed=1))
        self.assertEqual(o1.shape, o2.shape)
        self.assertFalse(np.array_equal(o1, o2))


if __name__ == "__main__":
    unittest.main()
