import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from noisemaker_cpu.kernel_loader import load_kernel
from noisemaker_cpu.pass_runner import Ctx, run_pass
from noisemaker_cpu.runtime import Runtime
from noisemaker_cpu.surface import Surface
from transpiler.codegen import emit_python
from transpiler.parser import parse
from transpiler.preprocess import normalize

DATA = Path(__file__).parent / "data" / "cpu-sync"


def _from_bits(value):
    return struct.unpack("<f", struct.pack("<I", value))[0]


@pytest.mark.parametrize(
    "assignment,expected",
    [
        ("p = vec2(dot(p, vec2(2.0, 0.0)), dot(p, vec2(3.0, 0.0)));", [2, 3]),
        ("p = dot(p, vec2(2.0, 3.0)) * vec2(2.0, 3.0);", [16, 24]),
        ("p = vec2(p.x - 2.0 * p.y, -2.0 * p.x - p.y) / 2.0;", [-1.5, -2]),
        ("p = vec2(dot(p, p));", [5, 5]),
        ("p *= p;", [1, 4]),
        ("p = vec2(p.y, p[0x0]);", [2, 1]),
        ("p = vec2(p.y, p[0u]);", [2, 1]),
        ("p = vec2(p.t, p.s);", [2, 1]),
    ],
)
def test_vector_assignment_evaluates_components_before_writes(assignment, expected):
    source = (
        f"out vec4 fragColor; void main() {{ vec2 p = vec2(1.0, 2.0); {assignment} fragColor = vec4(p, 0.0, 1.0); }}"
    )
    normalized = normalize(source, {})
    kernel = load_kernel(emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"]))
    surface = run_pass(kernel, Ctx(Runtime()), 1, 1)
    assert np.array_equal(surface.data, np.array([*expected, 0, 1], dtype=np.float32))


def _ternary_surface(body, c):
    normalized = normalize(f"uniform float c; out vec4 fragColor; void main() {{ {body} }}", {})
    kernel = load_kernel(emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"]))
    return run_pass(kernel, Ctx(Runtime(), uniforms={"c": c}), 1, 1).data


@pytest.mark.parametrize(
    "body,expected_true,expected_false",
    [
        (
            "vec2 a = vec2(1.0, 2.0); vec2 b = vec2(3.0, 4.0);"
            "vec2 p = vec2(9.0); p = c > 0.5 ? a : b;"
            "fragColor = vec4(p, 0.0, 1.0);",
            [1, 2, 0, 1],
            [3, 4, 0, 1],
        ),
        (
            "vec2 a = vec2(1.0, 2.0); vec2 b = vec2(3.0, 4.0); vec2 d = vec2(5.0, 6.0);"
            "vec2 p = vec2(9.0); p = c > 0.5 ? a : (c < -0.5 ? b : d);"
            "fragColor = vec4(p, 0.0, 1.0);",
            [1, 2, 0, 1],
            [5, 6, 0, 1],
        ),
        (
            "vec2 p = vec2(1.0, 2.0); p += c > 0.5 ? vec2(10.0, 20.0) : vec2(1.0, 1.0);"
            "fragColor = vec4(p, 0.0, 1.0);",
            [11, 22, 0, 1],
            [2, 3, 0, 1],
        ),
        (
            "vec4 a = vec4(1.0, 2.0, 3.0, 4.0); vec4 b = vec4(5.0, 6.0, 7.0, 8.0);"
            "vec4 slots[2]; slots[1] = vec4(9.0); slots[1] = c > 0.5 ? a : b;"
            "fragColor = slots[1];",
            [1, 2, 3, 4],
            [5, 6, 7, 8],
        ),
        (
            "vec2 a = vec2(1.0, 2.0); vec2 b = vec2(3.0, 4.0);"
            "vec2 p = vec2(9.0); p = (c > 0.5 ? a : b);"
            "fragColor = vec4(p, 0.0, 1.0);",
            [1, 2, 0, 1],
            [3, 4, 0, 1],
        ),
    ],
)
def test_ternary_vector_assignment_writes_target_from_both_branches(body, expected_true, expected_false):
    # glsl-transpiler lowers a whole-vector assignment with a ternary right-hand
    # side as `cond ? a : b.reduce((res,el,i)=>(res[i] = el, res), target)`;
    # unparenthesized, member-access precedence binds `.reduce` to the false
    # branch only, so the true branch evaluates without writing `target`. The
    # oracle parenthesizes the ternary (`scripts/upstream/compile-glsl.js`
    # transforms.assign) so both branches copy into `target`; every branch of
    # these shapes must store through, including the indexed slot
    # (temporalAberration's history slots).
    assert _ternary_surface(body, 1.0).tolist() == [np.float32(v) for v in expected_true]
    assert _ternary_surface(body, 0.0).tolist() == [np.float32(v) for v in expected_false]


def test_metal_division_matches_retained_m4_operands():
    from noisemaker_cpu.metal_division import metal_divide

    fixture = json.loads((DATA / "metal-division-m4.json").read_text())
    for a, b, expected in fixture["runtime"] + fixture["special"]:
        actual = np.float32(metal_divide(_from_bits(a), _from_bits(b)))
        wanted = _from_bits(expected)
        assert (np.isnan(actual) and np.isnan(wanted)) or actual.tobytes() == np.float32(wanted).tobytes(), (a, b)


def test_runtime_sampler_matches_retained_m4_boundaries():
    fixture = json.loads((DATA / "nearest-texel-m4.json").read_text())
    rt = Runtime()
    for width, bits, column in fixture["boundaries"]:
        surface = Surface(width, 1)
        surface.data[0::4] = np.arange(width)
        assert rt.texture(surface, [_from_bits(bits), 0.5])[0] == column
    surface = Surface(41, 3)
    for y in range(3):
        for x in range(41):
            start = ((2 - y) * 41 + x) * 4
            surface.data[start : start + 2] = [x, y]
    for u, v, column, row in fixture["special41x3"]:
        assert np.array_equal(rt.texture(surface, [_from_bits(u), _from_bits(v)])[:2], [column, row])


def test_reciprocal_data_reconstructs_the_retained_capture_hash():
    import hashlib

    from noisemaker_cpu._metal_reciprocal import METAL_RECIPROCAL
    from noisemaker_cpu.metal_division import reciprocal_deviations

    deviations = np.unpackbits(np.frombuffer(reciprocal_deviations(), dtype=np.uint8), bitorder="little")
    table = np.zeros(1 << 23, dtype=np.uint8)
    for start in range(1, 1 << 23, 1 << 18):
        end = min(start + (1 << 18), 1 << 23)
        scaled = 140737488355328 / (8388608.0 + np.arange(start, end))
        table[start:end] = deviations[start:end] * np.where(scaled - np.floor(scaled) < 0.5, 1, 2)
    packed = np.bitwise_or.reduce(table.reshape(-1, 4) << np.array([0, 2, 4, 6], dtype=np.uint8), axis=1)
    assert hashlib.sha256(packed.tobytes()).hexdigest() == METAL_RECIPROCAL["tableSha256"]


def test_float_division_classifies_runtime_and_folded_divisors():
    source = """
        uniform float width;
        out vec4 fragColor;
        float helper(float x, float divisor) { return x / divisor; }
        void main() {
            float localWidth = width + 1.0;
            float a = 7.0 / width;
            float b = 7.0 / localWidth;
            float c = 7.0 / 41.0;
            fragColor = vec4(a, b, c, helper(7.0, 41.0));
        }
    """
    normalized = normalize(source, {})
    generated = emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"])
    assert "rt.fdiv(rt.f(7.0), _u_width, 1)" in generated
    assert "rt.fdiv(rt.f(7.0), localWidth, 1)" in generated
    assert 'rt.binary("/", x, divisor, 1, "float")' in generated


def test_murmur_finalizer_routes_by_body_for_arbitrary_names():
    source = """
        uint hash_mix(uint v) {
            v = v ^ (v >> 16u); v = v * 0x7feb352du;
            v = v ^ (v >> 15u); v = v * 0x846ca68bu;
            v = v ^ (v >> 16u); return v;
        }
        out vec4 fragColor;
        void main() { fragColor = vec4(float(hash_mix(0xfedcba98u))); }
    """
    normalized = normalize(source, {})
    generated = emit_python(
        parse(normalized["source"]), normalized["outputs"], normalized["varyings"], effect_id="filter/spookyTicker"
    )
    assert "rt.hash_uint(rt.i(4275878552))" in generated
    kernel = load_kernel(generated)
    assert run_pass(kernel, Ctx(Runtime()), 1, 1).data[0] == np.float32(Runtime().hash_uint(0xFEDCBA98))
    changed = source.replace("v >> 15u", "v >> 14u")
    normalized = normalize(changed, {})
    generated = emit_python(
        parse(normalized["source"]), normalized["outputs"], normalized["varyings"], effect_id="filter/spookyTicker"
    )
    assert "rt.hash_uint(" not in generated


def test_metal_quarter_turn_trig_matches_retained_m4_bits():
    from noisemaker_cpu.metal_quarter_turn import (
        metal_quarter_turn_cos,
        metal_quarter_turn_sin,
        metal_rotate_mat2vec2,
    )

    k = float(np.float32(np.float32(np.pi * 2) * np.float32(1 / 360)))
    # Deg, rad bits, sin bits, cos bits — Apple M4 Metal quarter-turn lowering,
    # pinned by the sibling's metal-parity-regressions suite.
    expected_bits = [
        [30, 0xBF060A93, 0xBF000001, 0x3F5DB3D7],
        [45, 0xBF490FDC, 0xBF3504F4, 0x3F3504F3],
        [-45, 0x3F490FDC, 0x3F3504F4, 0x3F3504F3],
        [60, 0xBF860A93, 0xBF5DB3D8, 0x3EFFFFFC],
        [90, 0xBFC90FDC, 0xBF800000, 0xB42EEF4C],
        [135, 0xC016CBE5, 0xBF3504F0, 0xBF3504F5],
        [-135, 0x4016CBE5, 0x3F3504F0, 0xBF3504F5],
        [150, 0xC0278D37, 0xBEFFFFFC, 0xBF5DB3D8],
    ]
    for deg, rad_bits, sin_bits, cos_bits in expected_bits:
        rad = float(np.float32(-float(deg) * k))
        assert _from_bits(rad_bits) == rad, deg
        assert np.float32(metal_quarter_turn_sin(rad)).tobytes() == np.float32(_from_bits(sin_bits)).tobytes(), deg
        assert np.float32(metal_quarter_turn_cos(rad)).tobytes() == np.float32(_from_bits(cos_bits)).tobytes(), deg
    for deg in [0, 15, 30, 45, 60, 90, 135, 180, 225, 270, 315, 360, -45, -90, -135, -180, -360]:
        rad = float(np.float32(-float(deg) * k))
        assert abs(metal_quarter_turn_sin(rad) - math.sin(rad)) < 1e-6, deg
        assert abs(metal_quarter_turn_cos(rad) - math.cos(rad)) < 1e-6, deg
    assert metal_quarter_turn_sin(0.0) == 0.0 and math.copysign(1, metal_quarter_turn_sin(0.0)) == 1
    assert metal_quarter_turn_sin(-0.0) == 0.0 and math.copysign(1, metal_quarter_turn_sin(-0.0)) == -1
    assert metal_quarter_turn_cos(0.0) == 1.0 and metal_quarter_turn_cos(-0.0) == 1.0
    assert math.isnan(metal_quarter_turn_sin(math.nan))
    assert math.isnan(metal_quarter_turn_cos(math.inf))
    assert math.isnan(metal_quarter_turn_cos(-math.inf))
    uv = np.array([1.5, -0.75], dtype=np.float32)
    matrix = np.array([0.5, -0.25, 0.75, 2.0], dtype=np.float32)
    metal_rotate_mat2vec2(matrix, uv)
    # Metal FMA schedule: uv[0] = fma(m0, vx, f32(m2 * vy)),
    # uv[1] = fma(m3, vy, f32(m1 * vx)) — the product rounds before the add.
    vx, vy = 1.5, -0.75
    wanted = [
        np.float32(np.float32(matrix[0]) * np.float32(vx) + np.float32(np.float32(matrix[2]) * np.float32(vy))),
        np.float32(np.float32(matrix[3]) * np.float32(vy) + np.float32(np.float32(matrix[1]) * np.float32(vx))),
    ]
    assert np.array_equal(uv, np.array(wanted, dtype=np.float32))


def test_rotate_kernel_lowers_trig_and_matrix_multiply_to_the_metal_paths():
    rot = (Path("src/noisemaker_cpu/bundle") / "kernels" / "python" / "filter__rotate__rot.py").read_text()
    assert 'rt.metal_cos(angle, width=1)' in rot
    assert 'rt.metal_sin(angle, width=1)' in rot
    assert 'rt.metal_rotate_mat2vec2(' in rot
    assert 'rt.matrix_mult(' not in rot
    assert 'rt.f(0.002777777777777778)' in rot  # f32(1/360) folded constant factor
    for name in ("filter__chrome__chBlurH", "filter__chrome__chBlurV"):
        source = (Path("src/noisemaker_cpu/bundle") / "kernels" / "python" / f"{name}.py").read_text()
        assert 'rt.construct(1, rt.f(0.01))' in source  # f32(1/100) reciprocal multiply
        assert 'rt.binary("/", _u_smoothness, rt.f(100.0)' not in source


def test_compound_float_division_uses_runtime_reciprocal():
    normalized = normalize(
        "uniform float width; out vec4 fragColor; void main() { vec2 p=vec2(1.0,3.0);"
        " p /= width; float x=1.0; x /= width; fragColor=vec4(p,x,1.0); }",
        {},
    )
    generated = emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"])
    kernel = load_kernel(generated)
    actual = run_pass(kernel, Ctx(Runtime(), uniforms={"width": 41.0}), 1, 1).data
    from noisemaker_cpu.metal_division import metal_divide

    assert np.array_equal(actual, np.array([metal_divide(1, 41), metal_divide(3, 41), 1 / 41, 1], dtype=np.float32))


def test_vector_cast_of_integer_operands_keeps_source_integer_evidence():
    source = (
        "uniform ivec2 dims; uniform ivec2 xy; out vec4 fragColor;"
        " void main() { vec2 p=vec2(xy)/vec2(dims); fragColor=vec4(p,0.0,1.0); }"
    )
    normalized = normalize(source, {})
    generated = emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"])
    assert "rt.fdiv" not in generated


def test_spooky_ternary_integer_divisions_truncate_each_branch():
    source = (
        "out vec4 fragColor; uniform int sx; uniform int CELL_W; void main() {"
        " int cellX=sx >= 0 ? sx / CELL_W : (sx-CELL_W+1)/CELL_W; fragColor=vec4(float(cellX)); }"
    )
    normalized = normalize(source, {})
    kernel = load_kernel(
        emit_python(
            parse(normalized["source"]), normalized["outputs"], normalized["varyings"], effect_id="filter/spookyTicker"
        )
    )
    assert run_pass(kernel, Ctx(Runtime(), uniforms={"sx": -7, "CELL_W": 3}), 1, 1).data[0] == -3


def test_integer_scalar_splat_has_float_division_evidence():
    normalized = normalize(
        "uniform int x; uniform ivec2 dims; out vec4 fragColor;"
        " void main() { vec2 p=vec2(x)/vec2(dims); fragColor=vec4(p,0.0,1.0); }",
        {},
    )
    generated = emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"])
    assert "rt.fdiv" in generated


def test_murmur_named_hash_uint_does_not_route_a_different_body():
    normalized = normalize(
        "uint hash_uint(uint v) { v ^= v >> 16u; v *= 0x7feb352du; v ^= v >> 14u;"
        " v *= 0x846ca68bu; v ^= v >> 16u; return v; }"
        " out vec4 fragColor; void main() { fragColor=vec4(float(hash_uint(7u))); }",
        {},
    )
    generated = emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"])
    assert "rt.hash_uint(" not in generated


def test_ternary_with_nested_calls_keeps_source_fractional_division():
    normalized = normalize(
        "uniform int a; uniform int b; uniform int CW; out vec4 fragColor;"
        " void main() { int x=a>0 ? (abs(a)+b)/CW : (abs(b)+a)/CW; fragColor=vec4(float(x)); }",
        {},
    )
    generated = emit_python(
        parse(normalized["source"]), normalized["outputs"], normalized["varyings"], effect_id="filter/spookyTicker"
    )
    assert "rt.trunc64(" not in generated


@pytest.mark.parametrize(
    "expression,expected",
    [
        ("a>0 ? (a*(b+1))/CW : ((a+b)*2)/CW", 2 / 3),
        ("a>0 ? (-a)/CW : (-b)/CW", 0),
    ],
)
def test_ternary_division_preserves_parenthesis_boundaries(expression, expected):
    normalized = normalize(
        f"uniform int a; uniform int b; uniform int CW; out vec4 fragColor;"
        f" void main() {{ int x={expression}; fragColor=vec4(float(x)); }}",
        {},
    )
    kernel = load_kernel(
        emit_python(
            parse(normalized["source"]), normalized["outputs"], normalized["varyings"], effect_id="filter/spookyTicker"
        )
    )
    actual = run_pass(kernel, Ctx(Runtime(), uniforms={"a": 1, "b": 1, "CW": 3}), 1, 1)
    assert np.array_equal(actual.data, np.full(4, expected, dtype=np.float32))


@pytest.mark.parametrize(
    "color_mode,state,seed,reset,speed,weight,density,rule,expected",
    [
        (1, [0, 0, 0, 0], [1, 1, 1, 1], False, 100, 0, 0, 5, [1, 0, 0, 1]),
        (1, [0, 0, 0, 0], [0, 0, 0, 0], False, 100, 0, 100, 5, [1, 0, 0, 1]),
        (1, [1, 0.7, 0, 1], [1, 1, 1, 1], True, 100, 0, 0, 5, [1, 0, 0, 1]),
        (1, [1, 0.25, 0, 1], [0, 0, 0, 0], False, 100, 0, 0, 5, [1, 0.26, 0, 1]),
        (1, [1, 0.995, 0, 1], [0, 0, 0, 0], False, 100, 0, 0, 5, [1, 1, 0, 1]),
        (1, [1, 0.25, 0, 1], [0, 0, 0, 0], False, 100, 0, 0, 0,
         [2.2351741790771484e-8, 5.587935447692871e-9, 0, 1]),
        (1, [1, 0.25, 0, 1], [0, 0, 0, 0], False, 50, 50, 0, 0, [0.25, 0.125, 0, 1]),
        (0, [0, 0, 0, 0], [1, 1, 1, 1], False, 100, 0, 0, 5, [1, 1, 1, 1]),
        (0, [1, 0.25, 0, 1], [0, 0, 0, 0], False, 50, 50, 0, 0, [0.25, 0.25, 0.25, 1]),
    ],
    ids=["seed", "random-seed", "reset", "survive", "age-clamp", "death", "weighted-speed", "mono-seed", "mono-speed"],
)
def test_cellular_automata3d_state_retains_age(
    color_mode, state, seed, reset, speed, weight, density, rule, expected
):
    path = Path(__file__).parents[1] / "src/noisemaker_cpu/bundle/kernels/python/synth3d__cellularAutomata3d__simulate.py"
    kernel = load_kernel(path.read_text())
    ctx = Ctx(
        Runtime(),
        uniforms={
            "volumeSize": 1, "ruleIndex": rule, "neighborMode": 0,
            "colorMode": color_mode, "resetState": reset, "speed": speed,
            "weight": weight, "density": density,
        },
        textures={"stateTex": Surface(1, 1).clear(state), "seedTex": Surface(1, 1).clear(seed)},
    )
    actual = run_pass(kernel, ctx, 1, 1)
    np.testing.assert_array_equal(actual.data, np.array(expected, dtype=np.float32))
