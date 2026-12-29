"""Integer rounding at the 2^24 precision boundary.

`_coerce` (noisemaker_cpu.renderer) is the production entry every render path
uses; these cases pin JS Math.round semantics for .5 ties (toward +infinity)
and the magnitude guard that refuses a half-boundary value *before* any
declared min/max clamp can absorb it.
"""

import unittest

import numpy as np

from noisemaker_cpu.renderer import ParameterRangeError, _coerce

RANGE_SPEC = {"type": "int", "min": -16777215, "max": 16777215}


class IntegerPrecisionTest(unittest.TestCase):
    def test_positive_half_boundary_is_refused_before_clamp(self):
        # 16777215.5 would satisfy the declared max after Math.round (16777215),
        # yet the 2^24 magnitude guard must reject the raw value first.
        for value in (16777215.5, "16777215.5"):
            with self.subTest(value=value):
                with self.assertRaises(ParameterRangeError) as raised:
                    _coerce(RANGE_SPEC, value, "n")
                message = str(raised.exception)
                self.assertIn("2^24", message)
                self.assertNotIn("at most", message)

    def test_negative_half_boundary_rounds_up_to_boundary(self):
        # Math.round(-16777215.5) is -16777215 (ties go toward +infinity), which
        # stays inside the discrete range; guard against ties-away-from-zero.
        for value in (-16777215.5, "-16777215.5"):
            with self.subTest(value=value):
                self.assertEqual(_coerce(RANGE_SPEC, value, "n"), -16777215)

    def test_half_ties_round_up_toward_positive_infinity(self):
        self.assertEqual(_coerce(RANGE_SPEC, -1.5, "n"), -1)
        self.assertEqual(_coerce(RANGE_SPEC, "-1.5", "n"), -1)

    def test_float32_boundary_snaps_to_exactly_2_24_and_is_refused(self):
        # No float32 value exists between 16777215 and 16777216: the nearest
        # float32 to either half-boundary is +-2^24 itself, so a float32 input
        # that looks like "just below the limit" is already over it.
        for value in (np.float32(16777215.5), np.float32(-16777215.5)):
            with self.subTest(value=float(value)):
                self.assertEqual(abs(float(value)), 16777216.0)
                with self.assertRaises(ParameterRangeError) as raised:
                    _coerce(RANGE_SPEC, value, "n")
                self.assertIn("2^24", str(raised.exception))

    def test_float32_largest_representable_integer_below_the_limit_passes(self):
        # 16777215 is a float32-representable integer, so the boundary guard
        # must not consume it; -16777215 mirrors it.
        for value in (np.float32(16777215.0), np.float32(-16777215.0)):
            with self.subTest(value=float(value)):
                self.assertEqual(_coerce(RANGE_SPEC, value, "n"), int(float(value)))
        self.assertEqual(_coerce(RANGE_SPEC, np.int32(16777215), "n"), 16777215)

    def test_decimal_string_reaching_2_24_is_refused_not_clamped(self):
        # Text cannot hide a 2^24 magnitude behind the declared max: the raw
        # guard sees the parsed number before any rounding or clamp.
        for value in ("16777216", "-16777216", "1.6777216e7", "-16777215.9"):
            with self.subTest(value=value):
                with self.assertRaises(ParameterRangeError) as raised:
                    _coerce(RANGE_SPEC, value, "n")
                message = str(raised.exception)
                self.assertIn("2^24", message)
                self.assertNotIn("at most", message)
        # ...while the largest in-range value spelled as an exponent and the
        # just-under-limit fraction both survive.
        self.assertEqual(_coerce(RANGE_SPEC, "1.6777215e7", "n"), 16777215)
        self.assertEqual(_coerce(RANGE_SPEC, 16777215.4, "n"), 16777215)

    def test_post_round_gate_beats_the_declared_max(self):
        # 16777215.9 passes the raw magnitude guard and exceeds the declared
        # max too, but rounding to 16777216 is reported as the 2^24 breach.
        with self.assertRaises(ParameterRangeError) as raised:
            _coerce(RANGE_SPEC, 16777215.9, "n")
        message = str(raised.exception)
        self.assertIn("2^24", message)
        self.assertNotIn("at most", message)

    def test_non_finite_input_is_a_type_error(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    _coerce(RANGE_SPEC, value, "n")


if __name__ == "__main__":
    unittest.main()
