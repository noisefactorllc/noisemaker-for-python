"""The DSL passes non-finite numeric arguments through bool/member/palette
validation and rejects them for float — port of noisemaker-for-cpu
test/dsl-nonfinite-params.test.js (GAP-097).

Upstream numbers are IEEE doubles, so `x / 0` evaluates to +/-Infinity and
`0 / 0` to NaN rather than raising. The upstream range's pinned-reference-
compiler leg needs a JS runtime and stays in noisemaker-for-cpu's own suite.
"""

import math

import numpy as np
import pytest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta, render_dsl

NON_FINITE = ["1 / 0", "-1 / 0", "0 / 0"]
NUMBER_VALUES = {"1 / 0": math.inf, "-1 / 0": -math.inf, "0 / 0": math.nan}

CASES = [
    {
        "label": "noise(ridges: V)",
        "template": "search synth\nnoise(ridges: V).write(o0)\nrender(o0)",
        "portId": "synth/noise",
        "param": "ridges",
        "type": "bool",
    },
    {
        "label": "curl(ridges: V)",
        "template": "search synth, filter\ncurl(ridges: V).write(o0)\nrender(o0)",
        "portId": "synth/curl",
        "param": "ridges",
        "type": "bool",
    },
    {
        "label": "channel(channel: V)",
        "template": "search synth, filter\nnoise().channel(channel: V).write(o0)\nrender(o0)",
        "portId": "filter/channel",
        "param": "channel",
        "type": "member",
    },
    {
        "label": "osc2d(oscType: V)",
        "template": "search synth\nosc2d(oscType: V).write(o0)\nrender(o0)",
        "portId": "synth/osc2d",
        "param": "oscType",
        "type": "member",
    },
    {
        "label": "palette(index: V)",
        "template": "search synth, filter\nnoise().palette(index: V).write(o0)\nrender(o0)",
        "portId": "filter/palette",
        "param": "index",
        "type": "palette",
    },
    {
        "label": "palette3d(index: V)",
        "template": "search synth3d, filter3d, render\nnoise3d(seed: 1).palette3d(index: V).render3d().write(o0)\nrender(o0)",
        "portId": "filter3d/palette3d",
        "param": "index",
        "type": "member",
    },
]

_MISSING = object()


def _case_programs(bound, value):
    programs = []
    for entry in CASES:
        if bound:
            lines = entry["template"].split("\n")
            source = f"search {lines[0][len('search '):]}\nlet x = {value}\n" + "\n".join(lines[1:]).replace("V", "x")
        else:
            source = entry["template"].replace("V", value)
        programs.append({**entry, "bound": bound, "value": value, "source": source})
    return programs


def _all_programs():
    return [
        program
        for value in NON_FINITE
        for bound in (False, True)
        for program in _case_programs(bound, value)
    ]


def _port_param(source, port_id, param):
    plan = compile_dsl(source, _meta()["effects"])
    for chain in plan["chains"]:
        for step in chain["steps"]:
            if step["kind"] == "effect" and step["effect_id"] == port_id and param in step["params"]:
                return step["params"][param]
    return _MISSING


def _same_value(left, right):
    if (
        isinstance(left, (int, float)) and not isinstance(left, bool)
        and isinstance(right, (int, float)) and not isinstance(right, bool)
    ):
        if math.isnan(left) and math.isnan(right):
            return True
        return left == right and math.copysign(1.0, left) == math.copysign(1.0, right)
    return left == right


def test_bool_parameters_coerce_non_finite_number_arguments():
    for entry in _case_programs(False, "1 / 0") + _case_programs(True, "0 / 0"):
        if entry["type"] != "bool":
            continue
        assert _port_param(entry["source"], entry["portId"], entry["param"]) is True, f'{entry["label"]}: {entry["source"]}'
    assert _port_param("search synth\nnoise(ridges: 0).write(o0)\nrender(o0)", "synth/noise", "ridges") is False
    assert _port_param("search synth\nnoise(ridges: 2).write(o0)\nrender(o0)", "synth/noise", "ridges") is True


def test_member_parameters_pass_non_finite_numbers_through_and_keep_let_bound_ones():
    for value in NON_FINITE:
        for entry in CASES:
            if entry["type"] != "member":
                continue
            direct = _port_param(entry["template"].replace("V", value), entry["portId"], entry["param"])
            assert _same_value(direct, NUMBER_VALUES[value]), f'{entry["label"]}: {value}'
            bound_source = next(
                item["source"] for item in _case_programs(True, value) if item["portId"] == entry["portId"]
            )
            bound = _port_param(bound_source, entry["portId"], entry["param"])
            assert _same_value(bound, NUMBER_VALUES[value]), f'{entry["label"]}: let x = {value}'
    bound_zero = _port_param(
        next(item["source"] for item in _case_programs(True, "-0") if item["portId"] == "filter/channel"),
        "filter/channel",
        "channel",
    )
    assert bound_zero == 0
    assert math.copysign(1.0, bound_zero) < 0


