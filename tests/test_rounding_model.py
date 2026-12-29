"""The current CPU oracle's float32 rounding model.

The fixture (tests/data/rounding-model.json) holds 59 probe shaders with the
float32 bit patterns the oracle — glsl-transpiler 3.0.3's output run on the
GlslCpuRuntime stdlib — produces for three uniform inputs each. Each case is
compiled through this port's full pipeline (normalize -> parse -> emit_python)
and must reproduce the oracle's bits exactly: the codegen has to round every
operation to float32 at the same points the oracle's compiled JS does
(Float32Array#map, vecN.op, pooled vector declarations, swizzle/spread
typing, indexed stores, and function argument/return boundaries).

Stdlib unittest only; no pytest.
"""

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import numpy as np

from noisemaker_cpu.automation import _js_round
from noisemaker_cpu.kernel_loader import load_kernel
from noisemaker_cpu.pass_runner import Ctx
from noisemaker_cpu.renderer import DISCRETE_INT_LIMIT, ParameterRangeError, coerce_discrete_int
from noisemaker_cpu.runtime import Runtime
from transpiler.codegen import emit_python
from transpiler.parser import parse
from transpiler.preprocess import normalize

_FIXTURE = Path(__file__).parent / "data" / "rounding-model.json"
_MODEL = json.loads(_FIXTURE.read_text())


def _bits(x) -> int:
    """The uint32 bit pattern of a float32 value."""
    return int(np.frombuffer(np.float32(x).tobytes(), dtype=np.uint32)[0])


def _run_case(case):
    norm = normalize(case["shader"], {})
    kernel = load_kernel(emit_python(parse(norm["source"]), norm["outputs"], norm["varyings"]))
    rt = Runtime()
    got = []
    for values in _MODEL["inputs"]:
        uniforms = {
            name: (np.array(value, dtype=np.float32) if isinstance(value, list) else value)
            for name, value in values.items()
        }
        ctx = Ctx(rt, uniforms=uniforms, resolution=np.array([1.0, 1.0], dtype=np.float32))
        out = [0.0, 0.0, 0.0, 0.0]
        kernel(ctx, out)
        got.append([_bits(v) for v in out[:3]])
    return got


class RoundingModelCaseTest(unittest.TestCase):
    """One test method per fixture probe, so a regression names its shader."""

    def test_fixture_has_the_expected_number_of_cases(self):
        self.assertEqual(len(_MODEL["cases"]), 59)

    def test_every_fixture_case_reproduces_the_oracle_bits(self):
        for index, case in enumerate(_MODEL["cases"]):
            with self.subTest(index=index, label=case["label"]):
                self.assertEqual(_run_case(case), case["expected"], case["label"])


def _make_case_test(index):
    def test(self):
        case = _MODEL["cases"][index]
        self.assertEqual(_run_case(case), case["expected"], case["label"])

    test.__doc__ = f"rounding model case {index}: {_MODEL['cases'][index]['label']}"
    return test


for _index in range(len(_MODEL["cases"])):
    setattr(RoundingModelCaseTest, f"test_case_{_index:02d}", _make_case_test(_index))


class RoundingEdgeCaseTest(unittest.TestCase):
    """Ties and the float32/float64 seam that the fixture pins indirectly."""

    def test_math_round_ties_go_toward_positive_infinity(self):
        # JS Math.round: .5 ties round toward +infinity, so -0.5 -> 0 (not -1).
        self.assertEqual([_js_round(x) for x in (0.5, 1.5, 2.5, -0.5, -1.5)], [1, 2, 3, 0, -1])

    def test_math_round_is_not_floor_of_plus_half(self):
        # 0.49999999999999994 + 0.5 rounds up to 1.0 in float64, but Math.round
        # returns 0; floor(x + 0.5) would be wrong here.
        x = 0.49999999999999994
        self.assertEqual(x + 0.5, 1.0)
        self.assertEqual(_js_round(x), 0)

    def test_discrete_int_coercion_uses_math_round_semantics(self):
        self.assertEqual([coerce_discrete_int(v) for v in (2.5, 3.5, -2.5, 0.49999999999999994)], [3, 4, -2, 0])

    def test_float32_ties_round_to_even_mantissa(self):
        # The float32 boundary is round-half-to-even on the 24-bit mantissa:
        # 1 + 2^-24 lands on 1.0, 1 + 3*2^-24 lands on 1 + 2^-22 (the next
        # representable step up), i.e. the tie does not always round away.
        self.assertEqual(_bits(1 + 2**-24), _bits(1.0))
        self.assertEqual(_bits(1 + 3 * 2**-24), _bits(1 + 2**-22))
        self.assertNotEqual(_bits(1 + 2**-24), _bits(1 + 2**-23))

    def test_zero_is_canonical_positive_zero(self):
        # `coerce_discrete_int` normalizes -0.4 (which rounds to -0) to 0 so a
        # seed never carries a negative-zero sign bit.
        self.assertEqual(coerce_discrete_int(-0.4), 0)

    def test_float32_input_reaches_the_raw_gate_already_rounded(self):
        # A float32 16777215.5 is stored as exactly 2^24, so it trips the raw
        # magnitude gate (the post-round gate only matters for a float64 input
        # that is still below 2^24 before rounding).
        for value in (np.float32(16777215.5), np.float32(-16777215.5)):
            with self.subTest(value=float(value)):
                self.assertEqual(abs(float(value)), float(DISCRETE_INT_LIMIT))
                with self.assertRaisesRegex(ParameterRangeError, "magnitude below 2\\^24"):
                    coerce_discrete_int(value)

    def test_string_and_integer_inputs_coerce_like_the_number_path(self):
        # The CLI hands int params over as strings; they go through the same
        # round-then-check order, and non-numeric or non-finite forms are a
        # type error rather than a silent 0.
        self.assertEqual([coerce_discrete_int(v) for v in ("999.5", "-3.5", " 1000 ")], [1000, -3, 1000])
        self.assertEqual(coerce_discrete_int(np.int64(-3)), -3)
        for value in ("1e400", "inf", "nan", None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(TypeError, "must be an integer"):
                    coerce_discrete_int(value)

    def test_rounding_precedes_the_post_round_magnitude_check(self):
        # The 2^24 gate runs twice: on the raw value and again on the rounded
        # one. 16777215.5 is under the limit before rounding but rounds up
        # (ties toward +infinity) to exactly 2^24 and is rejected; ...4 stays.
        # The negative twin proves the tie direction: -16777215.5 rounds to
        # -16777215, which is still inside the bound.
        with self.assertRaisesRegex(ParameterRangeError, "magnitude below 2\\^24"):
            coerce_discrete_int(16777215.5)
        self.assertEqual(coerce_discrete_int(16777215.4), 16777215)
        self.assertEqual(coerce_discrete_int(-16777215.5), -16777215)


if __name__ == "__main__":
    unittest.main()
