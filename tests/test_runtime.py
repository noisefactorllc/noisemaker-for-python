import math
import struct

import numpy as np
import pytest

from noisemaker_cpu.runtime import Runtime


def test_to_int_and_to_uint_coerce_non_finite_floats_like_javascript():
    # The oracle lowers int casts as `(value ?? 0) | 0` per component
    # (src/csl/glsl-runtime.js #integerVector): truncate toward zero, wrap to
    # 32 bits, and coerce NaN/Infinity to 0. Python's int() raises on both.
    runtime = Runtime()

    assert runtime.to_int(float("inf")) == 0
    assert runtime.to_int(float("-inf")) == 0
    assert runtime.to_int(float("nan")) == 0
    assert runtime.to_int(2.7) == 2
    assert runtime.to_int(-2.7) == -2
    assert runtime.to_uint(float("inf")) == 0
    assert runtime.to_uint(float("nan")) == 0
    assert runtime.to_uint(-1.0) == 0xFFFFFFFF
    np.testing.assert_array_equal(
        runtime.to_int(np.array([float("inf"), float("nan"), 2.7, -2.7], dtype=np.float32)),
        np.array([0, 0, 2, -2], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.to_uint(np.array([float("inf"), float("nan"), -1.0], dtype=np.float32)),
        np.array([0, 0, 0xFFFFFFFF], dtype=np.int64),
    )


def test_construct_integer_vectors_coerce_non_finite_components_to_zero():
    # synth3d/noise3d at scale=0 feeds Infinity through an ivec4/uvec4 chain
    # (hash4); the oracle's typed-array assignment turns it into 0.
    runtime = Runtime()
    np.testing.assert_array_equal(
        runtime.construct(4, [float("inf"), float("nan"), 1.9, -3.2], base="int"),
        np.array([0, 0, 1, -3], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(4, [float("inf"), float("nan"), 1.9, -3.2], base="uint"),
        np.array([0, 0, 1, 0xFFFFFFFD], dtype=np.int64),
    )


def test_construct_integer_vectors_broadcast_one_scalar_and_fill_left_to_right():
    # Mirrors the oracle's constructor pin (test/glsl-runtime.test.js,
    # bee1eb7): one scalar broadcasts; otherwise components fill left to
    # right and a short argument list zero-fills to the declared width.
    runtime = Runtime()
    floats = np.array([1.5, -2.25, 3000, 65536.7], dtype=np.float32)
    np.testing.assert_array_equal(
        runtime.construct(4, floats, base="int"),
        np.array([1, -2, 3000, 65536], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(4, floats, base="uint"),
        np.array([1, 0xFFFFFFFE, 3000, 65536], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(3, runtime.construct(2, 7, 9, base="uint"), 5, base="uint"),
        np.array([7, 9, 5], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(4, np.array([1, 2]), np.array([3, 4]), base="uint"),
        np.array([1, 2, 3, 4], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(3, np.array([-4, 5]), base="int"),
        np.array([-4, 5, 0], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(2, np.array([6, 7, 8, 9]), base="int"),
        np.array([6, 7], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(2, 3.9, base="int"), np.array([3, 3], dtype=np.int64)
    )
    np.testing.assert_array_equal(
        runtime.construct(3, -1, base="uint"),
        np.array([0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF], dtype=np.int64),
    )
    np.testing.assert_array_equal(
        runtime.construct(3, base="uint"), np.zeros(3, dtype=np.int64)
    )


def test_isnan_returns_glsl_boolean_scalar_and_vector_results():
    runtime = Runtime()

    assert runtime.component_wise("isnan", np.float32("nan")) is True
    assert runtime.component_wise("isnan", np.float32(1.0)) is False
    assert np.array_equal(
        runtime.component_wise("isnan", np.array([0.0, np.nan, np.inf], dtype=np.float32)),
        np.array([False, True, False]),
    )


def test_integer_division_matches_javascript_cpu_kernel_semantics():
    runtime = Runtime()

    assert runtime.binary("/", 15, 4, width=1, base="int") == 3.75
    assert np.array_equal(
        runtime.binary(
            "/",
            np.array([15, 9], dtype=np.int64),
            np.array([4, 2], dtype=np.int64),
            width=2,
            base="int",
        ),
        np.array([3.75, 4.5]),
    )


def test_unsigned_vector_arithmetic_preserves_javascript_number_assignments():
    runtime = Runtime(js_uvec_numbers=True)
    q = runtime.construct(4, [62536, 63536, 64536, 65536], base="uint")

    q[:] = runtime.binary(
        "+",
        runtime.binary("*", q, runtime.i(1664525), width=4, base="uint"),
        runtime.i(1013904223),
        width=4,
        base="uint",
    )
    q[0] += q[1] * q[2]
    q[1] += q[2] * q[3]
    q[2] += q[3] * q[0]
    q[3] += q[0] * q[1]
    q[:] = runtime.binary("^", q, runtime.binary(">>", q, 16, width=4, base="uint"), width=4, base="uint")

    assert list(q) == [1516217760, 1757440192, 0, 0]


def test_unsigned_vector_arithmetic_defaults_to_wrapped_glsl_semantics():
    runtime = Runtime()

    result = runtime.binary(
        "*",
        runtime.construct(2, [0xFFFFFFFF, 2], base="uint"),
        2,
        width=2,
        base="uint",
    )

    assert np.array_equal(result, np.array([0xFFFFFFFE, 4], dtype=np.int64))


def test_trunc_scalar_div_follows_the_oracle_probe(monkeypatch):
    """The scalar/scalar int-division truncation (ddf8b19-era lowering, see
    runtime) truncates by default — standalone/deployed renders with no
    mounted oracle — and passes the raw division through when the mounted
    oracle predates the rewrite."""
    from noisemaker_cpu import runtime

    monkeypatch.setattr(runtime, "_ORACLE_SCALAR_INT_DIVISION", True)
    assert runtime.trunc_scalar_div(-7.5) == -7.0
    monkeypatch.setattr(runtime, "_ORACLE_SCALAR_INT_DIVISION", False)
    assert runtime.trunc_scalar_div(-7.5) == -7.5


def test_trunc_param_div_follows_the_oracle_probe(monkeypatch):
    """The b68fdb8d1013 intNames parameter rule (see runtime) truncates by
    default — standalone/deployed renders with no mounted oracle — and passes
    the raw division through when the mounted oracle predates the rule."""
    from noisemaker_cpu import runtime

    monkeypatch.setattr(runtime, "_ORACLE_INT_PARAM_DIVISION", True)
    assert runtime.trunc_param_div(-7.5) == -7.0
    assert runtime.trunc_param64(np.array([-7.5, 7.5])).tolist() == [-7.0, 7.0]
    monkeypatch.setattr(runtime, "_ORACLE_INT_PARAM_DIVISION", False)
    assert runtime.trunc_param_div(-7.5) == -7.5
    assert runtime.trunc_param64(np.array([-7.5, 7.5])).tolist() == [-7.5, 7.5]


def test_normalize_divides_by_the_f32_length():
    # glsl-runtime normalize divides by length(), F32(sqrt(dot)), and dot is
    # F32(sum): the squared magnitude rounds to f32 before the sqrt. Expected
    # values are noisemaker-for-cpu's (a shapes3d getNormal vector); dividing
    # by the unrounded magnitude is one ulp off in every component.
    runtime = Runtime()
    v = runtime.construct(3, -0.0015451312065124512, -0.0015643835067749023, -0.0097536444664001465)

    assert [float(c) for c in runtime.normalize(v)] == [-0.1545376181602478, -0.156463161110878, -0.9755191206932068]


def test_distance_rounds_the_difference_and_the_dot_like_the_oracle():
    # glsl-runtime distance is length(subtract(a, b)): the difference is stored
    # f32 per component and the dot rounds to f32 before the sqrt. Expected
    # value is noisemaker-for-cpu's; the float64 path gives 1.523514747619629.
    runtime = Runtime()
    a = np.array([1.3458458185195923, -0.09458716213703156], dtype=np.float32)
    b = np.array([0.556272566318512, -1.3975342512130737], dtype=np.float32)

    assert float(runtime.distance(a, b)) == 1.5235146284103394


def test_dot_folds_each_accumulated_term_like_the_oracle(monkeypatch):
    """glsl-runtime's dot folds into a fused-multiply-add chain (2df5168abbe1:
    GPU backends round once per accumulated term, `sum = F32(left[i] *
    right[i] + sum)`; pre-fix oracles accumulate in float64 and round once).
    Expected values are noisemaker-for-cpu's at the folded tip; the
    single-rounding path diverges on every example."""
    from noisemaker_cpu import runtime

    rt = Runtime()
    a4 = np.array([0.7645993232727051, 2.686253547668457, 0.4626176953315735, -0.6199171543121338], dtype=np.float32)
    b4 = np.array([2.8575305938720703, -2.720503807067871, 2.150810718536377, -1.262344241142273], dtype=np.float32)
    a3 = np.array([-0.20638880133628845, 2.5406482219696045, -0.8305058479309082], dtype=np.float32)
    b3 = np.array([-1.509440541267395, -1.921399474143982, 1.6789777278900146], dtype=np.float32)
    a2 = np.array([-0.8672153353691101, 0.665517270565033, -0.0378420315682888], dtype=np.float32)
    b2 = np.array([-1.6907533407211304, -1.275408387184143, 1.430180311203003], dtype=np.float32)

    monkeypatch.setattr(runtime, "_ORACLE_DOT_FMA", True)
    assert rt.dot(a4, b4) == -3.3455448150634766
    assert rt.dot(a3, b3) == -5.964468955993652
    assert rt.dot(a2, b2) == 0.5633199214935303

    monkeypatch.setattr(runtime, "_ORACLE_DOT_FMA", False)
    assert rt.dot(a4, b4) == -3.3455450534820557
    assert rt.dot(a3, b3) == -5.9644694328308105
    assert rt.dot(a2, b2) == 0.563319981098175


def test_hot_path_snap_swizzle_and_construct_match_the_generic_rounding():
    """The f32 fast paths (stored-f32 swizzle reads, identity _snap32, single-
    vector construct) must produce exactly the values the generic paths round:
    deferred float64 arithmetic rounds at the same boundaries, only the redundant
    copies go away. Every input dtype the runtime sees is pinned here."""
    from noisemaker_cpu.runtime import _SWIZZLE, _SWIZZLE_INDEX, _snap32

    runtime = Runtime()
    f32v = np.array([0.7645993232727051, -2.686253547668457, 0.4626176953315735], dtype=np.float32)
    f64v = np.array([0.7645993232727051, -2.686253547668457, 0.4626176953315735], dtype=np.float64)
    ints = np.array([7, -3, 9], dtype=np.int64)
    uints = np.array([7, 0xFFFFFFFF, 9], dtype=np.int64)
    bools = np.array([True, False, True])
    plain_list = [0.5, -1.25, 3.0]

    # The shared index memo resolves every legal swizzle name the same way the
    # per-call build did: component order mapped through _SWIZZLE.
    for sw, idx in _SWIZZLE_INDEX.items():
        assert idx == [_SWIZZLE[c] for c in sw]
    f32v4 = np.array([0.7645993232727051, -2.686253547668457, 0.4626176953315735, 1.5], dtype=np.float32)
    for sw in ("x", "xy", "yx", "zzy", "wxyz"):
        vec = f32v4 if len(sw) == 4 else f32v
        fast = runtime.swizzle(vec, sw)
        slow = runtime.swizzle(vec.astype(np.float64), sw)
        if isinstance(fast, float):
            assert fast == float(slow)
        else:
            assert np.array_equal(fast.astype(np.float32), np.asarray(slow, dtype=np.float32))

    # _snap32: f32 input passes through value-identically; float64 rounds to
    # f32; int vectors pass through unchanged (full precision kept); bools
    # widen to f32 like the generic path.
    assert _snap32(f32v) is f32v
    snapped = _snap32(f64v)
    assert snapped.dtype == np.float32 and np.array_equal(snapped, f32v)
    assert _snap32(ints) is ints
    assert _snap32(uints) is uints
    widened = _snap32(bools)
    assert widened.dtype == np.float32 and np.array_equal(widened, np.array([1.0, 0.0, 1.0], dtype=np.float32))
    assert np.array_equal(_snap32(plain_list), np.array(plain_list, dtype=np.float32))

    # construct with one vector argument of the declared width equals the
    # flatten-and-round generic path (exact-width fast path, list fallback).
    assert np.array_equal(runtime.construct(3, f64v), f32v)
    assert np.array_equal(runtime.construct(3, f32v), f32v)
    assert np.array_equal(runtime.construct(3, plain_list), np.array(plain_list, dtype=np.float32))
    truncated = runtime.construct(2, f64v)
    assert np.array_equal(truncated, f32v[:2])
    padded = runtime.construct(4, [1.0, 2.0])
    assert np.array_equal(padded, np.array([1.0, 2.0, 2.0, 2.0], dtype=np.float32))
    # A matrix-style 2-D input flattens row-major exactly as the generic path.
    mat = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float64)
    assert np.array_equal(runtime.construct(4, mat), np.array([1.0, 2.0, 3.0, 4.0], dtype=np.float32))

    # assign_swizzle keeps integer dtypes integer and rounds float writes to
    # the stored f32 vector, with value semantics (the source is untouched).
    ints2 = np.array([7, -3, 9], dtype=np.int64)
    out = runtime.assign_swizzle(ints2, "xy", np.array([1, 2], dtype=np.int64))
    assert out.dtype == np.int64 and np.array_equal(out, np.array([1, 2, 9], dtype=np.int64))
    assert np.array_equal(ints2, np.array([7, -3, 9], dtype=np.int64))
    base = np.array([0.5, 0.25, 0.125], dtype=np.float32)
    out = runtime.assign_swizzle(base, "yz", 0.1)
    assert out.dtype == np.float32
    assert float(out[1]) == float(out[2]) == float(np.float32(0.1))
    assert float(out[0]) == 0.5


def test_dot_probe_defaults_to_the_folded_tip(monkeypatch):
    """The published runtime folds by default (standalone/deployed renders with
    no mounted oracle); a mounted pre-fix oracle keeps its published
    single-rounding dot."""
    from noisemaker_cpu import runtime

    monkeypatch.setattr(runtime, "_ORACLE_DOT_FMA", None)
    pre_fix_dot = (
        "let sum = 0\n      for (let index = 0; index < left.length; index += 1) sum += left[index] * right[index]"
    )
    monkeypatch.setattr(runtime, "_mounted_oracle_text", lambda path: pre_fix_dot)
    assert runtime._oracle_dot_fma() is False

    monkeypatch.setattr(runtime, "_ORACLE_DOT_FMA", None)
    monkeypatch.setattr(runtime, "_mounted_oracle_text", lambda path: "sum = F32(left[index] * right[index] + sum)")
    assert runtime._oracle_dot_fma() is True

    monkeypatch.setattr(runtime, "_ORACLE_DOT_FMA", None)
    monkeypatch.setattr(runtime, "_mounted_oracle_text", lambda path: None)
    assert runtime._oracle_dot_fma() is True



def test_an_unbound_sampler_reads_transparent_black():
    # Mirrors upstream be8ed4cd: a declared sampler that the pass lists no input
    # for reads transparent black (the backends bind their default texture).
    runtime = Runtime()

    assert list(runtime.texture(None, [0.25, 0.75])) == [0.0, 0.0, 0.0, 0.0]
    assert list(runtime.texel_fetch(None, [0, 0])) == [0.0, 0.0, 0.0, 0.0]


def test_a_non_surface_sampler_binding_still_fails():
    # A binding that exists but is not a Surface stays an error.
    runtime = Runtime()

    with pytest.raises(TypeError, match="GLSL texture sampler must be a Surface"):
        runtime.texture({"width": 2}, [0.25, 0.75])
    with pytest.raises(TypeError, match="GLSL texelFetch sampler must be a Surface"):
        runtime.texel_fetch({"width": 2}, [0, 0])


def _f32_bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", np.float32(value)))[0]


def _from_f32_bits(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def test_metal_trig_and_rotate_mat2_vec2_match_pinned_cpu_runtime():
    runtime = Runtime()

    trig_vectors = [
        (0x00000000, 0x3F800000, 0x00000000),  # +0.0
        (0x80000000, 0x3F800000, 0x80000000),  # -0.0
        (0x2EDBE6FF, 0x3F800000, 0x2EDBE6FF),  # 1e-10
        (0xAEDBE6FF, 0x3F800000, 0xAEDBE6FF),  # -1e-10
        (0xBF490FDC, 0x3F3504F3, 0xBF3504F4),  # -45 deg folded factor
        (0x3F490FDC, 0x3F3504F3, 0x3F3504F4),  # +45 deg folded factor
        (0xC016CBE5, 0xBF3504F5, 0xBF3504F0),  # -135 deg folded factor
        (0x3FC90FDB, 0xB33BBD2E, 0x3F800000),  # pi/2
        (0x40490FDB, 0xBF800000, 0xB3BBBD2E),  # pi
        (0x4096CBE4, 0x324CDE2F, 0xBF800000),  # 3*pi/2
        (0x447A0800, 0x3EE8E8AE, 0x3F63FA97),  # 1000.125
        (0xC47A0800, 0x3EE8E8AE, 0xBF63FA97),  # -1000.125
        (0x4B989680, 0x3F25728D, 0xBF435A99),  # 2e7 (|q| > 2^23 branch)
        (0xCB989680, 0x3F25728D, 0x3F435A99),  # -2e7 (|q| > 2^23 branch)
    ]
    for a_bits, expected_cos_bits, expected_sin_bits in trig_vectors:
        angle = _from_f32_bits(a_bits)
        assert _f32_bits(runtime.metal_cos(angle)) == expected_cos_bits, hex(a_bits)
        assert _f32_bits(runtime.metal_sin(angle)) == expected_sin_bits, hex(a_bits)

    for non_finite in (float("inf"), float("-inf"), float("nan")):
        assert math.isnan(runtime.metal_cos(non_finite))
        assert math.isnan(runtime.metal_sin(non_finite))

    rot_vectors = [
        (
            (0x3F3504F3, 0x3F3504F4, 0xBF3504F4, 0x3F3504F3),
            (0xBE900000, 0x3E900000),
            (0xBECBA592, 0xB2200000),
        ),
        (
            (0x3F3504F3, 0xBF3504F3, 0x3F3504F3, 0x3F3504F3),
            (0x41380000, 0x41380000),
            (0x41821B8F, 0xB4B00000),
        ),
        (
            (0xBE9E377B, 0xBF737871, 0x3F737871, 0xBE9E377B),
            (0x41BC0000, 0x40F00000),
            (0xBE041255, 0xC1C556F3),
        ),
    ]
    for mat_bits, in_bits, out_bits in rot_vectors:
        mat = [_from_f32_bits(b) for b in mat_bits]
        uv = np.array([_from_f32_bits(in_bits[0]), _from_f32_bits(in_bits[1])], dtype=np.float32)
        returned = runtime.metal_rotate_mat2_vec2(mat, uv)
        assert returned is uv
        assert (_f32_bits(float(uv[0])), _f32_bits(float(uv[1]))) == out_bits
