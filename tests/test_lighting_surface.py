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

# `none` leaves the parameter unbound (blank surface) and `inputTex` names the
# chain's current image; for lighting both sample what the omitted default
# samples, so their pixels must equal FALLBACK's rather than differ from it.
UNBOUND = """
search synth, filter
noise(seed: 9).write(o1)
solid(color: #808080).lighting(heightTex: none).write(o0)
render(o0)
"""

EXPLICIT_CURRENT = """
search synth, filter
noise(seed: 9).write(o1)
solid(color: #808080).lighting(heightTex: inputTex).write(o0)
render(o0)
"""

# The same read bound through `let`: the alias keeps the surface identity, so it
# must render the named surface, not the chain's current image.
ALIASED = """
search synth, filter
noise(seed: 9).write(o1)
let ht = read(o1)
solid(color: #808080).lighting(heightTex: ht).write(o0)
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

    def test_unset_and_current_markers_match_the_omitted_default(self):
        # `none` lowers to no binding and `inputTex` to '@current'; lighting's
        # heightTex default *is* inputTex. Assert the difference that carries
        # the invariant: `none` *is* unbound -- the kernel reads the unbound
        # sampler's blank surface -- so no pixel can tell it from an omitted
        # argument. Pixels alone would prove nothing here: a constant height
        # surface renders exactly FALLBACK, so equal pixels cannot distinguish
        # "blank" from "the current image".
        seen = {}
        original = renderer.render_effect

        def spy(effect_id, params, inputs, **kwargs):
            if effect_id == "filter/lighting":
                seen["has"] = "heightTex" in inputs
                seen["same"] = inputs.get("heightTex") is inputs.get("inputTex")
            return original(effect_id, params, inputs, **kwargs)

        renderer.render_effect = spy
        try:
            fallback = _pixels(render_dsl(FALLBACK, width=16, height=16, seed=1))
            seen_fallback = dict(seen)
            seen.clear()
            unbound = _pixels(render_dsl(UNBOUND, width=16, height=16, seed=1))
            seen_unbound = dict(seen)
            seen.clear()
            current = _pixels(render_dsl(EXPLICIT_CURRENT, width=16, height=16, seed=1))
            seen_current = dict(seen)
        finally:
            renderer.render_effect = original

        # Omitted and explicit inputTex both bind heightTex to the current image.
        self.assertEqual({"has": True, "same": True}, seen_fallback)
        self.assertEqual({"has": True, "same": True}, seen_current)
        # `none` binds nothing; the kernel still samples a surface (blank), so
        # the render is well defined and matches FALLBACK pixel for pixel.
        self.assertEqual({"has": False, "same": False}, seen_unbound)
        self.assertTrue(np.array_equal(fallback, current))
        self.assertTrue(np.array_equal(fallback, unbound))
        # Guard the guard: a flat height surface renders exactly FALLBACK, so
        # the equality above is only meaningful if the fixture's height image
        # actually varies. HEIGHT_ONLY is that variable image.
        height = _pixels(render_dsl(HEIGHT_ONLY, width=16, height=16, seed=1))
        self.assertGreater(len(set(map(tuple, height.reshape(-1, 4).tolist()))), 1)

    def test_bare_none_lowers_to_no_height_tex_marker(self):
        # Compile-level boundary for the same marker: `none` leaves the param
        # absent from surfaces while an explicit inputTex records '@current'.
        unbound = _lighting_steps(compile_dsl(UNBOUND, self.effects))
        self.assertEqual(1, len(unbound))
        self.assertEqual({}, unbound[0]["surfaces"])
        self.assertEqual(["heightTex"], unbound[0]["explicit_params"])
        current = _lighting_steps(compile_dsl(EXPLICIT_CURRENT, self.effects))
        self.assertEqual({"heightTex": "@current"}, current[0]["surfaces"])

    def test_let_alias_of_a_read_renders_the_named_surface(self):
        # A let-bound texture lowers to a synthetic surface whose chain is the
        # binding's own expression, not to ("surface", "o1"): the alias keeps
        # the *identity* of the read, and the read reaches o1 through the
        # inline chain. Asserting the raw surface name here would be wrong --
        # the compiler only names o1 when the call is written at the argument
        # site (EXPLICIT).
        aliased = _lighting_steps(compile_dsl(ALIASED, self.effects))
        surfaces = aliased[0]["surfaces"]
        marker = surfaces["heightTex"]
        self.assertEqual("surface", marker[0])
        self.assertTrue(marker[1].startswith("inline:"), marker)
        chains = {chain["surface"]: chain["chain"] for chain in aliased[0]["inlineChains"]}
        self.assertEqual(
            [{"kind": "read", "surface": "o1"}],
            [{k: s[k] for k in ("kind", "surface")} for s in chains[marker[1]]["steps"]],
        )
        explicit = _pixels(render_dsl(EXPLICIT, width=16, height=16, seed=1))
        self.assertTrue(np.array_equal(explicit, _pixels(render_dsl(ALIASED, width=16, height=16, seed=1))))
        fallback = _pixels(render_dsl(FALLBACK, width=16, height=16, seed=1))
        self.assertFalse(np.array_equal(fallback, _pixels(render_dsl(ALIASED, width=16, height=16, seed=1))))


if __name__ == "__main__":
    unittest.main()
