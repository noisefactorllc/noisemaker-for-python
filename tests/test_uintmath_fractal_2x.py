"""Boundary regression tests for uintmath and float32 fractal paths (2.x).

stdlib unittest only (pytest is not available in the cloud sandbox); the
fractal cases call the adapter helpers directly instead of rendering.
Run: PYTHONPATH=src python3 -m unittest tests.test_uintmath_fractal_2x -v
"""

import math
import unittest
import warnings

import numpy as np

from noisemaker_cpu import uintmath as um
from noisemaker_cpu.adapters import fractal as F


class UintWrapTest(unittest.TestCase):
    def test_glsl_mod_by_zero_is_nan_not_zero_division(self):
        for x in (5, 5.0, -5.0, 0.0):
            self.assertTrue(math.isnan(um.glsl_mod(x, 0)))
            self.assertTrue(math.isnan(um.glsl_mod(x, 0.0)))

    def test_glsl_mod_zero_divisor_stays_elementwise_for_arrays(self):
        # A scalar `if y == 0:` guard raises ValueError for array divisors;
        # JS `mod(vec, 0)` is NaN lane-by-lane, so both must work.
        out = um.glsl_mod(np.array([1.0, 2.0]), 0)
        self.assertEqual(list(np.shape(out)), [2])
        self.assertTrue(all(math.isnan(v) for v in out))
        out = um.glsl_mod(np.array([5.0, -5.0, 0.0]), np.array([0.0, 1.0, 2.0]))
        self.assertTrue(math.isnan(out[0]))
        self.assertEqual(out[1], 0.0)
        self.assertEqual(out[2], 0.0)

    def test_glsl_mod_matches_floored_definition(self):
        self.assertEqual(um.glsl_mod(-1, 3), 2)
        self.assertEqual(um.glsl_mod(7, -3), -2)
        self.assertEqual(um.glsl_mod(-0.0, 3.0), 0.0)

    def test_add_and_sub_wrap_at_2_pow_32(self):
        self.assertEqual(um.uadd(0xFFFFFFFE, 5), 3)
        self.assertEqual(um.usub(0, 1), 0xFFFFFFFF)
        self.assertEqual(um.uadd(0xFFFFFFFF, 0xFFFFFFFF), 0xFFFFFFFE)

    def test_mul_wraps_including_both_max(self):
        self.assertEqual(um.umul(0xFFFFFFFF, 0xFFFFFFFF), 1)
        self.assertEqual(um.umul(0x10000, 0x10000), 0)

    def test_u32_accepts_wide_and_numpy_integers(self):
        self.assertEqual(um.u32(2**32 + 5), 5)
        self.assertEqual(um.u32(np.uint64(2**40)), 0)
        self.assertEqual(um.u32(np.uint32(0xFFFFFFFF)), 0xFFFFFFFF)

    def test_u32_truncates_negative_float_toward_zero(self):
        # JS ToUint32 truncates, so -1.5 -> -1 -> 0xFFFFFFFF.
        self.assertEqual(um.u32(-1.5), 0xFFFFFFFF)


class UintShiftTest(unittest.TestCase):
    def test_shift_count_is_masked_to_five_bits(self):
        self.assertEqual(um.ushl(1, 32), 1)
        self.assertEqual(um.ushl(0x1234, 33), 0x2468)
        self.assertEqual(um.ushr(0xFFFFFFFF, 32), 0xFFFFFFFF)
        self.assertEqual(um.ushr(0x80000000, 0), 0x80000000)

    def test_left_shift_drops_bits_above_bit_31(self):
        self.assertEqual(um.ushl(0xFFFFFFFF, 31), 0x80000000)
        self.assertEqual(um.ushl(0xFFFFFFFF, 1), 0xFFFFFFFE)

    def test_right_shift_is_logical(self):
        self.assertEqual(um.ushr(0xFFFFFFFF, 1), 0x7FFFFFFF)
        self.assertEqual(um.ushr(0x80000000, 31), 1)

    def test_shift_of_non_finite_operand_is_zero_like_js(self):
        self.assertEqual(um.ushl(float("nan"), 1), 0)
        self.assertEqual(um.ushr(float("inf"), 1), 0)

    def test_negative_shift_count_masks_to_31_not_an_error(self):
        # JS takes `b & 0x1F`, and -1 & 31 == 31, so a negative count shifts by 31.
        self.assertEqual(um.ushl(1, -1), 0x80000000)
        self.assertEqual(um.ushr(0xFFFFFFFF, -1), 1)
        self.assertEqual(um.ushl(1, np.int64(32)), 1)


