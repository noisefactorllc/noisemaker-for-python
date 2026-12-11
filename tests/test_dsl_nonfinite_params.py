"""The DSL passes non-finite numeric arguments through bool/member/palette
validation and rejects them for float — port of noisemaker-for-cpu
test/dsl-nonfinite-params.test.js (GAP-097).

Upstream numbers are IEEE doubles, so `x / 0` evaluates to +/-Infinity and
`0 / 0` to NaN rather than raising. The upstream range's pinned-reference-
compiler leg needs a JS runtime and stays in noisemaker-for-cpu's own suite.
"""

import math

import pytest

from noisemaker_cpu.dsl.compiler import compile_dsl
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


def test_float_parameters_reject_non_finite_arguments():
    """The oracle's normalizeValue float case has no non-finite allowance (its
    allowNonFiniteNumber option covers only bool/member/palette), so a direct
    argument and a `let`-bound one — which keeps its exact value — both reject.
    """
    for value in NON_FINITE:
        sources = [
            f"search synth\nnoise(scaleX: {value}).write(o0)\nrender(o0)",
            f"search synth\nlet x = {value}\nnoise(scaleX: x).write(o0)\nrender(o0)",
        ]
        for source in sources:
            with pytest.raises(TypeError, match='Parameter "scaleX" must be a finite number'):
                render_dsl(source, width=4, height=4)
    finite = render_dsl("search synth\nnoise(scaleX: 4, scaleY: 4).write(o0)\nrender(o0)", width=4, height=4)
    assert finite.width == 4
