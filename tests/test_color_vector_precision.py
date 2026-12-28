"""Color parameters must keep numeric precision: no 8-bit hex quantization.

The 2.x DSL lets a ``color`` parameter take ``vec3``/``vec4`` literals. The
compiled plan must carry the written numbers, and re-emitting them as DSL text
and compiling again must land on the same float32 bits. An 8-bit round trip
(``round(v * 255) / 255``) would turn ``0.1`` into ``26/255 == 0.10196078...``;
these cases pin that it does not happen for either 3- or 4-channel vectors, and
that HDR components above 1.0 survive unchanged instead of being clamped.

Every expectation is read from the shipped ``compile_dsl``/``render_dsl``
output (no fixtures), so a quantizing compiler fails here honestly.
"""

from __future__ import annotations

import math
import unittest

import numpy as np

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _coerce, _meta, render_dsl
from noisemaker_cpu.texture_format import _float16_truncate
from noisemaker_cpu.tiling import _js_number_string

EFFECTS = _meta()["effects"]

# The 8-bit value 0.1 would collapse to if a color were stored as hex.
QUANTIZED_0_1 = 26 / 255.0

VEC3 = [0.1, 0.25, 0.75]
VEC4 = [0.1, 0.25, 0.75, 0.5]
HDR = [2.5, 1.75, 0.1]


def _as_dsl(vector):
    """Emit ``vector`` as DSL text with the repo's ECMAScript number format."""
    return "vec%d(%s)" % (len(vector), ", ".join(_js_number_string(float(v)) for v in vector))


def _params(source, effect_id):
    plan = compile_dsl(source, EFFECTS)
    steps = [s for s in plan["chains"][0]["steps"] if s.get("effect_id") == effect_id]
    assert len(steps) == 1, "expected one %s step, got %r" % (effect_id, steps)
    return plan, steps[0]["params"]


def _source(effect_id, name, text):
    """Build a renderable DSL program passing ``text`` to ``name``."""
    if effect_id == "synth/solid":
        return "search synth\nsolid(%s: %s).write(o0)\nrender(o0)\n" % (name, text)
    return (
        "search synth, filter\nnoise()\n  .colorReplace(%s: %s)\n  .write(o0)\nrender(o0)\n"
        % (name, text)
    )


class ColorVectorPrecisionTest(unittest.TestCase):
    def assert_preserved(self, actual, expected, case):
        self.assertEqual(len(actual), len(expected), "%s: width %r" % (case, actual))
        for got, want in zip(actual, expected):
            # Same float32 the renderer binds; an 8-bit store would miss by ~2e-3.
            self.assertEqual(
                np.float32(got),
                np.float32(want),
                "%s: %r != %r (8-bit hex would give %r)"
                % (case, got, want, np.float32(QUANTIZED_0_1)),
            )

    def test_vec3_accepted_verbatim_by_color_parameters(self):
        for effect_id, name in (
            ("synth/solid", "color"),
            ("filter/colorReplace", "targetColor"),
            ("filter/colorReplace", "replaceColor"),
        ):
            with self.subTest(effect=effect_id, param=name):
                plan, params = _params(_source(effect_id, name, _as_dsl(VEC3)), effect_id)
                self.assertEqual(plan.get("diagnostics"), [])
                self.assert_preserved(params[name], VEC3, "%s.%s" % (effect_id, name))

    def test_vec4_accepted_verbatim_including_alpha(self):
        for effect_id, name in (("synth/solid", "color"), ("filter/colorReplace", "replaceColor")):
            with self.subTest(effect=effect_id, param=name):
                plan, params = _params(_source(effect_id, name, _as_dsl(VEC4)), effect_id)
                self.assertEqual(plan.get("diagnostics"), [])
                self.assertEqual(len(params[name]), 4, "%r" % (params[name],))
                self.assert_preserved(params[name], VEC4, "%s.%s" % (effect_id, name))

    def test_hdr_components_above_one_are_not_clamped(self):
        plan, params = _params(_source("synth/solid", "color", _as_dsl(HDR)), "synth/solid")
        self.assertEqual(plan.get("diagnostics"), [])
        self.assert_preserved(params["color"], HDR, "hdr")
        self.assertTrue(all(v > 1.0 for v in params["color"][:2]), params["color"])

    def test_text_round_trip_keeps_float32_bits(self):
        for vector in (VEC3, VEC4, HDR):
            with self.subTest(vector=vector):
                _, first = _params(_source("synth/solid", "color", _as_dsl(vector)), "synth/solid")
                text = _as_dsl(first["color"])
                _, second = _params(_source("synth/solid", "color", text), "synth/solid")
                self.assertEqual(
                    [np.float32(v).tobytes() for v in first["color"]],
                    [np.float32(v).tobytes() for v in second["color"]],
                    "round trip changed bits: %r -> %r via %s"
                    % (first["color"], second["color"], text),
                )
                self.assert_preserved(second["color"], vector, "roundtrip %r" % (vector,))

    def test_rendered_surface_keeps_precision(self):
        # Every pass output is quantized to its declared attachment format, which
        # is rgba16f in the shipped 2.x bundle — half precision, never 8-bit.
        surface = render_dsl(
            _source("synth/solid", "color", _as_dsl(HDR)), width=2, height=2
        )
        self.assertEqual(surface.data.dtype, np.float32)
        pixel = [float(v) for v in surface.data[:3]]
        expected = [float(v) for v in _float16_truncate(np.asarray(HDR, dtype=np.float32))]
        self.assertEqual(pixel, expected, "rendered %r != rgba16f %r" % (pixel, expected))
        self.assertTrue(all(v > 1.0 for v in pixel[:2]), pixel)
        # An 8-bit intermediate would clamp 2.5/1.75 and rewrite 0.1 as 26/255.
        self.assertNotEqual(np.float32(pixel[2]), np.float32(QUANTIZED_0_1), pixel)

    def test_coerce_keeps_f32_not_8_bit(self):
        spec = EFFECTS["synth/solid"]["params"]["color"]
        bound = [float(v) for v in _coerce(spec, list(VEC3), "color")]
        self.assertEqual(bound, [float(np.float32(v)) for v in VEC3])
        self.assertEqual(math.isclose(bound[0], QUANTIZED_0_1, abs_tol=1e-6), False)

    def test_non_vacuity_quantization_would_be_visible(self):
        # 0.1 and its 8-bit value differ by more than the f32 rounding above,
        # so the assertions above cannot pass on a quantizing compiler.
        self.assertGreater(abs(QUANTIZED_0_1 - 0.1), 1e-3)
        self.assertNotEqual(np.float32(QUANTIZED_0_1), np.float32(0.1))
        plan = compile_dsl(
            _source("synth/solid", "color", _as_dsl([QUANTIZED_0_1, 0.25, 0.75])), EFFECTS
        )
        compiled = plan["chains"][0]["steps"][0]["params"]["color"]
        self.assertNotEqual(np.float32(compiled[0]), np.float32(0.1), compiled)
        self.assertEqual(np.float32(compiled[0]), np.float32(QUANTIZED_0_1), compiled)


if __name__ == "__main__":
    unittest.main()
