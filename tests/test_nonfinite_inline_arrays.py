"""Stdlib regressions: nonfinite inline array literals for mat3 and color.

``renderCubemap3d.cubeBasis`` (``type: mat3``) and ``solid.color``
(``type: color``) accept inline array literals. A nonfinite (Infinity/NaN)
element of such a literal must produce exactly one S002 warning per offending
element, each naming the invalid value, and the parameter must fall back to its
whole declared identity/neutral default — never to a partially zeroed array and
never to a plan carrying ``inf``/``nan``. Finite inline literals are preserved
untouched.

Every expectation is read back from the real ``compile_dsl`` output. This file
imports only the standard library plus the package itself, so it runs with
``python3 -m unittest`` and needs no pytest.
"""

from __future__ import annotations

import math
import unittest

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

MAT3_EFFECT = "render/renderCubemap3d"
COLOR_EFFECT = "synth/solid"
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1]
NEUTRAL = [0.5, 0.5, 0.5]

MAT3_SRC = (
    "search synth3d, render\n"
    "noise3d(volumeSize: 4, seed: 0).renderCubemap3d(volumeSize: 4, cubeBasis: {})"
    ".write(o0)\n"
    "render(o0)\n"
)
COLOR_SRC = "search synth\nsolid(color: {}).write(o0)\nrender(o0)\n"


def _compile(source, effect_id, name):
    """Compile ``source`` and return (plan, compiled parameter value)."""
    plan = compile_dsl(source, _meta()["effects"])
    steps = [s for s in plan["chains"][0]["steps"] if s.get("effect_id") == effect_id]
    assert len(steps) == 1, f"expected one {effect_id} step, got {steps!r}"
    return plan, steps[0]["params"].get(name)


def _s002(plan):
    return [d for d in plan.get("diagnostics") or () if d.get("code") == "S002"]


class NonfiniteInlineArrayTest(unittest.TestCase):
    def assert_one_warning_per_element(self, plan, case, values):
        warnings = _s002(plan)
        self.assertEqual(
            len(warnings),
            len(values),
            f"{case}: expected {len(values)} S002, diagnostics {plan.get('diagnostics')!r}",
        )
        lowered = [w.get("message") or "" for w in warnings]
        for warning in warnings:
            self.assertEqual(warning.get("severity"), "warning", f"{case}: {warning!r}")
            self.assertTrue((warning.get("message") or "").strip(), f"{case}: {warning!r}")
        for value in values:
            self.assertTrue(
                any(value in message for message in lowered),
                f"{case}: no S002 names {value!r}: {lowered!r}",
            )

    def assert_falls_back(self, case, expr, effect_id, name, expected, expected_values):
        plan, value = _compile(
            (MAT3_SRC if effect_id == MAT3_EFFECT else COLOR_SRC).format(expr),
            effect_id,
            name,
        )
        self.assertEqual(
            value,
            expected,
            f"{case}: {expr} compiled {value!r}; diagnostics {plan.get('diagnostics')!r}",
        )
        for component in value:
            self.assertTrue(math.isfinite(component), f"{case}: compiled {value!r}")
        self.assert_one_warning_per_element(plan, case, expected_values)

    # --- mat3: identity fallback -------------------------------------------

    def test_mat3_positive_infinity_falls_back_to_identity(self):
        self.assert_falls_back(
            "mat3 +inf", "[1 / 0, 0, 0, 0, 1, 0, 0, 0, 1]", MAT3_EFFECT, "cubeBasis", IDENTITY, ["inf"]
        )

    def test_mat3_negative_infinity_falls_back_to_identity(self):
        self.assert_falls_back(
            "mat3 -inf", "[-1 / 0, 0, 0, 0, 1, 0, 0, 0, 1]", MAT3_EFFECT, "cubeBasis", IDENTITY, ["-inf"]
        )

    def test_mat3_nan_falls_back_to_identity(self):
        self.assert_falls_back(
            "mat3 nan", "[0 / 0, 0, 0, 0, 1, 0, 0, 0, 1]", MAT3_EFFECT, "cubeBasis", IDENTITY, ["nan"]
        )

    def test_mat3_late_invalid_slot_falls_back_to_identity(self):
        self.assert_falls_back(
            "mat3 late slot", "[1, 0, 0, 0, 1, 0, 0, 0, 1 / 0]", MAT3_EFFECT, "cubeBasis", IDENTITY, ["inf"]
        )

    def test_mat3_each_nonfinite_element_warns_once(self):
        self.assert_falls_back(
            "mat3 three bad",
            "[1 / 0, 0, 0, 0, 0 / 0, 0, 0, 0, -1 / 0]",
            MAT3_EFFECT,
            "cubeBasis",
            IDENTITY,
            ["inf", "nan", "-inf"],
        )

    # --- color: neutral fallback -------------------------------------------

    def test_color_nan_falls_back_to_neutral(self):
        self.assert_falls_back("color nan", "[0 / 0, 1, 1]", COLOR_EFFECT, "color", NEUTRAL, ["nan"])

    def test_color_positive_infinity_falls_back_to_neutral(self):
        self.assert_falls_back("color +inf", "[1 / 0, 1, 1]", COLOR_EFFECT, "color", NEUTRAL, ["inf"])

    def test_color_negative_infinity_falls_back_to_neutral(self):
        self.assert_falls_back("color -inf", "[-1 / 0, 1, 1]", COLOR_EFFECT, "color", NEUTRAL, ["-inf"])

    def test_color_rgba_literal_falls_back_to_neutral(self):
        self.assert_falls_back(
            "color rgba nan", "[0 / 0, 1, 1, 1]", COLOR_EFFECT, "color", NEUTRAL, ["nan"]
        )

    # --- finite literals are preserved -------------------------------------

    def test_finite_mat3_inline_literal_is_preserved(self):
        plan, value = _compile(MAT3_SRC.format("[1, 0, 0, 0, 1, 0, 0, 0, 1]"), MAT3_EFFECT, "cubeBasis")
        self.assertEqual(_s002(plan), [], f"unexpected S002 {_s002(plan)!r}")
        self.assertEqual(value, [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0])

    def test_finite_color_inline_literal_is_preserved(self):
        plan, value = _compile(COLOR_SRC.format("[0.1, 0.2, 0.3]"), COLOR_EFFECT, "color")
        self.assertEqual(_s002(plan), [], f"unexpected S002 {_s002(plan)!r}")
        self.assertEqual(value, [0.1, 0.2, 0.3])

    # --- declared defaults are the documented fallbacks ---------------------

    def test_declared_defaults_match_fallbacks(self):
        effects = _meta()["effects"]
        mat3 = effects[MAT3_EFFECT]["params"]["cubeBasis"]
        color = effects[COLOR_EFFECT]["params"]["color"]
        self.assertEqual(mat3["type"], "mat3")
        self.assertEqual(list(mat3["default"]), IDENTITY)
        self.assertEqual(color["type"], "color")
        self.assertEqual(list(color["default"]), NEUTRAL)

    # --- the rendered result never carries inf/nan --------------------------

    def test_nonfinite_color_render_is_finite(self):
        surface = render_dsl(COLOR_SRC.format("[0 / 0, 1, 1]"), width=2, height=2)
        for sample in surface.data:
            self.assertTrue(math.isfinite(sample), f"nonfinite pixel in {list(surface.data)!r}")
        rgba = list(surface.to_rgba8())
        self.assertEqual(rgba[:4], [128, 128, 128, 255])


if __name__ == "__main__":
    unittest.main()
