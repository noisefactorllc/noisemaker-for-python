"""Integer rounding at the 2^24 precision boundary.

`_coerce` (noisemaker_cpu.renderer) is the production entry every render path
uses; these cases pin JS Math.round semantics for .5 ties (toward +infinity)
and the magnitude guard that refuses a half-boundary value *before* any
declared min/max clamp can absorb it.
"""

import unittest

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


if __name__ == "__main__":
    unittest.main()
