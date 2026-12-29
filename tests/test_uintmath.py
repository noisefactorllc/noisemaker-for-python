"""Golden-vector tests for `noisemaker_cpu.uintmath`.

Every expected literal below was captured by *executing* the real JS source
(`noisemaker-cpu/src/csl/glsl-runtime.js`, via `GlslCpuRuntime().stdlib` and
its named exports) with Node, not hand-derived — so a mismatch here means a
real fidelity bug, not a transcription error in the expected value. The
values from the task spec / `noisemaker-cpu/test/glsl-runtime.test.js` are
marked "(spec)"; the rest are additional coverage generated the same way.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.uintmath import (
    float_bits_to_uint,
    glsl_mod,
    hash_uint,
    hash_uint32,
    hash_uint_lcg,
    pack_half_2x16,
    pcg3d,
    u32,
    uadd,
    uand,
    uint_bits_to_float,
    umul,
    unpack_half_2x16,
    uor,
    ushl,
    ushr,
    usub,
    uxor,
)

# ---------------------------------------------------------------------------
# u32 (JS `value >>> 0`)
# ---------------------------------------------------------------------------


def test_u32_wraps_overflow_spec():
    assert u32(0xFFFFFFFF + 2) == 1  # (spec)


def test_u32_of_negative_one_is_max_uint32_spec():
    assert u32(-1) == 4294967295  # (spec)


def test_u32_zero():
    assert u32(0) == 0


def test_u32_wraps_exactly_two_pow_32_to_zero():
    assert u32(4294967296) == 0


def test_u32_truncates_floats_toward_zero():
    assert u32(3.9) == 3
    assert u32(-3.9) == 4294967293


def test_u32_nan_and_infinity_coerce_to_zero_like_js():
    # JS: `NaN >>> 0 === 0`, `Infinity >>> 0 === 0`, `-Infinity >>> 0 === 0`.
    assert u32(float("nan")) == 0
    assert u32(float("inf")) == 0
    assert u32(float("-inf")) == 0


# ---------------------------------------------------------------------------
# umul (JS `Math.imul(a, b) >>> 0`)
# ---------------------------------------------------------------------------


def test_umul_matches_math_imul_unsigned_spec():
    assert umul(0xFFFFFFFF, 374761393) == 3920205903  # (spec)


def test_umul_negative_operand_matches_unsigned_equivalent():
    # -1 and 0xffffffff are the same 32-bit bit pattern; Math.imul's ToInt32
    # coercion of the operand must not change the result.
    assert umul(-1, 374761393) == umul(0xFFFFFFFF, 374761393) == 3920205903


def test_umul_small_values_no_wraparound():
    assert umul(2, 3) == 6
    assert umul(-2, -3) == 6


def test_umul_both_max_uint32():
    assert umul(0xFFFFFFFF, 0xFFFFFFFF) == 1


def test_umul_power_of_two_overflow_wraps_to_zero():
    # 0x80000000 * 2 == 2**32, which wraps to 0 mod 2**32.
    assert umul(0x80000000, 2) == 0


# ---------------------------------------------------------------------------
# uadd / usub / ushl / ushr / uand / uor / uxor
# ---------------------------------------------------------------------------


def test_uadd_wraps():
    assert uadd(0xFFFFFFFF, 2) == 1


def test_usub_wraps_below_zero():
    assert usub(0, 1) == 4294967295


def test_ushl_basic_and_overflow_bit():
    assert ushl(1, 31) == 2147483648
    assert ushl(0xFF, 24) == 4278190080


def test_ushl_shift_count_masked_to_five_bits():
    # JS masks the shift count with `& 0x1F`, so a shift of 32 behaves as a
    # shift of 0 (NOT a shift of 32, which would zero everything out).
    assert ushl(1, 32) == 1


def test_ushr_is_logical_not_arithmetic():
    # A logical (unsigned) right shift of the top bit must fill with a
    # zero, not sign-extend — 0x80000000 >>> 16 == 0x8000, not something
    # with the high bits set.
    assert ushr(0x80000000, 16) == 32768


def test_ushr_of_all_ones_by_one():
    assert ushr(0xFFFFFFFF, 1) == 2147483647


def test_uand_uor_uxor_bit_patterns():
    assert uand(0xF0F0F0F0, 0x0F0F0F0F) == 0
    assert uor(0xF0F0F0F0, 0x0F0F0F0F) == 4294967295
    assert uxor(0xFFFFFFFF, 0xAAAAAAAA) == 1431655765


# ---------------------------------------------------------------------------
# pcg3d
# ---------------------------------------------------------------------------


def test_pcg3d_golden_vector_spec():
    assert pcg3d([1, 2, 3]) == [4204755366, 1223881804, 1500469937]  # (spec)


def test_pcg3d_zero_vector():
    assert pcg3d([0, 0, 0]) == [2611992518, 2833812075, 1058359340]


def test_pcg3d_arbitrary_vector():
    assert pcg3d([123456789, 987654321, 42]) == [33413632, 634159986, 380911738]


def test_pcg3d_max_uint32_vector():
    assert pcg3d([0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF]) == [2784268096, 2756918915, 1364953698]


def test_pcg3d_returns_a_plain_list_of_three():
    result = pcg3d([1, 2, 3])
    assert isinstance(result, list)
    assert len(result) == 3


# ---------------------------------------------------------------------------
# hash_uint32 / hash_uint
# ---------------------------------------------------------------------------


def test_hash_uint32_golden_vector_spec():
    assert hash_uint32(0x1234ABCD) == 737574769  # (spec)


def test_hash_uint32_zero_and_one():
    assert hash_uint32(0) == 0
    assert hash_uint32(1) == 1753845952


def test_hash_uint32_max_uint32_and_negative_one_agree():
    assert hash_uint32(0xFFFFFFFF) == 1734902346
    assert hash_uint32(-1) == 1734902346


def test_hash_uint_is_an_alias_for_hash_uint32():
    # `stdlib.hashUint` in glsl-runtime.js is literally `hashUint32` bound
    # under a second name (`hashUint: hashUint32`), not a distinct function.
    assert hash_uint is hash_uint32
    assert hash_uint(0x1234ABCD) == 737574769


# ---------------------------------------------------------------------------
# glsl_mod (floored modulo, NOT Python's `%`)
# ---------------------------------------------------------------------------


def test_glsl_mod_negative_dividend_spec():
    assert glsl_mod(-1, 3) == 2  # (spec)


def test_glsl_mod_negative_divisor_spec():
    assert glsl_mod(7, -3) == -2  # (spec)


def test_glsl_mod_matches_pythons_percent_for_these_signs():
    # Python's `%` already floors toward -infinity (same convention as GLSL
    # `mod`), so this is a belt-and-suspenders cross-check, not proof on its
    # own — the JS-derived vectors above are the ones that pin the contract.
    assert glsl_mod(-1, 3) == (-1 % 3)
    assert glsl_mod(7, -3) == (7 % -3)


# ---------------------------------------------------------------------------
# float_bits_to_uint / uint_bits_to_float
# ---------------------------------------------------------------------------


def test_float_bits_to_uint_of_one_spec():
    assert float_bits_to_uint(1.0) == 0x3F800000 == 1065353216  # (spec)


def test_float_bits_to_uint_zero_and_negative_one():
    assert float_bits_to_uint(0.0) == 0
    assert float_bits_to_uint(-1.0) == 3212836864


def test_float_bits_to_uint_pi_rounds_to_float32_first():
    # math.pi is a float64; float_bits_to_uint must round it to float32
    # (like JS's `Float32Array[0] = value`) before taking its bit pattern.
    assert float_bits_to_uint(math.pi) == 1078530011


def test_float_bits_to_uint_arbitrary_value():
    assert float_bits_to_uint(0.15625) == 1042284544


def test_uint_bits_to_float_is_the_exact_inverse():
    for value in (0.0, 1.0, -1.0, 0.15625, -2.5, 65504.0):
        bits = float_bits_to_uint(value)
        assert uint_bits_to_float(bits) == value


def test_uint_bits_to_float_of_known_bit_pattern():
    assert uint_bits_to_float(0x3F800000) == 1.0


# ---------------------------------------------------------------------------
# pack_half_2x16 / unpack_half_2x16
# ---------------------------------------------------------------------------


def test_pack_half_2x16_golden_bit_patterns():
    assert pack_half_2x16([0.0, 0.0]) == 0
    assert pack_half_2x16([1.0, 1.0]) == 1006648320
    assert pack_half_2x16([0.5, -2.0]) == 3221239808


def test_pack_unpack_half_2x16_round_trips_exact_values():
    for value in (0.0, 1.0, 0.5, -2.0):
        packed = pack_half_2x16([value, value])
        assert unpack_half_2x16(packed) == [value, value]


def test_unpack_half_2x16_of_pack_0_0():
    assert unpack_half_2x16(pack_half_2x16([0.0, 0.0])) == [0.0, 0.0]


def test_unpack_pack_half_2x16_approximates_irrational_inputs():
    # math.pi/math.e are not exactly representable in binary16, so the
    # round trip is lossy — but must match JS's *exact* lossy result, not
    # merely be "close".
    packed = pack_half_2x16([math.pi, math.e])
    assert packed == 1097876040
    a, b = unpack_half_2x16(packed)
    assert (a, b) == (3.140625, 2.71875)


def test_unpack_pack_half_2x16_subnormal_values():
    packed = pack_half_2x16([1e-7, -1e-7])
    assert packed == 2147614722
    a, b = unpack_half_2x16(packed)
    assert (a, b) == (1.1920928955078125e-07, -1.1920928955078125e-07)


def test_pack_half_2x16_infinities():
    packed = pack_half_2x16([math.inf, -math.inf])
    assert packed == 4227890176
    a, b = unpack_half_2x16(packed)
    assert a == math.inf
    assert b == -math.inf


def test_pack_half_2x16_overflow_saturates_to_infinity():
    # 1e9 is far beyond binary16 range (max ~65504) -> saturates to
    # +/-Infinity, same bit pattern as packing Infinity directly.
    packed = pack_half_2x16([1e9, -1e9])
    assert packed == 4227890176
    a, b = unpack_half_2x16(packed)
    assert a == math.inf
    assert b == -math.inf


def test_pack_half_2x16_nan():
    packed = pack_half_2x16([math.nan, 0.0])
    assert packed == 32256
    a, b = unpack_half_2x16(packed)
    assert math.isnan(a)
    assert b == 0.0


# ---------------------------------------------------------------------------
# hash_uint_lcg (glsl-runtime.js `hashUintLcg`)
# ---------------------------------------------------------------------------


def test_hash_uint_lcg_matches_the_oracle_values():
    # Values from noisemaker-for-cpu 5b686a4's hashUintLcg (and hashUint32 for
    # contrast): the two pinned `hash_uint` bodies disagree on every input.
    cases = {
        0: (129708002, 0),
        1: (2831084092, 1753845952),
        7: (2120684060, 2492178918),
        123456789: (4272394698, 2834422664),
        4294967295: (3861530882, 1734902346),
    }
    for value, (lcg, murmur) in cases.items():
        assert hash_uint_lcg(value) == lcg
        assert hash_uint32(value) == murmur


# ---------------------------------------------------------------------------
# Edge cases: the uint32 conversion happens AFTER the double arithmetic, so an
# inexact double sum/difference must not be pre-reduced lane by lane (JS
# `(a + b) >>> 0` / `(a - b) >>> 0`), and non-finite results convert to 0.
# ---------------------------------------------------------------------------


def test_uadd_forms_the_double_sum_before_converting():
    # 4294967296 + -3.9 == 4294967292.1, truncated to ...92. Reducing each
    # operand to uint32 first would give (0 + 4294967293) -> ...93.
    assert uadd(4294967296, -3.9) == 4294967292


def test_uadd_double_sum_swallows_the_small_operand():
    # -1e20 + 33 rounds to -1e20 in float64 (33 vanishes), so this equals
    # uadd(-1e20, 0); exact integer arithmetic would keep the +33 in the low
    # bits instead.
    assert uadd(-1e20, 33) == 2632974336
    assert uadd(-1e20, 33) == uadd(-1e20, 0)


def test_uadd_non_finite_sum_converts_to_zero_like_js():
    # JS: (NaN + 1) >>> 0 === 0 and (Infinity + 1) >>> 0 === 0.
    assert uadd(float("nan"), 1) == 0
    assert uadd(float("inf"), 1) == 0
    assert uadd(float("-inf"), 0xFFFFFFFF) == 0
    assert uadd(1e308, 1e308) == 0  # double overflow to +Infinity


def test_uadd_zero_and_max_are_identity_and_wrap():
    assert uadd(0, 0) == 0
    assert uadd(0, 0xFFFFFFFF) == 0xFFFFFFFF
    assert uadd(0xFFFFFFFF, 0xFFFFFFFF) == 0xFFFFFFFE


def test_usub_self_zero_and_negative_result_wraps():
    assert usub(0xFFFFFFFF, 0xFFFFFFFF) == 0
    assert usub(1, 2) == 4294967295
    assert usub(0, 0xFFFFFFFF) == 1


def test_usub_forms_the_double_difference_before_converting():
    # 4294967296 - -3.9 == 4294967299.9 -> 4294967299, i.e. 3 mod 2**32.
    assert usub(4294967296, -3.9) == 3
    assert usub(-1e20, 33) == 2632974336
    assert usub(-1e20, 33) == usub(-1e20, 0)


def test_usub_non_finite_difference_converts_to_zero_like_js():
    assert usub(float("nan"), 1) == 0
    assert usub(float("inf"), float("inf")) == 0
    assert usub(float("inf"), 1) == 0


def test_ushl_negative_count_masks_to_31_like_js():
    # JS: (1 << -1) >>> 0 === 2147483648, because -1 & 0x1F == 31.
    assert ushl(1, -1) == 2147483648
    assert ushl(1, -2) == 1073741824


def test_ushl_truncates_a_float_count_before_masking():
    # JS: (1 << 2.9) >>> 0 === 4 and (1 << -2.9) >>> 0 === 1073741824.
    assert ushl(1, 2.9) == 4
    assert ushl(1, -2.9) == 1073741824


def test_ushl_uses_the_operand_bit_pattern():
    assert ushl(-1, 1) == 4294967294
    assert ushl(0xFFFFFFFF, 31) == 2147483648
    assert ushl(0, 17) == 0


def test_ushr_count_masked_to_five_bits():
    assert ushr(0xFFFFFFFF, 32) == 0xFFFFFFFF
    assert ushr(0xFFFFFFFF, 33) == 0x7FFFFFFF
    assert ushr(0xFFFFFFFF, -1) == 1
    assert ushr(0, 31) == 0


def test_uadd_and_usub_of_a_large_exact_int_match_u32():
    # A Python int above 2**53 has no double representation. `u32`, `umul`, and
    # the bitwise helpers reduce the exact integer; `uadd`/`usub` must agree
    # rather than routing the operand through a lossy float64 first, or
    # `uadd(a, 0) == u32(a)` would break (2**53 rounds to 0 mod 2**32).
    for value in (2**53 + 1, 2**64 + 7, 10**30, -(2**53 + 1), 0xFFFFFFFF):
        assert uadd(value, 0) == u32(value)
        assert usub(value, 0) == u32(value)
    assert uadd(2**53 + 1, 0) == 1
    assert uadd(2**64 + 7, 0) == 7


def test_uadd_and_usub_keep_the_double_path_when_a_float_is_involved():
    # JS operands are doubles, so one float operand must still win: the exact
    # int 2**53+1 is rounded to 2**53 by float64 before the sum.
    assert uadd(2**53 + 1, 0.0) == 0
    assert uadd(1, 1.5) == 2
    assert usub(1.5, 1) == 0


def test_uadd_and_usub_keep_the_js_double_sum_at_the_2_pow_53_boundary():
    # 2**53 is exactly representable, so it is a value JS can write; the sum
    # must stay the inexact double sum (`1 + 2**53` rounds to `2**53`, so the
    # low bit is lost) rather than switching to exact integer arithmetic.
    assert uadd(1, 2**53) == 0
    assert uadd(7, 2**53) == 8
    # 2**53 - 1 is exact in a double, so JS really returns 4294967295.
    assert usub(2**53, 1) == 0xFFFFFFFF
    assert uadd(2**53, 0) == u32(2**53) == 0


def test_uadd_and_usub_use_the_double_path_for_exact_wide_integers():
    # Exact float64 representability is NOT the same as |x| <= 2**53: 2**54,
    # 2**53+2 and 2**53+4 all land on a double exactly, so JS can write them
    # and sums them as doubles. Every literal below is the Node result of
    # `(a + b) >>> 0` / `(a - b) >>> 0`, e.g. float64(2**53+2) + 1 rounds up
    # to 2**53+4 (value 4 mod 2**32), while 2**53+3 would have no double.
    assert uadd(2**54, 1) == 0  # 2**54 + 1 rounds back down to 2**54 -> 0
    assert uadd(2**53 + 2, 1) == 4
    assert usub(2**53 + 2, 1) == 0
    assert uadd(2**53 + 2, 2**53 + 2) == 4
    assert uadd(2**53 + 4, 2**53 + 4) == 8
    assert uadd(2**60, 3) == 0
    assert uadd(2**54, -1) == 0
    assert usub(2**54, 1) == 0
    assert uadd(2**54, 1.5) == 0
    assert usub(2**54, 1.5) == 4294967294
    # 10**20 is the least decimal wide integer that is an exact double; the
    # sum and the bare `u32` of it must agree.
    assert uadd(10**20, 0) == u32(10**20) == 1661992960
    assert uadd(2**64, 0) == u32(2**64) == 0


def test_uadd_and_usub_of_huge_exact_ints_agree_with_the_double_bitwise_path():
    # An exact-wide int and its own `u32` bit pattern are the same operand to
    # JS; the double path and `u32` must therefore never disagree.
    for value in (2**54, 2**53 + 2, 2**53 + 4, 2**60, 2**64, 10**20):
        assert uadd(value, 0) == u32(value), value
        assert usub(value, 0) == u32(value), value


def test_uadd_and_usub_accept_numpy_integer_scalars():
    # Runtime kernels pass numpy ints; those must take the exact path too.
    # Reuse the numpy `uintmath` already imported so this file stays stdlib-only.
    np = sys.modules.get("numpy")
    if np is None:
        return
    assert uadd(np.int64(2**53 + 1), 0) == 1
    assert usub(np.uint64(2**32 + 5), 0) == 5
    assert uadd(np.uint64(2**32 + 5), 1) == 6


def test_u32_of_an_int_beyond_double_precision_stays_exact():
    # 2**53 + 1 has no double representation, so JS cannot express this
    # operand; the port reduces the exact Python int instead of rounding it
    # through a double first (which would give 0 here).
    assert u32(2**53 + 1) == 1


def test_umul_zero_operand_and_max_power_of_two():
    assert umul(0, 0xFFFFFFFF) == 0
    assert umul(0x80000000, 2) == 0


def test_uint_bits_to_float_inverts_the_known_pattern():
    assert uint_bits_to_float(0x3F800000) == 1.0
    assert uint_bits_to_float(2**32 + 0x3F800000) == 1.0


def test_pcg3d_does_not_mutate_its_input():
    vector = [1, 2, 3]
    pcg3d(vector)
    assert vector == [1, 2, 3]


# ---------------------------------------------------------------------------
# Runner shim: the checks above are plain functions, which `unittest` does not
# collect on its own, so `python3 -m unittest tests/test_uintmath.py` would
# report "0 tests" and pass vacuously. Wrap each module-level `test_*`
# function in a TestCase so the documented command really executes them.
# ---------------------------------------------------------------------------


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    case = type("UintmathFunctions", (unittest.TestCase,), {})
    for name in sorted(n for n in globals() if n.startswith("test_")):
        setattr(case, name, (lambda fn: lambda self: fn())(globals()[name]))
    suite.addTest(loader.loadTestsFromTestCase(case))
    return suite
