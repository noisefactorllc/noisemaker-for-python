"""Stdlib-only regression tests for osc()/automation DSL argument edge cases.

Companion to tests/test_dsl_osc_automation.py (which needs pytest). Complements
it with compile-shape assertions for every osc() field, plus the invalid
argument diagnostics. Run:

    PYTHONPATH=src python3 -m unittest tests.test_dsl_osc_automation_2x -v
"""

import contextlib
import io
import json
import math
import unittest
from pathlib import Path

from noisemaker_cpu.automation import evaluate_automation, resolve_automation_uniform
from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

# Exponents are not part of a literal in this grammar; this digit run overflows
# to ``inf`` like the old ``1e400`` spelling did.
OVERFLOWING_LITERAL = "1" + "0" * 400
_DEFAULTS = {"type": "Oscillator", "oscType": 0, "min": 0, "max": 1, "speed": 1, "offset": 0, "seed": 1}


def _level(call, src=None):
    """Compile `call` into the `level` param of filter/threshold."""
    source = src or f"search synth, filter\nnoise().threshold(level: {call}).write(o0)\nrender(o0)"
    plan = compile_dsl(source, EFFECTS)
    return plan["chains"][0]["steps"][1]["params"]["level"]


class OscFieldTests(unittest.TestCase):
    def test_defaults_and_positional_fill(self):
        self.assertEqual(_level("osc()"), _DEFAULTS)
        self.assertEqual(_level("osc(3)")["oscType"], 3)
        # Positional order is type, min, max, speed, offset, seed.
        self.assertEqual(
            _level("osc(0, 0.2, 0.8, 2, 0.5, 42)"),
            {"type": "Oscillator", "oscType": 0, "min": 0.2, "max": 0.8,
             "speed": 2.0, "offset": 0.5, "seed": 42.0},
        )
        # Surplus positional arguments are ignored, not shifted into seed.
        self.assertEqual(_level("osc(0,0,1,1,0,1,99)")["seed"], 1.0)

    def test_min_max_clamp_to_unit_interval(self):
        self.assertEqual(_level("osc(min: -0.5)")["min"], 0.0)
        self.assertEqual(_level("osc(min: 1 - 2)")["min"], 0.0)
        self.assertEqual(_level("osc(min: 0.5 + 0.5)")["min"], 1.0)
        clamped = _level("osc(2, 5, -5, 100, 9, 0)")
        self.assertEqual((clamped["min"], clamped["max"]), (1.0, 0.0))
        # speed/offset/seed are not clamped.
        self.assertEqual(clamped["speed"], 100.0)
        self.assertEqual(clamped["offset"], 9.0)

    def test_repeated_named_argument_last_wins(self):
        self.assertEqual(_level("osc(min: 0.2, min: 0.3)")["min"], 0.3)
        # sine (0) and any first value 0 cannot distinguish first-wins from
        # last-wins; tri (1) does, in both orders.
        self.assertEqual(_level("osc(type: 0, type: tri)")["oscType"], 1)
        self.assertEqual(_level("osc(type: tri, type: 0)")["oscType"], 0)
        # A later invalid value is still validated, not shadowed away.
        with self.assertRaisesRegex(DslError, "min must be a number"):
            _level("osc(min: 0.3, min: [1,2])")


class OscTypeTests(unittest.TestCase):
    def test_integral_float_and_named_types(self):
        self.assertEqual(_level("osc(type: 2.0)")["oscType"], 2)
        self.assertEqual(_level("osc(type: 6.0)")["oscType"], 6)
        self.assertEqual(_level("osc(type: 0.0)")["oscType"], 0)
        self.assertEqual(_level("osc(type: sine)")["oscType"], 0)
        self.assertEqual(_level('osc(type: "sine")')["oscType"], 0)
        self.assertEqual(_level('osc(type: "oscKind.tri")')["oscType"], 1)
        self.assertEqual(_level('osc(type: "oscKind.square")')["oscType"], 4)
        # noise1d is a documented alias for noise (5).
        self.assertEqual(_level("osc(type: noise1d)")["oscType"], 5)
        # A let binding resolves before the type check.
        self.assertEqual(_level("osc(type: t)", "search synth, filter\nlet t = 2\n"
                               "noise().threshold(level: osc(type: t)).write(o0)\nrender(o0)")["oscType"], 2)

    def test_out_of_range_and_non_integral_types_report_osc_kind(self):
        for call in ("osc(type: 7)", "osc(type: -1)", "osc(type: 6.5)", "osc(type: 6.0000001)"):
            with self.assertRaisesRegex(DslError, r"oscKind value \(0-6\)"):
                _level(call)
        # Non-numeric types get the shorter diagnostic (no numeric range).
        for call in ("osc(type: true)", 'osc(type: "wobble")', "osc(type: none)",
                     "osc(type: audioBand.low)", "osc(osc(sine))"):
            with self.assertRaisesRegex(DslError, "oscKind"):
                _level(call)