def test_palette_parameters_pass_non_finite_numbers_through_and_keep_let_bound_ones():
    for value in NON_FINITE:
        for entry in CASES:
            if entry["type"] != "palette":
                continue
            direct = _port_param(entry["template"].replace("V", value), entry["portId"], entry["param"])
            assert _same_value(direct, NUMBER_VALUES[value]), f'{entry["label"]}: {value}'
            bound_source = next(
                item["source"] for item in _case_programs(True, value) if item["portId"] == entry["portId"]
            )
            bound = _port_param(bound_source, entry["portId"], entry["param"])
            assert _same_value(bound, NUMBER_VALUES[value]), f'{entry["label"]}: let x = {value}'
    bound_zero = _port_param(
        next(item["source"] for item in _case_programs(True, "-0") if item["portId"] == "filter/palette"),
        "filter/palette",
        "index",
    )
    assert bound_zero == 0
    assert math.copysign(1.0, bound_zero) < 0


def test_palette_typed_classicnoisedeck_param_keeps_the_let_bound_value():
    value = _port_param(
        "search synth, classicNoisedeck\nlet x = 1 / 0\nfractal(palette: x).write(o0)\nrender(o0)",
        "classicNoisedeck/fractal",
        "palette",
    )
    assert value == math.inf


def test_compiling_non_finite_boolean_and_member_arguments_emits_no_diagnostics(capsys):
    for program in _all_programs():
        compile_dsl(program["source"], _meta()["effects"])
    assert capsys.readouterr().err == ""


def test_runtime_rendering_handles_non_finite_and_null_member_and_palette_values():
    for program in _all_programs():
        source3d = (
            program["source"]
            .replace("noise3d(seed: 1)", "noise3d(seed: 1, volumeSize: 4)")
            .replace("palette3d(", "palette3d(volumeSize: 4, ")
        )
        surface = render_dsl(source3d, width=8, height=8, seed=1, time=0.25)
        assert surface.width == 8, source3d
        data = surface.data.ravel().tolist()
        assert all(value == value and -math.inf < value < math.inf for value in data), source3d


def test_float_parameters_take_their_default_on_a_non_finite_dsl_argument():
    """A division-by-zero result reports S002 and the parameter takes its
    declared default (source #543/#533). The direct API's normalizeValue float
    case has no non-finite allowance, so it keeps rejecting the same value.
    """
    for value in NON_FINITE:
        sources = [
            f"search synth\nnoise(scaleX: {value}).write(o0)\nrender(o0)",
            f"search synth\nlet x = {value}\nnoise(scaleX: x).write(o0)\nrender(o0)",
        ]
        for source in sources:
            plan = compile_dsl(source, _meta()["effects"])
            step = next(
                entry for chain in plan["chains"] for entry in chain.get("steps", []) if entry.get("kind") == "effect"
            )
            assert step["params"]["scaleX"] == 75, source
            assert [entry["code"] for entry in plan["diagnostics"]] == ["S002"], source
            assert "requires a finite number" in plan["diagnostics"][0]["message"], source
    finite = render_dsl("search synth\nnoise(scaleX: 4, scaleY: 4).write(o0)\nrender(o0)", width=4, height=4)
    assert finite.width == 4


def _step_params(source):
    plan = compile_dsl(source, _meta()["effects"])
    steps = [
        entry for chain in plan["chains"] for entry in chain.get("steps", []) if entry.get("kind") == "effect"
    ]
    return steps[-1]["params"], [f"{entry['code']}:{entry['message']}" for entry in plan["diagnostics"]]


def test_int_parameters_take_their_default_on_a_non_finite_dsl_argument():
    params, messages = _step_params("search synth\nnoise(seed: 0 / 0).write(o0)\nrender(o0)")
    assert params["seed"] == 1
    assert messages == ["S002:Argument out of range for 'seed' in noise() (got NaN, requires a finite number)"]


