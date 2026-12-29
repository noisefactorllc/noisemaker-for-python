"""Surface allocation bounds and sampler wrap/clamp/interpolation edges (2.x).

Stdlib unittest only (pytest is not installed in this sandbox).

Pins the contract the JS reference shares with this port:

* ``Surface`` rejects non-positive / non-int / bool dimensions and any
  allocation above the 16,777,216-pixel limit, while the exact limit and
  every unterminated product below it allocate; payload lengths must match.
* samplers clamp (never wrap) at u/v outside [0, 1], map +/-Infinity onto the
  edge texel, and leave a NaN uv as the undefined (NaN) texel.
* the half-texel bilinear tap is exact on texel centers and edge-clamped past
  the border.
* uv scaled by width/height must be a float64 product like JS (a Float32Array
  read widens to double). sample_nearest/sample_nearest_bottom_left therefore
  keep 5/6 * 6 at texel 4 instead of rounding up to 5; the texel-nearest
  sampler's `Math.fround` rounds it to 5 by design. Nearest and texel-nearest
  agree on texel centers but differ exactly on texel boundaries, so the
  comparison is pinned per case rather than assumed equal.
"""

from __future__ import annotations

import math
import unittest

import numpy as np

from noisemaker_cpu.sampler import (
    sample_bilinear,
    sample_nearest,
    sample_nearest_bottom_left,
    sample_nearest_texel_bottom_left,
)
from noisemaker_cpu.surface import MAX_SURFACE_PIXELS, Surface

F32 = np.float32
NAN_TEXEL = np.array([np.nan] * 4, dtype=F32)

SAMPLE_POINTS = (float("nan"), float("inf"), float("-inf"), -1e30, 1e30, -0.0, 0.0, 1.0)


def ramp(width: int, height: int) -> Surface:
    """Each texel's red channel is its linear index, so a read identifies itself."""
    data = np.zeros(width * height * 4, dtype=F32)
    data[0::4] = np.arange(width * height, dtype=F32)
    return Surface(width, height, data)


