"""osc() parameter automation: evaluator parity against the pinned upstream
oracle plus DSL-level render/error contracts — port of noisemaker-cpu
test/dsl-osc-automation.test.js against the real catalog bundle.

The fixture's expected values were captured from the pinned upstream tree's own
automation evaluator (Pipeline.prototype.resolveUniformValue) at the recorded
sourceRevision. The JS port additionally re-proves the fixture live against
NM_REFERENCE_ROOT with the upstream JavaScript evaluator; that leg needs a JS
runtime and stays in noisemaker-for-cpu's own suite.
"""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from noisemaker_cpu.automation import _js_round, evaluate_automation, is_automation_value, resolve_automation_uniform
from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

_FIXTURE = json.loads((Path(__file__).parent / "data" / "osc-automation-golden.json").read_text())
_SPECS = [None, {"min": 0, "max": 1}, {"min": -2, "max": 3}, {"type": "int"}, {"type": "int", "min": 1, "max": 5}]


def _rgba8(surface):
    return np.frombuffer(surface.to_rgba8(), dtype=np.uint8)


def test_osc_automation_matches_the_upstream_oracle_captured_at_the_pinned_revision():
    assert len(_FIXTURE["cases"]) > 0
    for case in _FIXTURE["cases"]:
        spec = _SPECS[case["specIndex"]]
        resolved = resolve_automation_uniform(case["config"], case["time"], spec)
        assert resolved == case["expected"], f'{case["label"]} t={case["time"]} spec={case["specIndex"]}'


def test_every_noise2d_case_from_the_upstream_range_is_covered():
    labels = {case["label"] for case in _FIXTURE["cases"] if case["config"]["oscType"] == 6}
    for suffix in ["defaults", "range", "speed2.5", "offset0.3", "seed42", "fm-speed", "nested-min", "negative-speed"]:
        assert f"kind6-{suffix}" in labels, f"missing kind6-{suffix}"


def test_evaluate_automation_keeps_the_unit_contract_and_depth_guard():
    sine = {"type": "Oscillator", "oscType": 0, "min": 0, "max": 1, "speed": 1, "offset": 0, "seed": 1}
    assert abs(evaluate_automation(sine, 0.25) - 0.5) < 1e-12
    assert evaluate_automation(sine, 0) == 0
    assert abs(evaluate_automation(sine, 1)) < 1e-12
    assert is_automation_value(sine) is True
    assert is_automation_value({"type": "Midi"}) is False
    # Depth > 8 collapses nested fields to the range-scaled zero, as upstream's
    # evaluator does; the top-level oscillator still evaluates deterministically.
    deep = sine
    for _ in range(10):
        deep = {"type": "Oscillator", "oscType": 0, "min": deep, "max": 1, "speed": 1, "offset": 0, "seed": 1}
    deep_value = evaluate_automation(deep, 0.5)
    assert math.isfinite(deep_value) and 0 <= deep_value <= 1


def test_an_osc_parameter_renders_byte_identically_to_its_resolved_numeric_value():
    time = 0.25
    animated = render_dsl(
        "search synth, filter\nnoise().threshold(level: osc(type: sine, min: 0.1, max: 0.4)).write(o0)\nrender(o0)",
        width=3,
        height=2,
        time=time,
    )
    expected_value = evaluate_automation(
        {"type": "Oscillator", "oscType": 0, "min": 0.1, "max": 0.4, "speed": 1, "offset": 0, "seed": 1}, time
    )
    numeric = render_dsl(
        f"search synth, filter\nnoise().threshold(level: {expected_value!r}).write(o0)\nrender(o0)",
        width=3,
        height=2,
        time=time,
    )
    assert np.array_equal(_rgba8(animated), _rgba8(numeric))


def test_an_osc_value_survives_compile_unchanged_and_animates_across_time():
    source = "search synth, filter\nnoise().threshold(level: osc(type: tri)).write(o0)\nrender(o0)"
    early = render_dsl(source, width=2, height=1, time=0.1)
    mid = render_dsl(source, width=2, height=1, time=0.5)
    assert not np.array_equal(_rgba8(early), _rgba8(mid))