class HalfFloatBoundaryTest(unittest.TestCase):
    def _half(self, value):
        return um.pack_half_2x16([value, 0.0]) & 0xFFFF

    def test_max_finite_and_rounding_into_infinity(self):
        self.assertEqual(self._half(65504.0), 0x7BFF)
        self.assertEqual(self._half(65519.0), 0x7BFF)
        self.assertEqual(self._half(65519.99609375), 0x7BFF)
        self.assertEqual(self._half(65520.0), 0x7C00)
        self.assertEqual(self._half(65536.0), 0x7C00)

    def test_smallest_normal_and_subnormal_step(self):
        self.assertEqual(self._half(6.103515625e-05), 0x0400)
        self.assertEqual(self._half(6.0975551605224609e-05), 0x03FF)
        self.assertEqual(self._half(2**-24), 0x0001)

    def test_negative_zero_keeps_its_sign_bit(self):
        self.assertEqual(self._half(-0.0), 0x8000)
        # `[0.0, 0.0] == [-0.0, -0.0]` is True, so compare sign bits instead.
        for v in um.unpack_half_2x16(0x80008000):
            self.assertEqual(math.copysign(1.0, v), -1.0)

    def test_lane_order_low_is_index_zero(self):
        self.assertEqual(self._half(1.0) << 16 | self._half(0.5), um.pack_half_2x16([0.5, 1.0]))

    def test_every_binary16_pattern_decodes_like_numpy(self):
        # Sweep all 65536 patterns once instead of spot-checking the codec.
        bad = []
        for bits in range(0x10000):
            got = um.unpack_half_2x16(bits | (bits << 16))[0]
            ref = float(np.array([bits], dtype=np.uint16).view(np.float16)[0])
            if math.isnan(ref):
                if not math.isnan(got):
                    bad.append(bits)
            elif got != ref:
                bad.append(bits)
        self.assertEqual(bad, [])


class FloatBitsOverflowTest(unittest.TestCase):
    def test_nan_inf_and_out_of_range_saturate(self):
        self.assertEqual(um.float_bits_to_uint(math.nan), 0x7FC00000)
        self.assertEqual(um.float_bits_to_uint(math.inf), 0x7F800000)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            self.assertEqual(um.float_bits_to_uint(1e40), 0x7F800000)
            self.assertEqual(um.float_bits_to_uint(-1e40), 0xFF800000)

    def test_bits_round_trip_including_subnormal(self):
        for bits in (0x7F800000, 0xFF800000, 0x00000001, 0x80000001):
            self.assertEqual(bits, um.float_bits_to_uint(um.uint_bits_to_float(bits)))


class FractalPrecisionTest(unittest.TestCase):
    BASE = {
        "time": 0.0,
        "zoomAmt": 0.0,
        "speed": 0.0,
        "offsetX": 0.0,
        "offsetY": 0.0,
        "rotation": 0.0,
        "centerX": 0.0,
        "centerY": 0.0,
        "iterations": 1,
        "mode": 0,
        "cutoff": 0.0,
    }

    def test_mandelbrot_escape_test_is_strict_at_16(self):
        # aspect 1, centerX -50: cx == zoom*(2*x - aspect) - 0*0.01 == 4.0
        # for x == 1.5 (rotation 0 leaves x unchanged), so |c|^2 == 16 exactly.
        b = dict(self.BASE, centerX=-50.0)
        self.assertEqual(F._mandelbrot(1.5, 0.5, b, 1.0), 1)  # |c|^2 == 16 does not escape
        self.assertEqual(F._mandelbrot(1.5 + 1e-6, 0.5, b, 1.0), 0.0)
        self.assertEqual(F._mandelbrot(1.499999, 0.5, b, 1.0), 1)

    def test_julia_cutoff_compares_truncated_float(self):
        b = dict(self.BASE, iterations=2)
        self.assertEqual(F._julia(0.2, 0.1, dict(b, cutoff=1.9), 1.0), 0.75)
        self.assertEqual(F._julia(0.2, 0.1, dict(b, cutoff=2.0), 1.0), 1)

    def test_fract_of_tiny_negative_rounds_to_one_in_float32(self):
        self.assertEqual(F._fract_f32(-1e-8), 1.0)
        self.assertEqual(F._fract_f32(0.5), 0.5)
        self.assertEqual(F._fract_f32(16777216.5), 0.5)

    def test_map_endpoints_are_f32_rounded(self):
        self.assertEqual(F._map_f32(0, 0, 100, 2, 0.5), 2.0)
        # The upper endpoint is not exactly 0.5: the reciprocal 1/100 is
        # rounded to float32 first, so the result is the f32 neighbour of 0.5.
        top = F._map_f32(100, 0, 100, 2, 0.5)
        self.assertEqual(top, 0.5000000596046448)
        self.assertNotEqual(top, 0.5)

    def test_hsv_wraps_negative_hue_into_unit_range(self):
        out = [0.0, 0.0, 0.0]
        F._hsv_to_rgb_f32(-1e-8, 1.0, 1.0, out)
        self.assertEqual(out, [1.0, 0.0, 0.0])


if __name__ == "__main__":
    unittest.main()
