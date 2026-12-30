"""Retained assertions: nonfinite light direction components must be rejected.

Ported from the 82167e02 work to the 2.x Python compiler. A nonfinite
(Infinity/NaN) component of a ``vec3`` light direction must be reported once
as S002 and must never reach the compiled plan: the parameter falls back to its
declared default ``[0.5, 0.5, 1]``. A nonfinite array bound with ``let``
compiles the parameter to null instead of a silently zeroed vector. A finite
vector is preserved untouched.

Every expectation is read back from the real ``compile_dsl`` output, so these
assertions fail honestly on a compiler that silently keeps Infinity/NaN.
"""

from __future__ import annotations

import math
import unittest

import numpy as np

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

EFFECT_ID = "filter/celShading"
DEFAULT_LIGHT = [0.5, 0.5, 1]
CALL = "noise().celShading(lightDirection: {}).write(o0)"
SRC = "search synth, filter\n" + CALL + "\nrender(o0)\n"
LET_SRC = (
    "search synth, filter\n"
    "let v = [1 / 0, 0, 0]\n"
    "noise().celShading(lightDirection: v).write(o0)\n"
    "render(o0)\n"
)


def _compile(source):
    """Compile ``source`` and return (plan, compiled lightDirection)."""
    plan = compile_dsl(source, _meta()["effects"])
    steps = [
        s for s in plan["chains"][0]["steps"] if s.get("effect_id") == EFFECT_ID
    ]
    assert len(steps) == 1, f"expected one {EFFECT_ID} step, got {steps!r}"
    return plan, steps[0]["params"].get("lightDirection")


def _s002(plan):
    return [d for d in plan.get("diagnostics") or () if d.get("code") == "S002"]


def _pixels(source):
    return np.asarray(render_dsl(source, width=4, height=4).data)


class NonfiniteLightDirectionTest(unittest.TestCase):
    def assert_single_warning(self, plan, case):
        warnings = _s002(plan)
        self.assertEqual(
            len(warnings),
            1,
            f"{case}: expected one S002, diagnostics {plan.get('diagnostics')!r}",
        )
        self.assertEqual(warnings[0].get("severity"), "warning", f"{case}: {warnings[0]!r}")
        message = warnings[0].get("message") or ""
        self.assertTrue(message.strip(), f"{case}: empty S002 message {warnings[0]!r}")
        return warnings[0]

    def assert_falls_back(self, expression):
        plan, light = _compile(SRC.format(expression))
        self.assertEqual(
            light,
            DEFAULT_LIGHT,
            f"{expression} compiled {light!r}; diagnostics {plan.get('diagnostics')!r}",
        )
        self.assert_single_warning(plan, expression)
        for component in light:
            self.assertTrue(math.isfinite(component), f"{expression} compiled {light!r}")

    def test_declared_default_is_the_fallback(self):
        spec = _meta()["effects"][EFFECT_ID]["params"]["lightDirection"]
        self.assertEqual(spec["type"], "vec3")
        self.assertEqual(list(spec["default"]), DEFAULT_LIGHT)

    def test_positive_infinity_warns_and_falls_back(self):
        plan, light = _compile(SRC.format("vec3(1 / 0, 0, 0)"))
        self.assert_single_warning(plan, "vec3(1 / 0, 0, 0)")
        self.assertEqual(light, DEFAULT_LIGHT, f"S002 fallback compiled {light!r}")

    def test_negative_infinity_warns_and_falls_back(self):
        self.assert_falls_back("vec3(-1 / 0, 0, 0)")

    def test_nan_warns_and_falls_back(self):
        self.assert_falls_back("vec3(0 / 0, 0, 0)")

    def test_late_invalid_slot_warns_and_falls_back(self):
        self.assert_falls_back("vec3(0, 0, 1 / 0)")

    def test_literal_array_warns_and_falls_back(self):
        self.assert_falls_back("[1 / 0, 0, 0]")

    def test_let_nonfinite_array_compiles_to_null(self):
        plan, light = _compile(LET_SRC)
        self.assert_single_warning(plan, "let v = [1 / 0, 0, 0]")
        self.assertIsNone(light, f"let-bound nonfinite array got {light!r}, expected null")

    def test_finite_vector_is_preserved(self):
        plan, light = _compile(SRC.format("vec3(0.1, 0.2, 0.3)"))
        self.assertEqual(_s002(plan), [], f"unexpected S002 {_s002(plan)!r}")
        self.assertEqual(light, [0.1, 0.2, 0.3])
        for component in light:
            self.assertTrue(math.isfinite(component), f"compiled {light!r}")

    def test_finite_literal_array_is_preserved(self):
        plan, light = _compile(SRC.format("[0.1, 0.2, 0.3]"))
        self.assertEqual(_s002(plan), [], f"unexpected S002 {_s002(plan)!r}")
        self.assertEqual(light, [0.1, 0.2, 0.3])

    def test_nonfinite_component_after_first_position_is_reported(self):
        # One diagnostic per argument: the port stops at the first offending
        # component, even when more than one is nonfinite.
        for expression in ("vec3(0.1, 1 / 0, 0.3)", "[0.1, 0.2, 1 / 0]"):
            with self.subTest(expression=expression):
                plan, light = _compile(SRC.format(expression))
                self.assert_single_warning(plan, expression)
                self.assertEqual(light, DEFAULT_LIGHT, f"{expression} compiled {light!r}")

    def test_let_nonfinite_array_after_first_position_compiles_to_null(self):
        source = (
            "search synth, filter\n"
            "let v = [0.1, 1 / 0, 0.3]\n"
            + CALL.format("v")
            + "\nrender(o0)\n"
        )
        plan, light = _compile(source)
        self.assert_single_warning(plan, "let v = [0.1, 1 / 0, 0.3]")
        self.assertIsNone(light, f"let-bound nonfinite array got {light!r}, expected null")

    def test_nonfinite_light_never_reaches_the_rendered_frame(self):
        for expression in (
            "vec3(1 / 0, 0, 0)",
            "[1 / 0, 0, 0]",
            "vec3(0.1, 1 / 0, 0.3)",
            "vec3(0.1, 0 / 0, 0.3)",
        ):
            with self.subTest(expression=expression):
                self.assertTrue(
                    np.all(np.isfinite(_pixels(SRC.format(expression)))),
                    f"{expression} produced a nonfinite pixel",
                )
        self.assertTrue(
            np.all(np.isfinite(_pixels(LET_SRC))),
            "let-bound nonfinite array produced a nonfinite pixel",
        )


if __name__ == "__main__":
    unittest.main()