def test_int_choices_params_round_the_resolved_automation_value():
    # The conditional int selector receives Math.round of the resolved automation
    # value (upstream resolveUniformValue's spec.type === 'int' contract); a
    # fractional value leaking into the integer uniform would render differently.
    time = 0.25
    raw = evaluate_automation(
        {"type": "Oscillator", "oscType": 0, "min": 0, "max": 1, "speed": 1, "offset": 0, "seed": 1}, time
    )
    result = render_dsl(
        "search synth, filter\nnoise().invert(mode: osc(type: sine)).write(o0)\nrender(o0)", width=2, height=1, time=time
    )
    numeric = render_dsl(
        f"search synth, filter\nnoise().invert(mode: {_js_round(raw)}).write(o0)\nrender(o0)",
        width=2,
        height=1,
        time=time,
    )
    assert np.array_equal(_rgba8(result), _rgba8(numeric))
    # And the rounded selection is observable: mode 0 and mode 1 render differently.
    assert not np.array_equal(
        _rgba8(render_dsl("search synth, filter\nnoise().invert(mode: 0).write(o0)\nrender(o0)", width=2, height=1, time=time)),
        _rgba8(render_dsl("search synth, filter\nnoise().invert(mode: 1).write(o0)\nrender(o0)", width=2, height=1, time=time)),
    )


def test_osc_compile_errors_and_fallbacks_mirror_the_upstream_contract():
    def pixels(source):
        return render_dsl(source, width=1, height=1).to_rgba8()

    # An osc() whose first positional is not an oscKind member is not an oscillator
    # upstream: the parameter takes its default.
    lift_default = pixels("search synth, filter\nnoise().threshold().write(o0)\nrender(o0)")
    assert pixels("search synth, filter\nnoise().threshold(level: osc(wobble)).write(o0)\nrender(o0)") == lift_default
    assert pixels("search synth, filter\nnoise().threshold(level: osc(7)).write(o0)\nrender(o0)") == lift_default
    with pytest.raises(DslError, match="unknown parameter 'phase'"):
        render_dsl(
            "search synth, filter\nnoise().threshold(level: osc(type: sine, phase: 1)).write(o0)\nrender(o0)",
            width=1,
            height=1,
        )
    with pytest.raises(DslError, match="min must be a number"):
        render_dsl(
            "search synth, filter\nnoise().threshold(level: osc(type: sine, min: [1, 2])).write(o0)\nrender(o0)",
            width=1,
            height=1,
        )
    assert pixels("search synth\nsolid(color: osc(sine)).write(o0)\nrender(o0)") == pixels(
        "search synth\nsolid().write(o0)\nrender(o0)"
    )


def test_osc_nesting_beyond_the_upstream_depth_limit_is_rejected_at_compile_time():
    nested = "osc(type: sine)"
    for _ in range(9):
        nested = f"osc(type: sine, min: {nested})"
    with pytest.raises(DslError, match=r"Automation nesting exceeds the maximum depth of 8"):
        render_dsl(
            f"search synth, filter\nnoise().threshold(level: {nested}).write(o0)\nrender(o0)", width=1, height=1
        )


def test_a_binding_can_hold_an_osc_value_for_reuse_across_steps():
    time = 0.25
    bound = render_dsl(
        "search synth, filter\nlet wobble = osc(type: sine, min: 0.1, max: 0.4)\n"
        "noise().threshold(level: wobble).write(o0)\nrender(o0)",
        width=3,
        height=2,
        time=time,
    )
    expected_value = evaluate_automation(
        {"type": "Oscillator", "oscType": 0, "min": 0.1, "max": 0.4, "speed": 1, "offset": 0, "seed": 1}, time
    )
    numeric = render_dsl(
        f"search synth, filter\nnoise().threshold(level: {expected_value!r}).write(o0)\nrender(o0)",
        width=3,
        height=2,
        time=time,
    )
    assert np.array_equal(_rgba8(bound), _rgba8(numeric))


@pytest.mark.parametrize("call", ["midi(channel: 1, min: 0.8)", "audio(band: audioBand.low, min: 0.8)"])
@pytest.mark.parametrize("binding", [False, True])
def test_realtime_input_warns_and_keeps_the_offline_default(call, binding, capsys):
    prefix = f"let input = {call}\n" if binding else ""
    value = "input" if binding else call
    ignored = render_dsl(
        f"search synth\n{prefix}noise(seed: 1, scaleX: {value}).write(o0)\nrender(o0)",
        width=8, height=8, time=0.25, seed=1,
    )
    diagnostic = capsys.readouterr()
    assert diagnostic.out == ""
    assert f"Warning: {call.split('(')[0]}() is unsupported in CPU ports; real-time input is unavailable" in diagnostic.err
    baseline = render_dsl("search synth\nnoise(seed: 1).write(o0)\nrender(o0)", width=8, height=8, time=0.25, seed=1)
    assert ignored.to_rgba8() == baseline.to_rgba8()
    assert capsys.readouterr().err == ""


