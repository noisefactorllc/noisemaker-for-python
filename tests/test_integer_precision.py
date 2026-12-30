"""Integer rounding at the 2^24 precision boundary.

`_coerce` (noisemaker_cpu.renderer) is the production entry every render path
uses; these cases pin JS Math.round semantics for .5 ties (toward +infinity)
and the magnitude guard that refuses a half-boundary value *before* any
declared min/max clamp can absorb it.
"""

import os
import sys
import unittest
from decimal import Decimal
from fractions import Fraction

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.renderer import ParameterRangeError, _coerce, coerce_discrete_int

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

    def test_int_beyond_the_double_range_is_a_type_error(self):
        # 10**400 has no float64 value at all. The contract for an unusable
        # integer is the same TypeError that NaN and inf get; converting first
        # must not leak the interpreter's OverflowError out of the coercion.
        huge = 10**400
        for spec in (RANGE_SPEC, {"type": "int"}, {"type": "enum"}):
            with self.subTest(spec=spec["type"]):
                with self.assertRaises(TypeError) as raised:
                    _coerce(spec, huge, "n")
                self.assertNotIsInstance(raised.exception, ParameterRangeError)
        # The same value on a float parameter is a non-finite number, and the
        # negative twin must behave identically (no sign-dependent path).
        for value in (huge, -huge):
            with self.subTest(sign=value > 0):
                with self.assertRaisesRegex(TypeError, "must be a finite number"):
                    _coerce({"type": "float", "min": 0, "max": 1}, value, "n")
        # A non-builtin numeric of the same magnitude (Fraction, arbitrary
        # precision Decimal) raises OverflowError inside float(); it must reach
        # the caller as the identical TypeError, not as that interpreter error.
        for value in (Fraction(huge), Fraction(-huge), Decimal("1e400")):
            with self.subTest(value=type(value).__name__, sign=value > 0):
                for spec in (RANGE_SPEC, {"type": "int"}, {"type": "enum"}):
                    with self.assertRaises(TypeError) as raised:
                        _coerce(spec, value, "n")
                    self.assertNotIsInstance(raised.exception, ParameterRangeError)
        # coerce_discrete_int is the shared integer gate: same refusal there.
        with self.assertRaisesRegex(TypeError, "must be an integer"):
            coerce_discrete_int(huge, name="n")
        with self.assertRaisesRegex(TypeError, "must be an integer"):
            coerce_discrete_int(Fraction(huge), name="n")

    def test_member_index_without_a_finite_value_is_a_type_error(self):
        # An enum/member index truncates to an int, so it needs the same
        # finite-number gate the int branch gets. Without it 10**400 and an
        # unbounded Decimal silently become a garbage index (1 followed by 400
        # zeros, truncated by int()'s digit limit) and an infinite Decimal
        # leaks the interpreter's OverflowError out of the coercion.
        huge = 10**400
        for kind in ("enum", "member"):
            for value in (huge, -huge, Decimal("1e400"), Decimal("Infinity"), Decimal("-Infinity")):
                with self.subTest(kind=kind, value=str(value)[:12]):
                    with self.assertRaises(TypeError) as raised:
                        _coerce({"type": kind}, value, "n")
                    self.assertNotIsInstance(raised.exception, ParameterRangeError)

    def test_clamp_path_cannot_lift_a_value_onto_the_2_24_bound(self):
        # A declared bound may itself sit on (or past) 2^24. Clamping is not an
        # escape from the discrete bound: a lower bound is applied after the
        # guards, so it could push a valid 0 back onto the refused magnitude.
        for bounds in (
            {"min_val": 16777216},
            {"min_val": 16777216, "max_val": 2**25},
            {"max_val": -16777216},
        ):
            with self.subTest(bounds=bounds):
                with self.assertRaises(ParameterRangeError) as raised:
                    coerce_discrete_int(0, clamp=True, name="n", **bounds)
                self.assertIn("2^24", str(raised.exception))
        # A bound that only pulls the value back inside is still just a clamp.
        self.assertEqual(coerce_discrete_int(0, clamp=True, max_val=16777216, name="n"), 0)
        self.assertEqual(coerce_discrete_int(0, clamp=True, max_val=5, name="n"), 0)
        self.assertEqual(
            coerce_discrete_int(0, clamp=True, min_val=5, max_val=9, name="n"), 5
        )
        self.assertEqual(
            coerce_discrete_int(0, clamp=True, min_val=-16777215, max_val=-1, name="n"), -1
        )
        self.assertEqual(
            coerce_discrete_int(0, clamp=True, min_val=1, max_val=16777215, name="n"), 1
        )

    def test_a_declared_bound_is_read_through_the_same_rounding(self):
        # The clamp re-reads each bound with JS Math.round, so a fractional
        # bound can *become* 2^24 and must be refused there too, not only when
        # it is written as an integer. A bound that rounds back inside is fine.
        for bounds in ({"min_val": 16777215.5}, {"min_val": 16777216.4}):
            with self.subTest(bounds=bounds):
                with self.assertRaises(ParameterRangeError) as raised:
                    coerce_discrete_int(0, clamp=True, name="n", **bounds)
                self.assertIn("2^24", str(raised.exception))
        # -16777215.5 rounds toward +infinity to -16777215, which is inside.
        self.assertEqual(coerce_discrete_int(0, clamp=True, name="n", min_val=-16777215.5), 0)
        self.assertEqual(
            coerce_discrete_int(-16777215, clamp=True, name="n", max_val=-16777215.5), -16777215
        )
        self.assertEqual(coerce_discrete_int(0, clamp=True, name="n", max_val=16777215.4), 0)
        # Without clamp the bounds are inert, so an out-of-range one changes
        # nothing about the value that comes back.
        self.assertEqual(coerce_discrete_int(5, name="n", min_val=10, max_val=(1 << 24)), 5)

    def test_catalog_declares_no_discrete_value_at_the_2_24_bound(self):
        # A declared `choices` value or an int bound is copied into the render
        # without passing coerce_discrete_int (int/enum/member choices go
        # through a bare int(); bounds are only compared). That is only safe
        # while the catalog itself stays inside the gate, so pin it: no int,
        # enum or member choice and no integer min/max may reach 2^24.
        from noisemaker_cpu.renderer import DISCRETE_INT_LIMIT, _meta

        offenders = []
        for effect_id, effect in _meta()["effects"].items():
            for param, spec in (effect.get("params") or {}).items():
                if spec.get("type") not in ("int", "enum", "member"):
                    continue
                for bound in ("min", "max"):
                    value = spec.get(bound)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        if abs(value) >= DISCRETE_INT_LIMIT:
                            offenders.append((effect_id, param, bound, value))
                choices = spec.get("choices") if isinstance(spec.get("choices"), dict) else {}
                for choice, value in choices.items():
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        if abs(value) >= DISCRETE_INT_LIMIT:
                            offenders.append((effect_id, param, choice, value))
        self.assertEqual(offenders, [])

    def test_member_index_still_truncates_a_finite_number(self):
        # The guard must not change how an ordinary index is read: JS `int`
        # truncation toward zero stays, and a declared choice value is not
        # re-read through the float path.
        for kind in ("enum", "member"):
            with self.subTest(kind=kind):
                self.assertEqual(_coerce({"type": kind}, 2.7, "n"), 2)
                self.assertEqual(_coerce({"type": kind}, -2.7, "n"), -2)
                self.assertEqual(_coerce({"type": kind, "choices": {"first": 3}}, "first", "n"), 3)
                self.assertEqual(_coerce({"type": kind}, np.int64(5), "n"), 5)


    def test_non_finite_or_unrepresentable_clamp_bound_is_a_type_error(self):
        # A bound is copied into the result after the value's own guards, so it
        # must not smuggle in what they refuse. Before this guard, float(nan)
        # leaked ValueError('cannot convert float NaN to integer') out of the
        # coercion (via int(_js_round(...))), infinities and 10**400 leaked
        # OverflowError. Every unusable bound is the same TypeError a value
        # would get, and the error is never ParameterRangeError.
        for bounds in (
            {"min_val": float("nan")},
            {"max_val": float("nan")},
            {"min_val": float("inf")},
            {"max_val": float("inf")},
            {"min_val": float("-inf")},
            {"max_val": float("-inf")},
            {"min_val": Decimal("Infinity")},
            {"max_val": Decimal("-Infinity")},
            {"min_val": 10**400},
            {"max_val": -(10**400)},
            {"min_val": Fraction(10**400)},
        ):
            with self.subTest(bounds=sorted(bounds)):
                with self.assertRaises(TypeError) as raised:
                    coerce_discrete_int(0, clamp=True, name="n", **bounds)
                self.assertNotIsInstance(raised.exception, ParameterRangeError)
                self.assertIn("bound", str(raised.exception))
        # A bound is rejected even when the value itself would have been
        # clamped away by it, and even when the other bound is usable.
        with self.assertRaises(TypeError):
            coerce_discrete_int(5, clamp=True, name="n", min_val=float("nan"), max_val=9)
        with self.assertRaises(TypeError):
            coerce_discrete_int(5, clamp=True, name="n", min_val=1, max_val=float("inf"))
        # Usable finite bounds keep their existing behavior (no regression in
        # the clamp path, including a fractional bound read through JS round).
        self.assertEqual(coerce_discrete_int(0, clamp=True, min_val=5, max_val=9, name="n"), 5)
        self.assertEqual(coerce_discrete_int(0, clamp=True, max_val=-1, name="n"), -1)
        self.assertEqual(coerce_discrete_int(0, clamp=True, min_val=0.5, name="n"), 1)
        self.assertEqual(coerce_discrete_int(0, clamp=True, max_val=-0.5, name="n"), 0)


if __name__ == "__main__":
    unittest.main()