class SurfaceAllocationTest(unittest.TestCase):
    def test_exact_pixel_limit_allocates_and_one_past_raises(self):
        surface = Surface(4096, MAX_SURFACE_PIXELS // 4096)
        self.assertEqual(surface.data.size, MAX_SURFACE_PIXELS * 4)
        self.assertEqual(surface.data.dtype, np.dtype(F32))
        with self.assertRaises(ValueError) as ctx:
            Surface(4096, MAX_SURFACE_PIXELS // 4096 + 1)
        self.assertIn("16,777,216 pixel limit", str(ctx.exception))

    def test_odd_width_limit_uses_integer_division(self):
        # floor(limit / 3) rows fit exactly; one more row does not, and the
        # check must not overflow into a false rejection of the exact fit.
        rows = MAX_SURFACE_PIXELS // 3
        self.assertEqual(Surface(3, rows).data.size, 3 * rows * 4)
        with self.assertRaises(ValueError):
            Surface(3, rows + 1)
        with self.assertRaises(ValueError):
            Surface(MAX_SURFACE_PIXELS + 1, 1)

    def test_rejects_bad_dimensions_without_allocating(self):
        for width, height in ((0, 4), (4, 0), (-1, 4), (4, -1), (True, 4),
                              (4, True), (4.0, 4), (np.int64(4), 4)):
            with self.subTest(width=width, height=height):
                with self.assertRaises(ValueError) as ctx:
                    Surface(width, height)
                self.assertTrue(str(ctx.exception).endswith("must be a positive integer"))

    def test_payload_length_must_match_allocation(self):
        with self.assertRaises(TypeError):
            Surface(2, 2, np.zeros(15, dtype=F32))
        with self.assertRaises(TypeError):
            Surface(1, 1, np.zeros((1, 4), dtype=F32))
        with self.assertRaises(TypeError):
            Surface.from_rgba8(2, 2, b"\x00" * 15)
        with self.assertRaises(TypeError):
            Surface.from_rgba8(1, 1, b"\x00" * 5)

    def test_new_surface_defaults(self):
        surface = Surface(1, 1)
        self.assertEqual(surface.data.tolist(), [0.0, 0.0, 0.0, 0.0])
        self.assertEqual((surface.width, surface.height, surface.filter), (1, 1, "nearest"))
        self.assertIsNone(surface.format)


class SamplerClampTest(unittest.TestCase):
    def test_nearest_clamps_instead_of_wrapping(self):
        width, height = 4, 3
        surface = ramp(width, height)
        last = float(width * height - 1)
        # Storage is top-down and sample_nearest does NOT flip: v=0.25 is
        # storage row 0 (red 0..3), v=1.0 is row 2 (red 8..11). Clamping keeps
        # both axes on a real texel, so u out of range picks a column edge.
        for u in (-1e-9, -1.0, float("-inf"), -1e30):
            self.assertEqual(sample_nearest(surface, u, 0.25)[0], 0.0)
            self.assertEqual(sample_nearest(surface, u, 1.0)[0], 2 * width)
        for u in (1.0, 1.0 + 1e-9, float("inf"), 1e30):
            # u == 1.0 clamps x to width - 1; it never wraps round to column 0.
            self.assertEqual(sample_nearest(surface, u, 0.25)[0], width - 1.0)
            self.assertEqual(sample_nearest(surface, u, 1.0)[0], float(3 * width - 1))
        self.assertEqual(sample_nearest(surface, 0.5, float("inf"))[0], 10.0)
        self.assertEqual(sample_nearest(surface, 0.5, float("-inf"))[0], 2.0)
        self.assertEqual(sample_nearest(surface, 1e30, 1e30)[0], last)

    def test_bottom_left_clamp_reads_top_row_for_negative_v(self):
        surface = ramp(2, 3)  # storage rows top-down: 0/1, 2/3, 4/5
        # v < 0 clamps to shader row 0, i.e. the LAST storage row.
        self.assertEqual(sample_nearest_bottom_left(surface, 0.25, -1.0)[0], 4.0)
        self.assertEqual(sample_nearest_bottom_left(surface, 0.25, float("-inf"))[0], 4.0)
        # v >= 1 clamps to the highest shader row, i.e. storage row 0.
        self.assertEqual(sample_nearest_bottom_left(surface, 0.25, 1.0)[0], 0.0)
        self.assertEqual(sample_nearest_bottom_left(surface, 0.25, float("inf"))[0], 0.0)

    def test_nan_uv_is_the_undefined_texel(self):
        surface = ramp(3, 3)
        for sampler in (sample_nearest, sample_nearest_bottom_left, sample_bilinear):
            with self.subTest(sampler=sampler.__name__):
                for u, v in ((float("nan"), 0.5), (0.5, float("nan")),
                             (float("nan"), float("nan"))):
                    np.testing.assert_array_equal(sampler(surface, u, v), NAN_TEXEL)

    def test_texel_nearest_maps_nan_to_the_highest_texel(self):
        # This sampler has its own branch: a NaN coordinate scales to size - 1
        # (a real edge texel, never the undefined NaN texel), unlike the other
        # three. The u axis keeps that texel, but the v axis then flips rows
        # (`height - 1 - texel`), so v=NaN lands on storage row 0.
        surface = ramp(3, 2)  # red: row 0 = 0,1,2 / row 1 = 3,4,5
        self.assertEqual(sample_nearest_texel_bottom_left(surface, float("nan"), 0.25)[0], 5.0)
        self.assertEqual(sample_nearest_texel_bottom_left(surface, 0.25, float("nan"))[0], 0.0)
        # Confirm the row it picked is the top row, not just "some" value.
        self.assertEqual(sample_nearest_texel_bottom_left(surface, 0.25, 0.0)[0], 3.0)

    def test_unit_surface_is_insensitive_to_coordinates(self):
        surface = Surface(1, 1, np.array([0.1, 0.2, 0.3, 0.4], dtype=F32))
        for sampler in (sample_nearest, sample_nearest_bottom_left,
                        sample_nearest_texel_bottom_left, sample_bilinear):
            for u in SAMPLE_POINTS[3:]:
                for v in SAMPLE_POINTS[3:]:
                    np.testing.assert_array_equal(sampler(surface, u, v), surface.data)


class SamplerBoundaryTest(unittest.TestCase):
    def test_float32_uv_product_must_widen_like_js(self):
        # 5/6 stored as float32 is 0.8333333134651184; widened to double times 6
        # it is 4.99999988 -> texel 4, but the float32 product rounds to 5.0 and
        # reads texel 5. JS reads the uv from a Float32Array and multiplies in
        # double, so texel 4 is the reference answer.
        u = F32(5 / 6)
        width = 6
        surface = ramp(width, 1)
        self.assertEqual(math.floor(float(u) * width), 4)
        self.assertEqual(float(F32(u * width)), 5.0)
        # sample_nearest* widen the float32 uv to double before scaling, so the
        # product stays 4.99999988 and lands on texel 4.
        self.assertEqual(sample_nearest(surface, u, 0.5)[0], 4.0)
        self.assertEqual(sample_nearest_bottom_left(surface, u, 0.5)[0], 4.0)
        # texel-nearest applies Math.fround, rounding 4.99999988 up to 5.0, so
        # it reads texel 5. This sampler flips the row too, but height == 1.
        self.assertEqual(sample_nearest_texel_bottom_left(surface, u, 0.5)[0], 5.0)
        # Same widening for the v axis on a non-square surface.
        tall = ramp(1, 6)
        self.assertEqual(sample_nearest(tall, 0.5, F32(5 / 6))[0], 4.0)

    def test_nearest_samplers_agree_on_texel_centers_and_split_on_boundaries(self):
        # On a texel center the fround never moves the texel, so they agree;
        # exactly on a boundary (u = k / n) a float32 coordinate can be a hair
        # high, and fround's double rounding pushes it onto texel k while
        # nearest keeps k - 1.
        surface = ramp(6, 4)
        for k in range(6):
            for j in range(4):
                u, v = float(F32((k + 0.5) / 6)), float(F32((j + 0.5) / 4))
                with self.subTest(center=(k, j)):
                    np.testing.assert_array_equal(
                        sample_nearest_bottom_left(surface, u, v),
                        sample_nearest_texel_bottom_left(surface, u, v),
                    )
        # A single row keeps the linear index equal to the column x, so the
        # split is visible; the row flip is a no-op at height == 1.
        row = ramp(6, 1)
        u = float(F32(5 / 6))
        self.assertEqual(sample_nearest_bottom_left(row, u, 0.5)[0], 4.0)
        self.assertEqual(sample_nearest_texel_bottom_left(row, u, 0.5)[0], 5.0)

    def test_bilinear_texel_centers_and_edges_are_exact(self):
        width, height = 3, 3
        surface = ramp(width, height)
        # u = (i + 0.5) / width lands on texel i with zero blend, and the row
        # flip means shader row 0 is storage row height - 1.
        for i in range(width):
            for j in range(height):
                u = (i + 0.5) / width
                v = (j + 0.5) / height
                np.testing.assert_allclose(
                    sample_bilinear(surface, u, v)[0],
                    (height - 1 - j) * width + i,
                    rtol=0, atol=0,
                )
        # Outside [0, 1] the half-texel tap clamps to the border texel.
        np.testing.assert_array_equal(sample_bilinear(surface, -5.0, -5.0),
                                      sample_bilinear(surface, 0.0, 0.0))
        np.testing.assert_array_equal(sample_bilinear(surface, 5.0, 5.0),
                                      sample_bilinear(surface, 1.0, 1.0))
        np.testing.assert_array_equal(sample_bilinear(surface, float("inf"), 0.5),
                                      sample_bilinear(surface, 1.0, 0.5))

    def test_bilinear_float32_uv_pins_double_precision_tap_and_weights(self):
        # Oracle contract (sampler.js:65-88): u*width-0.5 is computed in double
        # and Math.fround applies only to the output. A float32 uv must not be
        # multiplied in float32, which would move px onto 0.75 / 2.0 exactly.
        width = 3
        u_half = F32(5 / 12)  # 0.4166666567325592 -> px 0.7499999701976776
        u_edge = F32(5 / 6)   # 0.8333333134651184 -> px 1.9999999403953552
        self.assertEqual(float(u_half) * width - 0.5, 0.7499999701976776)
        self.assertEqual(float(u_edge) * width - 0.5, 1.9999999403953552)
        # The float32 product/subtract is the wrong answer for both.
        self.assertEqual(float(F32(u_half * width - 0.5)), 0.75)
        self.assertEqual(float(F32(u_edge * width - 0.5)), 2.0)

        surface = Surface(width, 1, np.array([0.0, 0.0, 0.0, 0.0,
                                              10.0, 0.0, 0.0, 0.0,
                                              100.0, 0.0, 0.0, 0.0], dtype=F32))
        # Blend of texels 0 and 1 with tx = 0.7499999701976776.
        self.assertEqual(float(sample_bilinear(surface, u_half, 0.5)[0]), 7.499999523162842)
        # Nearly the whole way from texel 1 to texel 2, not exactly onto texel 2
        # (the float32 path would return a clean 100.0).
        self.assertEqual(float(sample_bilinear(surface, u_edge, 0.5)[0]), 99.99999237060547)

        # Pair check: each tap the oracle reads must move the result, and the
        # texel outside the pair must not. Mutating texel 1 at px = 1.99999994
        # changes the result (weight 6e-8, so it rounds to a clean 100.0),
        # which the float32 path -- which lands exactly on texel 2 with zero
        # weight for texel 1 -- could not do.
        def with_reds(reds):
            data = np.zeros(width * 4, dtype=F32)
            data[0::4] = np.array(reds, dtype=F32)
            return Surface(width, 1, data)

        self.assertEqual(float(sample_bilinear(with_reds((0, 20, 100)), u_half, 0.5)[0]),
                         14.999999046325684)
        self.assertEqual(float(sample_bilinear(with_reds((0, 10, -100)), u_half, 0.5)[0]),
                         7.499999523162842)
        self.assertEqual(float(sample_bilinear(with_reds((0, 50, 100)), u_edge, 0.5)[0]),
                         100.0)
        self.assertEqual(float(sample_bilinear(with_reds((0, 10, -100)), u_edge, 0.5)[0]),
                         -99.99999237060547)
        self.assertEqual(float(sample_bilinear(with_reds((900, 10, 100)), u_edge, 0.5)[0]),
                         99.99999237060547)

    def test_bilinear_halfway_between_two_texels_averages_them(self):
        surface = Surface(2, 1, np.array([0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0], dtype=F32))
        np.testing.assert_array_equal(sample_bilinear(surface, 0.5, 0.5),
                                      np.array([0.5, 0.5, 0.5, 1.0], dtype=F32))
        np.testing.assert_array_equal(sample_bilinear(surface, 0.25, 0.5),
                                      np.array([0.0, 0.0, 0.0, 1.0], dtype=F32))

    def test_samplers_return_fresh_float32_arrays(self):
        surface = ramp(2, 2)
        original = surface.data.copy()
        for sampler in (sample_nearest, sample_nearest_bottom_left,
                        sample_nearest_texel_bottom_left, sample_bilinear):
            with self.subTest(sampler=sampler.__name__):
                out = sampler(surface, 0.3, 0.6)
                self.assertEqual((out.dtype, out.shape), (np.dtype(F32), (4,)))
                out[:] = -1.0
                np.testing.assert_array_equal(surface.data, original)


if __name__ == "__main__":
    unittest.main()