_HEADER = "search synth, filter, mixer\n"
_FX = _meta()["effects"]


def _compile(body):
    return compile_dsl(f"{_HEADER}{body}\nrender(o0)", _FX)


def _param(program, func, name):
    steps = [step for chain in program["chains"] for step in chain["steps"]]
    return next(step["params"][name] for step in steps if step.get("effect_id", "").endswith(f"/{func}"))


def _default_value(effect_id, name):
    spec = _FX[effect_id]["params"][name]
    default = spec.get("default")
    if spec.get("type") in ("bool", "boolean"):
        return bool(default) if default is not None else False
    return default


def _oscillator(value):
    return {key: value[key] for key in ("type", "oscType", "min", "max", "speed", "offset", "seed")}


def _osc(**fields):
    return {"type": "Oscillator", "oscType": 0, "min": 0, "max": 1, "speed": 1, "offset": 0, "seed": 1, **fields}


def _out_of_range(name, func):
    return {"code": "S002", "severity": "warning", "message": f"Argument out of range for '{name}' in {func}()"}


def _unresolved_type(label):
    message = f"osc() type must resolve to a supported enum value: '{label}'" if label else (
        "osc() type must resolve to a supported enum value"
    )
    return {"code": "S002", "severity": "warning", "message": message}


def test_osc_resolves_osc_type_enum_paths_directly_and_via_let_and_drops_excess_positionals():
    expected_types = [("sine", 0), ("linear", 1), ("sawtooth", 2), ("sawtoothInv", 3), ("square", 4), ("noise1d", 5), ("noise2d", 6)]
    for name, kind in expected_types:
        direct = _compile(f"noise(scaleX: osc(type: oscType.{name}, min: 0.2, max: 0.8)).write(o0)")
        assert _oscillator(_param(direct, "noise", "scaleX"))["oscType"] == kind, f"direct oscType.{name}"
        assert direct["diagnostics"] == [], f"direct oscType.{name}"

        via_let = _compile(f"let k = oscType.{name}\nnoise(scaleX: osc(type: k)).write(o0)")
        assert _oscillator(_param(via_let, "noise", "scaleX"))["oscType"] == kind, f"let oscType.{name}"
        assert via_let["diagnostics"] == [], f"let oscType.{name}"

        chained = _compile(f"let k1 = oscType.{name}\nlet k2 = k1\nnoise(scaleX: osc(type: k2)).write(o0)")
        assert _oscillator(_param(chained, "noise", "scaleX"))["oscType"] == kind, f"chained let oscType.{name}"
        assert chained["diagnostics"] == [], f"chained let oscType.{name}"

    # An unknown oscType member and a bare oscType-only name fall back to oscType 0 with S002
    for type_expr, label in [("oscType.bogus", "oscType.bogus"), ("linear", "linear")]:
        fallback = _compile(f"noise(scaleX: osc(type: {type_expr})).write(o0)")
        assert _oscillator(_param(fallback, "noise", "scaleX"))["oscType"] == 0, type_expr
        assert fallback["diagnostics"] == [_unresolved_type(label)], type_expr

    # Excess positional arguments on an oscillator are dropped; a bare first positional
    # is not an oscillator, so the parameter takes its default with S002
    fallback = _compile("noise(scaleX: osc(sine, 0, 1, 1, 0, 1, 999)).write(o0)")
    assert _param(fallback, "noise", "scaleX") == _default_value("synth/noise", "scaleX")
    assert fallback["diagnostics"] == [_out_of_range("scaleX", "noise")]

    named = _compile("noise(scaleX: osc(min: 0, max: 1, speed: 2, offset: 1, seed: 0)).write(o0)")
    assert _oscillator(_param(named, "noise", "scaleX")) == _osc(speed=2, offset=1, seed=0)
    assert named["diagnostics"] == []

    exact_named = _compile("noise(scaleX: osc(type: oscType.linear, min: 0.2, max: 0.8, speed: 2, offset: 0.1, seed: 7)).write(o0)")
    assert _oscillator(_param(exact_named, "noise", "scaleX")) == _osc(oscType=1, min=0.2, max=0.8, speed=2, offset=0.1, seed=7)
    assert exact_named["diagnostics"] == []