def test_vec2_parameters_validate_their_constructor_scalar_string_and_identifier_forms():
    base = "search synth, filter, mixer, render\n{}\nrender(o0)"
    fallback = [1024, 1024]
    cases = [
        ["media(imageSize: 5).write(o0)", fallback, 1],
        ["media(imageSize: true).write(o0)", fallback, 1],
        ["media(imageSize: osc()).write(o0)", fallback, 1],
        ["media(imageSize: midi(channel: 1)).write(o0)", fallback, 1],
        ["media(imageSize: audio(band: audioBand.low)).write(o0)", fallback, 1],
        ["media(imageSize: vec2(1 / 0, 0 / 0)).write(o0)", fallback, 2],
        ["media(imageSize: vec2(32, 1 / 0)).write(o0)", fallback, 1],
        ["media(imageSize: vec2(1 / 0, 24)).write(o0)", fallback, 1],
        ["media(imageSize: vec2(\"x\", 256)).write(o0)", [0, 256], 1],
        ["media(imageSize: vec2(32, 24)).write(o0)", [32, 24], 0],
        ["media(imageSize: time).write(o0)", fallback, 1],
        ["media(imageSize: #ff0000).write(o0)", fallback, 1],
    ]
    for body, expected, warnings in cases:
        params, messages = _step_params(base.format(body))
        assert params["imageSize"] == expected, body
        assert len(messages) == warnings, body
        assert all(message.startswith("S002:") for message in messages), body
        if "1 / 0" in body:
            assert all("requires a finite number" in message for message in messages), body
    for body, message in [
        ['media(imageSize: "bad").write(o0)', "String literal not allowed for vec2 parameter 'imageSize'"],
        ["media(imageSize: missingVar).write(o0)", "Variable used before assignment: 'missingVar'"],
        ['let z = "x"\nmedia(imageSize: z).write(o0)', "String literal not allowed for vec2 parameter 'imageSize'"],
    ]:
        with pytest.raises(DslError, match=message):
            compile_dsl(base.format(body), _meta()["effects"])


def test_array_literals_keep_their_length_and_a_hex_color_supplies_alpha():
    base = "search synth, filter, mixer, render\n{}\nrender(o0)"
    params, messages = _step_params(base.format('media(imageSize: [1, "x", 3]).write(o0)'))
    assert params["imageSize"] == [1, 0, 3]
    assert messages == ["S002:Array element must be a number for 'imageSize' in media()"]
    params, messages = _step_params(base.format('noise().lighting(lightDirection: [1, 2, 3, 4, 5]).write(o0)'))
    assert params["lightDirection"] == [1, 2, 3, 4, 5]
    assert messages == []
    for body, expected in [
        ['noise().lighting(lightDirection: #ff000080).write(o0)', [1, 0, 0]],
        ['noise().lighting(lightDirection: #ff0000).write(o0)', [1, 0, 0]],
    ]:
        params, messages = _step_params(base.format(body))
        assert params["lightDirection"] == expected, body
        assert messages == [], body


def test_vector_and_color_parameters_fall_back_on_a_non_finite_component():
    base = "search synth, synth3d, filter, mixer, render\n{}\nrender(o0)"
    for body, expected in [
        ["media(imageSize: vec2(1 / 0, 0 / 0)).write(o0)", [1024, 1024]],
        ["noise().lighting(lightDirection: vec3(1 / 0, 0 / 0, 1)).write(o0)", [0.5, 0.5, 1]],
        ["remap(zone0_bounds: [1 / 0, 0 / 0, 1, 1]).write(o0)", [0, 0, 1, 1]],
        ["solid(color: [1 / 0, 0 / 0, 0]).write(o0)", [0.5, 0.5, 0.5]],
        ["solid(color: vec3(1 / 0, 0 / 0, 0)).write(o0)", [0.5, 0.5, 0.5]],
    ]:
        params, messages = _step_params(base.format(body))
        key = next(name for name in ("imageSize", "lightDirection", "zone0_bounds", "color") if name in params)
        assert params[key] == expected, body
        assert messages, body
        assert all(message.startswith("S002:") and "requires a finite number" in message for message in messages), body


def test_a_short_or_long_vector_parameter_takes_the_declared_width_at_uniform_binding():
    program = "search synth, filter\nnoise().lighting(lightDirection: {}).write(o0)\nrender(o0)"
    short = render_dsl(program.format("[1, 2]"), width=8, height=8, seed=1, time=0.25)
    padded = render_dsl(program.format("[1, 2, 1]"), width=8, height=8, seed=1, time=0.25)
    assert np.array_equal(short.data, padded.data)
    long = render_dsl(program.format("[1, 2, 3, 4]"), width=8, height=8, seed=1, time=0.25)
    truncated = render_dsl(program.format("[1, 2, 3]"), width=8, height=8, seed=1, time=0.25)
    assert np.array_equal(long.data, truncated.data)