class OscInvalidArgumentTests(unittest.TestCase):
    def test_unknown_parameter_lists_the_valid_names(self):
        with self.assertRaisesRegex(DslError, r"unknown parameter 'phase'; valid: type, min, max, speed, offset, seed"):
            _level("osc(type: sine, phase: 1)")
        with self.assertRaisesRegex(DslError, r"unknown parameter 'extra'"):
            _level("osc(type: 0, min: 0, max: 1, speed: 1, offset: 0, seed: 1, extra: 2)")

    def test_non_numeric_and_non_finite_fields_report_the_field(self):
        for call in ("osc(min: null)", "osc(min: [1,2])", "osc(min: 'a')", "osc(min: vec2(0,1))"):
            with self.assertRaisesRegex(DslError, r"osc\(\) min must be a number or a nested osc\(\)"):
                _level(call)
        with self.assertRaisesRegex(DslError, r"osc\(\) speed must be a number"):
            _level(f"osc(speed: {OVERFLOWING_LITERAL})")
        with self.assertRaisesRegex(DslError, r"osc\(\) min must be a number"):
            _level("osc(min: 1 % 0)")

    def test_empty_slots_and_mixed_modes_are_rejected(self):
        with self.assertRaisesRegex(DslError, "Expected DSL value"):
            _level("osc(min: )")
        with self.assertRaisesRegex(DslError, "Expected DSL value"):
            _level("osc(,)")
        with self.assertRaisesRegex(DslError, "Cannot mix positional and named arguments"):
            _level("osc(0.2, min: 0.3)")
        # A trailing comma is legal.
        self.assertEqual(_level("osc(min: 0.5, max: 0.6,)")["max"], 0.6)


class OscNestingTests(unittest.TestCase):
    @staticmethod
    def _nested(depth):
        node = "osc(type: sine)"
        for _ in range(depth):
            node = f"osc(type: sine, min: {node})"
        return node

    def test_nested_osc_field_is_preserved(self):
        level = _level("osc(type: 2, min: osc(0, 0.1, 0.2))")
        self.assertEqual(level["min"]["type"], "Oscillator")
        self.assertEqual(level["min"]["max"], 0.2)
        self.assertEqual(level["oscType"], 2)

    def test_depth_limit_is_eight(self):
        self.assertEqual(_level(self._nested(8))["min"]["type"], "Oscillator")
        with self.assertRaisesRegex(DslError, "maximum depth of 8"):
            _level(self._nested(9))

    def test_nested_speed_is_kept_and_evaluates_finitely(self):
        # A nested osc() as `speed` is frequency modulation: it is preserved at
        # compile time and integrated at evaluation time, staying finite.
        level = _level("osc(type: 0, speed: osc(type: 0, min: 0.5, max: 2))")
        self.assertEqual(level["speed"]["type"], "Oscillator")
        for step in range(5):
            value = evaluate_automation(level, step / 4)
            self.assertTrue(math.isfinite(value))
            self.assertGreaterEqual(value, 0.0 - 1e-9)
            self.assertLessEqual(value, 1.0 + 1e-9)


