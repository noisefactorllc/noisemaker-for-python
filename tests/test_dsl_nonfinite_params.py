"""The DSL passes non-finite numeric arguments through bool/member/palette
validation — port of noisemaker-for-cpu test/dsl-nonfinite-params.test.js
(GAP-097).

The pinned reference compiler evaluates a bool parameter from a Number
argument with `value !== 0`, passes a direct non-finite Number through
member/palette validation, and resolves a `let`-bound non-finite Number to
its JSON-serialized form (None, with -0 becoming 0). Upstream numbers are
IEEE doubles, so `x / 0` evaluates to +/-Infinity and `0 / 0` to NaN rather
than raising.
"""

import math

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl


def _param_of(source, key):
    plan = compile_dsl(source, _meta()["effects"])
    for chain in plan["chains"]:
        for step in chain["steps"]:
            if step["kind"] == "effect" and key in step["params"]:
                return step["params"][key]
    return None


def test_bool_parameters_coerce_non_finite_number_arguments():
    for value in ["1 / 0", "-1 / 0", "0 / 0"]:
        direct = _param_of(f"search synth\nnoise(ridges: {value}).write(o0)\nrender(o0)", "ridges")
        assert direct is True, f"ridges: {value}"
        bound = _param_of(f"search synth\nlet x = {value}\nnoise(ridges: x).write(o0)\nrender(o0)", "ridges")
        assert bound is True, f"ridges: let x = {value}"
    assert _param_of("search synth\nnoise(ridges: 0).write(o0)\nrender(o0)", "ridges") is False
    assert _param_of("search synth\nnoise(ridges: 2).write(o0)\nrender(o0)", "ridges") is True
    assert _param_of("search synth, filter\ncurl(ridges: 1 / 0).write(o0)\nrender(o0)", "ridges") is True
    assert _param_of("search synth, filter\ncurl(ridges: 0 / 0).write(o0)\nrender(o0)", "ridges") is True


def test_member_parameters_pass_non_finite_numbers_through_and_json_clone_let_bound_ones():
    values = {"1 / 0": math.inf, "-1 / 0": -math.inf, "0 / 0": math.nan}
    for source, expected in values.items():
        direct = _param_of(f"search synth, filter\nnoise().channel(channel: {source}).write(o0)\nrender(o0)", "channel")
        assert direct == expected or (math.isnan(direct) and math.isnan(expected)), f"channel: {source}"
        bound = _param_of(f"search synth, filter\nlet x = {source}\nnoise().channel(channel: x).write(o0)\nrender(o0)", "channel")
        assert bound is None, f"channel: let x = {source}"
    bound_zero = _param_of(
        "search synth, filter\nlet x = -0\nnoise().channel(channel: x).write(o0)\nrender(o0)", "channel"
    )
    assert bound_zero == 0
    assert math.copysign(1.0, bound_zero) > 0
    assert _param_of("search synth\nosc2d(oscType: 1 / 0).write(o0)\nrender(o0)", "oscType") == math.inf
    assert _param_of("search synth\nlet x = 1 / 0\nosc2d(oscType: x).write(o0)\nrender(o0)", "oscType") is None


def test_palette_parameters_pass_non_finite_numbers_through_and_json_clone_let_bound_ones():
    direct = _param_of("search synth, filter\nnoise().palette(index: 1 / 0).write(o0)\nrender(o0)", "index")
    assert direct == math.inf
    nan = _param_of("search synth, filter\nnoise().palette(index: 0 / 0).write(o0)\nrender(o0)", "index")
    assert math.isnan(nan)
    bound = _param_of("search synth, filter\nlet x = 1 / 0\nnoise().palette(index: x).write(o0)\nrender(o0)", "index")
    assert bound is None
    bound_zero = _param_of(
        "search synth, filter\nlet x = -0\nnoise().palette(index: x).write(o0)\nrender(o0)", "index"
    )
    assert bound_zero == 0
    assert math.copysign(1.0, bound_zero) > 0
    for value in ["1 / 0", "0 / 0"]:
        direct3d = _param_of(
            "search synth3d, filter3d, render\n"
            f"noise3d(seed: 1).palette3d(index: {value}).render3d().write(o0)\nrender(o0)",
            "index",
        )
        bound3d = _param_of(
            "search synth3d, filter3d, render\n"
            f"let x = {value}\nnoise3d(seed: 1).palette3d(index: x).render3d().write(o0)\nrender(o0)",
            "index",
        )
        assert direct3d is not None
        assert bound3d is None, f"palette3d: let x = {value}"


def test_palette_typed_classicnoisedeck_param_binds_json_cloned_none():
    value = _param_of(
        "search synth, classicNoisedeck\nlet x = 1 / 0\nfractal(palette: x).write(o0)\nrender(o0)", "palette"
    )
    assert value is None


def test_compiling_non_finite_boolean_and_member_arguments_emits_no_diagnostics(capsys):
    for source in [
        "search synth\nnoise(ridges: 1 / 0).write(o0)\nrender(o0)",
        "search synth\nlet x = 0 / 0\nnoise(ridges: x).write(o0)\nrender(o0)",
        "search synth, filter\ncurl(ridges: 1 / 0).write(o0)\nrender(o0)",
        "search synth, filter\nnoise().channel(channel: 1 / 0).write(o0)\nrender(o0)",
        "search synth, filter\nlet x = 1 / 0\nnoise().channel(channel: x).write(o0)\nrender(o0)",
        "search synth\nosc2d(oscType: 1 / 0).write(o0)\nrender(o0)",
        "search synth, filter\nnoise().palette(index: 1 / 0).write(o0)\nrender(o0)",
        "search synth3d, filter3d, render\nnoise3d(seed: 1).palette3d(index: 1 / 0).render3d().write(o0)\nrender(o0)",
    ]:
        compile_dsl(source, _meta()["effects"])
    assert capsys.readouterr().err == ""


def test_runtime_rendering_handles_non_finite_and_null_member_and_palette_values():
    for source in [
        "search synth\nnoise(ridges: 1 / 0).write(o0)\nrender(o0)",
        "search synth, filter\nnoise().channel(channel: 1 / 0).write(o0)\nrender(o0)",
        "search synth, filter\nlet x = 1 / 0\nnoise().channel(channel: x).write(o0)\nrender(o0)",
        "search synth\nosc2d(oscType: 1 / 0).write(o0)\nrender(o0)",
        "search synth, filter\nnoise().palette(index: 1 / 0).write(o0)\nrender(o0)",
        "search synth, filter\nlet x = 0 / 0\nnoise().palette(index: x).write(o0)\nrender(o0)",
        "search synth3d, filter3d, render\n"
        "noise3d(seed: 1, volumeSize: 4).palette3d(volumeSize: 4, index: 1 / 0).render3d().write(o0)\n"
        "render(o0)",
        "search synth3d, filter3d, render\n"
        "let x = 1 / 0\n"
        "noise3d(seed: 1, volumeSize: 4).palette3d(volumeSize: 4, index: x).render3d().write(o0)\n"
        "render(o0)",
    ]:
        surface = render_dsl(source, width=8, height=8, seed=1, time=0.25)
        assert surface.width == 8, source
        data = surface.data.ravel().tolist()
        assert all(value == value and -math.inf < value < math.inf for value in data), source