def test_osc_follows_the_authority_for_excess_positionals_non_oscillators_and_unresolved_types():
    # The authority's parser fills the six slots and drops every further positional, with no diagnostic.
    for call, fields in [
        ("osc(oscKind.sine, 0, 1, 1, 0, 1, 999)", {}),
        ("osc(oscKind.sine, 0, 1, 1, 0, 1, 999, 5)", {}),
        ("osc(oscKind.sine, 0, 1, 1, 0, 1, unknownVar)", {}),
        ("osc(type: oscKind.sine, min: 0, max: 1, speed: 1, offset: 0, seed: 1)", {}),
        ("osc(type: oscType.linear, min: 0, max: 1, speed: 1, offset: 0, seed: 1)", {"oscType": 1}),
        ("osc(oscKind.tri, 0.2, 0.8, 2, 0.1, 3, 99)", {"oscType": 1, "min": 0.2, "max": 0.8, "speed": 2, "offset": 0.1, "seed": 3}),
        ("osc(min: 0, max: 1, speed: 2, offset: 1, seed: 0)", {"speed": 2, "offset": 1, "seed": 0}),
    ]:
        program = _compile(f"noise(scaleX: {call}).write(o0)")
        assert _oscillator(_param(program, "noise", "scaleX")) == _osc(**fields), call
        assert program["diagnostics"] == [], call

    # An osc() call with no type keyword, no oscKind member first, and keywords other than
    # the oscillator's own is not an oscillator: the parameter takes its default with S002.
    for body in [
        "noise(scaleX: osc(sine, 0, 1, 1, 0, 1)).write(o0)",
        "noise(scaleX: osc(oscType.linear, 2, 8)).write(o0)",
        "noise(scaleX: osc(tri)).write(o0)",
        "noise(scaleX: osc(1, 0, 1)).write(o0)",
        "noise(scaleX: osc(foo: 1)).write(o0)",
        "noise(scaleX: osc(sine, unknownVar)).write(o0)",
        "let k = oscKind.sine\nnoise(scaleX: osc(k, 0, 1)).write(o0)",
        "let o = osc(sine, 0, 1)\nnoise(scaleX: o).write(o0)",
    ]:
        program = _compile(body)
        assert _param(program, "noise", "scaleX") == _default_value("synth/noise", "scaleX"), body
        assert program["diagnostics"] == [_out_of_range("scaleX", "noise")], body

    for body, effect_id, name in [
        ("noise(octaves: osc(sine, 0, 1)).write(o0)", "synth/noise", "octaves"),
        ("noise(seed: osc(sine, 0, 1)).write(o0)", "synth/noise", "seed"),
        ("noise(wrap: osc(sine)).write(o0)", "synth/noise", "wrap"),
        ("noise(colorMode: osc(sine)).write(o0)", "synth/noise", "colorMode"),
        ("solid(color: osc(sine)).write(o0)", "synth/solid", "color"),
        ("noise().tint(color: osc(sine)).write(o0)", "filter/tint", "color"),
        ("media(imageSize: osc(sine)).write(o0)", "synth/media", "imageSize"),
    ]:
        program = _compile(body)
        assert _param(program, effect_id.split("/")[1], name) == _default_value(effect_id, name), body
        assert program["diagnostics"] == [_out_of_range(name, effect_id.split("/")[1])], body

    # Member parameters fall back to their declared default without S002; string parameters reject with S001.
    palette_fallback = _compile("noise().palette(index: osc(sine)).write(o0)")
    assert _param(palette_fallback, "palette", "index") == _default_value("filter/palette", "index")
    assert palette_fallback["diagnostics"] == []
    with pytest.raises(DslError) as text_error:
        _compile("noise().text(text: osc(sine)).write(o0)")
    assert text_error.value.code == "S001"
    assert str(text_error.value).endswith(": String parameter 'text' requires a quoted string literal, got Call")

    # Diagnostics follow parameter definition order regardless of argument write order.
    ordered_a = _compile("noise(scaleX: osc(sine, 0, 1), octaves: osc(sine)).write(o0)")
    ordered_b = _compile("noise(octaves: osc(sine), scaleX: osc(sine, 0, 1)).write(o0)")
    assert ordered_a["diagnostics"] == [_out_of_range("octaves", "noise"), _out_of_range("scaleX", "noise")]
    assert ordered_b["diagnostics"] == [_out_of_range("octaves", "noise"), _out_of_range("scaleX", "noise")]

    for call, fields in [
        ("osc(oscKind.sine, 0.2)", {"min": 0.2}),
        ("osc(min: 0.2)", {"min": 0.2}),
        ("osc()", {}),
    ]:
        program = _compile(f"noise(scaleX: {call}).write(o0)")
        assert _oscillator(_param(program, "noise", "scaleX")) == _osc(**fields), call
        assert program["diagnostics"] == [], call

    # A type that names no kind from 0 to 6 falls back to 0 with S002.
    for type_expr, label in [
        ("oscType.nope", "oscType.nope"),
        ("oscKind.nope", "oscKind.nope"),
        ("foo.bar", "foo.bar"),
        ("oscKind.sine.x", "oscKind.sine.x"),
        ("zzz", "zzz"),
        ("linear", "linear"),
        ("9", "9"),
        ("2.5", "2.5"),
        ("-1", "-1"),
        ("true", "true"),
        ("false", "[Boolean]"),
        ("midiMode.polyPressure", "midiMode.polyPressure"),
        ("1 + 9", "10"),
        ("[1, 2]", "[ArrayLiteral]"),
        ("vec3(1, 2, 3)", "vec3"),
        ("#ff0000", "1,0,0,1"),
        ("osc(type: sine)", "[Oscillator]"),
        ("osc(sine)", None),
    ]:
        program = _compile(f"noise(scaleX: osc(type: {type_expr})).write(o0)")
        assert _oscillator(_param(program, "noise", "scaleX")) == _osc(), type_expr
        assert program["diagnostics"] == [_unresolved_type(label)], type_expr

    let_osc_type = _compile("let o = osc(type: sine)\nnoise(scaleX: osc(type: o)).write(o0)")
    assert _oscillator(_param(let_osc_type, "noise", "scaleX")) == _osc()
    assert let_osc_type["diagnostics"] == [_unresolved_type("[Oscillator]")]

    positional_nope = _compile("noise(scaleX: osc(oscKind.nope, 0, 1)).write(o0)")
    assert _oscillator(_param(positional_nope, "noise", "scaleX")) == _osc()
    assert positional_nope["diagnostics"] == [_unresolved_type("oscKind.nope")]

    for type_expr, osc_type in [
        ("synth.noise.colorMode.rgb", 1),
        ("palette.fiveG", 2),
        ("tri", 1),
        ("sine", 0),
        ("0", 0),
    ]:
        program = _compile(f"noise(scaleX: osc(type: {type_expr})).write(o0)")
        assert _oscillator(_param(program, "noise", "scaleX")) == _osc(oscType=osc_type), type_expr
        assert program["diagnostics"] == [], type_expr

    with pytest.raises(DslError) as literal_error:
        _compile('noise(scaleX: osc(type: "sine")).write(o0)')
    assert literal_error.value.code == "S001"
    assert str(literal_error.value).endswith(": String literal not allowed for osc() type: 'sine'")
    with pytest.raises(DslError) as let_string_error:
        _compile('let s = "sine"\nnoise(scaleX: osc(type: s)).write(o0)')
    assert let_string_error.value.code == "S001"
    assert str(let_string_error.value).endswith(": String literal not allowed for osc() type: 'sine'")
    with pytest.raises(DslError) as empty_string_error:
        _compile('noise(scaleX: osc(type: "")).write(o0)')
    assert empty_string_error.value.code == "S001"
    assert str(empty_string_error.value).endswith(": String literal not allowed for osc() type: '[String]'")
    with pytest.raises(DslError) as base_label_error:
        _compile('noise(scaleX: osc(type: "type")).write(o0)')
    assert base_label_error.value.code == "S001"
    assert str(base_label_error.value).endswith("String literal not allowed for osc() type")
    unknown_keyword = _compile("noise(scaleX: osc(min: 0.2, foo: 1)).write(o0)")
    assert _param(unknown_keyword, "noise", "scaleX") == _default_value("synth/noise", "scaleX")
    assert unknown_keyword["diagnostics"] == [_out_of_range("scaleX", "noise")]