class OscEvaluationEdgeTests(unittest.TestCase):
    def test_zero_speed_freezes_the_waveform(self):
        for kind in range(5):
            frozen = _level(f"osc(type: {kind}, speed: 0)")
            self.assertEqual(evaluate_automation(frozen, 0.37), evaluate_automation(frozen, 0))
        for kind in (5, 6):
            frozen = _level(f"osc(type: {kind}, speed: 0, seed: 0)")
            self.assertEqual(evaluate_automation(frozen, 0.37), evaluate_automation(frozen, 0))

    def test_inverted_range_interpolates_downward(self):
        # A decreasing range lerps as min + (max - min) * wave: sine and triangle
        # hit wave 0/0.5/1 at t=0/0.25/0.5, so the value runs 0.9 -> 0.5 -> 0.1.
        for kind in (0, 1):
            inverted = _level(f"osc(type: {kind}, min: 0.9, max: 0.1)")
            for time, want in ((0.0, 0.9), (0.25, 0.5), (0.5, 0.1)):
                self.assertAlmostEqual(evaluate_automation(inverted, time), want, places=9)
        # Saw runs its ramp the other way: 0.9 at t=0, 0.5 halfway through.
        saw = _level("osc(type: 2, min: 0.9, max: 0.1)")
        self.assertAlmostEqual(evaluate_automation(saw, 0.0), 0.9, places=9)
        self.assertAlmostEqual(evaluate_automation(saw, 0.5), 0.5, places=9)
        # Unscaled resolve reaches the low end at the sine peak.
        self.assertAlmostEqual(resolve_automation_uniform(
            {"type": "Oscillator", "oscType": 0, "min": 0.9, "max": 0.1,
             "speed": 1, "offset": 0, "seed": 1}, 0.5, None), 0.1, places=12)

    def test_negative_speed_mirrors_the_waveform(self):
        forward = _level("osc(0, 0, 1, 1)")
        backward = _level("osc(0, 0, 1, -1)")
        for time in (0.1, 0.35, 0.5):
            self.assertAlmostEqual(evaluate_automation(backward, time),
                                   evaluate_automation(forward, -time), places=9)

    def test_offset_shifts_phase_and_wraps(self):
        # sine peaks at t=0 when offset is 0.5.
        self.assertAlmostEqual(evaluate_automation(_level("osc(type: 0, offset: 0.5)"), 0.0), 1.0, places=9)
        # saw is periodic in whole-turn offsets: -0.25 and 0.75 coincide everywhere.
        negative = _level("osc(type: 2, offset: -0.25)")
        positive = _level("osc(type: 2, offset: 0.75)")
        for time in (0.1, 0.6, 0.9):
            self.assertAlmostEqual(evaluate_automation(negative, time),
                                   evaluate_automation(positive, time), places=9)

    def test_seed_zero_is_kept_not_defaulted(self):
        # seed defaults to 1; an explicit 0 must survive to the noise oscillator.
        self.assertEqual(_level("osc(seed: 0)")["seed"], 0.0)
        self.assertEqual(_level("osc()")["seed"], 1)

    def test_bool_fields_coerce_like_numbers(self):
        level = _level("osc(min: true, max: false)")
        self.assertEqual((level["min"], level["max"]), (1, 0))

    def test_unsupported_input_falls_back_to_the_field_default(self):
        # midi()/audio() warn and are dropped, leaving the field default in place.
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            level = _level("osc(min: midi(channel: 1))")
        self.assertEqual(level["min"], 0)
        self.assertIn("midi() is unsupported", err.getvalue())

    def test_golden_fixture_still_matches(self):
        fixture = json.loads((Path(__file__).parent / "data" / "osc-automation-golden.json").read_text())
        specs = [None, {"min": 0, "max": 1}, {"min": -2, "max": 3}, {"type": "int"}, {"type": "int", "min": 1, "max": 5}]
        self.assertEqual(len(fixture["cases"]), 1960)
        for case in fixture["cases"]:
            resolved = resolve_automation_uniform(case["config"], case["time"], specs[case["specIndex"]])
            self.assertEqual(resolved, case["expected"],
                             f'{case["label"]} t={case["time"]} spec={case["specIndex"]}')

    def test_every_osc_kind_evaluates_inside_its_range(self):
        for kind in range(7):
            osc = _level(f"osc(type: {kind}, min: 0.25, max: 0.75)")
            for step in range(9):
                value = evaluate_automation(osc, step / 8)
                self.assertTrue(math.isfinite(value))
                self.assertGreaterEqual(value, 0.25 - 1e-9)
                self.assertLessEqual(value, 0.75 + 1e-9)


if __name__ == "__main__":
    unittest.main()
