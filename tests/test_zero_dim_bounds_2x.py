"""Zero-dimension / non-finite extent guards for the 2.x CPU renderer."""

import math
import unittest

from noisemaker_cpu.renderer import (
    _particle_state_dimensions,
    _size_component,
    _texture_dimensions,
    render_dsl,
    render_effect,
)
from noisemaker_cpu.tiling import TilingRangeError, compute_clamped_tile_layout

PROGRAM = "search synth, filter, mixer\nseed 7\nnoise(seed: 1, scaleX: 4).write(o0)\nrender(o0)\n"


class ExtentGuardTest(unittest.TestCase):
    def test_render_dsl_rejects_bad_extents(self):
        for width, height, message in (
            (0, 0, "width must be a positive integer"),
            (0, 4, "width must be a positive integer"),
            (4, 0, "height must be a positive integer"),
            (-3, 4, "width must be a positive integer"),
            (math.nan, 4, "width must be a positive integer"),
            (4, math.inf, "height must be a positive integer"),
            (4, True, "height must be a positive integer"),
            (4.0, 4, "width must be a positive integer"),
        ):
            with self.subTest(width=width, height=height):
                with self.assertRaises(ValueError) as ctx:
                    render_dsl(PROGRAM, width=width, height=height)
                self.assertEqual(str(ctx.exception), message)

    def test_render_dsl_accepts_unit_extents_and_is_not_nan(self):
        surface = render_dsl(PROGRAM, width=1, height=1)
        self.assertEqual((surface.width, surface.height), (1, 1))
        self.assertTrue(all(math.isfinite(v) for v in surface.data.reshape(-1)[:8]))

    def test_render_effect_rejects_zero_and_non_finite(self):
        for width, height in ((0, 8), (8, 0), (8, math.inf), (math.nan, 8)):
            with self.subTest(width=width, height=height):
                with self.assertRaises(ValueError):
                    render_effect("synth/bitwise", {}, width=width, height=height)

    def test_particle_state_dimensions_rejects_non_finite(self):
        self.assertEqual((1, 1), _particle_state_dimensions({"stateSize": 0}))
        self.assertEqual((3, 3), _particle_state_dimensions({"stateSize": 3}))
        with self.assertRaises(ValueError):
            _particle_state_dimensions({"stateSize": math.nan})

    def test_size_component_rejects_non_finite_and_clamps_zero(self):
        self.assertEqual(1, _size_component(0.0, {}, 8))
        self.assertEqual(1, _size_component(-5.0, {}, 8))
        self.assertEqual(3, _size_component(2.5, {}, 8))
        self.assertEqual(4, _size_component("50%", {}, 8))
        self.assertEqual(8, _size_component(None, {}, 8))
        for spec in (math.nan, math.inf, {"scale": math.nan}, {"scale": math.inf},
                     {"screenDivide": "d"}, {"param": "p"}):
            with self.subTest(spec=spec):
                with self.assertRaises(ValueError):
                    _size_component(spec, {"d": math.nan, "p": math.nan}, 8)
        self.assertEqual(2, _size_component({"scale": 0.25}, {}, 8))

    def test_texture_atlas_dimensions_guard_zero_and_non_finite(self):
        # Atlas/texture specs resolve through the same clamp: 0x0 collapses to
        # a 1x1 atlas, negatives clamp, and NaN/inf raise instead of emitting
        # NaN dimensions.
        self.assertEqual((1, 1), _texture_dimensions({"w": 0, "h": 0}, {}, 8, 8))
        self.assertEqual((1, 4), _texture_dimensions({"w": -4, "h": 4}, {}, 8, 8))
        self.assertEqual((3, 3), _texture_dimensions({"width": 2.5, "height": 2.5}, {}, 8, 8))
        for spec in ({"w": math.nan, "h": 8}, {"w": 8, "h": math.inf},
                     {"width": {"scale": math.nan}}, {"height": {"scale": math.inf}}):
            with self.subTest(spec=spec):
                with self.assertRaises(ValueError):
                    _texture_dimensions(spec, {}, 8, 8)

    def test_tile_layout_rejects_bad_full_and_tile_extents(self):
        for args in ((0, 8, 8, 64, 0), (8, 0, 8, 64, 0), (8, 8, 0, 64, 0),
                     (math.nan, 8, 8, 64, 0), (8, math.inf, 8, 64, 0),
                     (8, 8, 8, 64, math.nan)):
            with self.subTest(args=args):
                with self.assertRaises(TilingRangeError):
                    compute_clamped_tile_layout(*args)
        self.assertEqual(1, len(compute_clamped_tile_layout(8, 8, 64, 64, 0)))


if __name__ == "__main__":
    unittest.main()
