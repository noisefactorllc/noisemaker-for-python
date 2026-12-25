import re

import pytest

from noisemaker_cpu.dsl import DslError
from noisemaker_cpu.renderer import ParameterRangeError, _coerce, _meta, render_dsl, render_effect


@pytest.mark.parametrize("value", ["not_a_noise_type", "noise.not_a_noise_type"])
def test_render_effect_rejects_unknown_integer_choice(value):
    choices = _meta()["effects"]["synth/noise"]["params"]["type"]["choices"]
    message = f'Parameter "type" must be one of {", ".join(choices)}'
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        render_effect("synth/noise", {"type": value}, width=2, height=2)


@pytest.mark.parametrize(
    ("value", "exc_type", "pattern"),
    [
        ("not_a_noise_type", ValueError, 'Parameter "type" must be one of'),
        ("noise.not_a_noise_type", DslError, "Cannot resolve enum value for 'type': 'noise.not_a_noise_type'"),
        ('"not_a_noise_type"', DslError, "String literal not allowed for numeric parameter 'type'"),
    ],
)
def test_render_dsl_rejects_unknown_integer_choice(value, exc_type, pattern):
    program = f"search synth\nnoise(type: {value}).write(o0)\nrender(o0)"
    with pytest.raises(exc_type, match=pattern):
        render_dsl(program, width=2, height=2)


@pytest.mark.parametrize("entrypoint", ["effect", "dsl"])
def test_render_rejects_unknown_member_choice(entrypoint):
    with pytest.raises(ValueError, match='Parameter "index" must be one of none, seventiesShirt'):
        if entrypoint == "effect":
            render_effect("filter/palette", {"index": "palette.not_a_palette"}, width=2, height=2)
        else:
            render_dsl(
                "search synth, filter\nsolid().palette(index: palette.not_a_palette).write(o0)\nrender(o0)",
                width=2,
                height=2,
            )


@pytest.mark.parametrize("entrypoint", ["effect", "dsl"])
def test_render_rejects_choice_group_heading_with_valid_choice_names(entrypoint):
    spec = _meta()["effects"]["classicNoisedeck/effects"]["params"]["flip"]
    choices = ", ".join(key for key, value in spec["choices"].items() if value is not None)
    message = f'Parameter "flip" must be one of {choices}'
    if entrypoint == "effect":
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            render_effect("classicNoisedeck/effects", {"flip": "Flip:"}, width=2, height=2)
    else:
        with pytest.raises(DslError, match="String literal not allowed for numeric parameter 'flip'"):
            render_dsl(
                'search synth, classicNoisedeck\nsolid().effects(flip: "Flip:").write(o0)\nrender(o0)',
                width=2,
                height=2,
            )


@pytest.mark.parametrize("kind", ["int", "enum", "member"])
@pytest.mark.parametrize("value", ["missing", "group", "mode.group"])
def test_numeric_choice_contract_rejects_unknown_names_and_group_headings(kind, value):
    spec = {"type": kind, "choices": {"group": None, "first": 0, "second": 2}}
    with pytest.raises(ValueError, match=r'^Parameter "mode" must be one of first, second$'):
        _coerce(spec, value, "mode")


@pytest.mark.parametrize("kind", ["int", "enum", "member"])
@pytest.mark.parametrize(("value", "expected"), [("first", 0), ("mode.second", 2), ("2", 2), (2, 2)])
def test_numeric_choice_contract_preserves_valid_names_and_numeric_values(kind, value, expected):
    spec = {"type": kind, "choices": {"group": None, "first": 0, "second": 2}}
    assert _coerce(spec, value, "mode") == expected


def test_int_choice_numeric_string_preserves_discrete_int_coercion():
    spec = {"type": "int", "choices": {"group": None, "first": 0, "second": 3}}
    assert _coerce(spec, "2.5", "mode") == 3
    assert _coerce(spec, "-2.5", "mode") == -2
    with pytest.raises(ParameterRangeError, match=r"2\^24"):
        _coerce(spec, "16777216", "mode")


@pytest.mark.parametrize("choices", [None, {}])
def test_member_without_inline_choices_preserves_bundle_default_fallback(choices):
    spec = {"type": "member", "default": "palette.brushedMetal"}
    if choices is not None:
        spec["choices"] = choices
    assert _coerce(spec, None, "index") == 0
    assert _coerce(spec, "palette.brushedMetal", "index") == 0


@pytest.mark.parametrize("value", ["simplex", "noise.simplex"])
def test_valid_choice_renders_match_numeric_value(value):
    expected = render_effect("synth/noise", {"type": 10}, width=2, height=2).to_rgba8()
    assert render_effect("synth/noise", {"type": value}, width=2, height=2).to_rgba8() == expected


@pytest.mark.parametrize("value", ["simplex", "synth.noise.type.simplex"])
def test_valid_dsl_choice_renders_match_numeric_value(value):
    expected = render_effect("synth/noise", {"type": 10}, width=2, height=2).to_rgba8()
    assert render_dsl(
        f"search synth\nnoise(type: {value}).write(o0)\nrender(o0)", width=2, height=2
    ).to_rgba8() == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("sine", 0),
        ("oscType.sine", 0),
        ("linear", 1),
        ("oscType.linear", 1),
        ("sawtooth", 2),
        ("oscType.sawtooth", 2),
        ("sawtoothInv", 3),
        ("oscType.sawtoothInv", 3),
        ("square", 4),
        ("oscType.square", 4),
        ("noise1d", 5),
        ("oscType.noise1d", 5),
        ("noise2d", 6),
        ("oscType.noise2d", 6),
    ],
)
def test_coerce_resolves_osc2d_member_enum_without_inline_choices(name, expected):
    spec = _meta()["effects"]["synth/osc2d"]["params"]["oscType"]
    assert _coerce(spec, name, "oscType") == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("r", 0),
        ("channel.r", 0),
        ("g", 1),
        ("channel.g", 1),
        ("b", 2),
        ("channel.b", 2),
        ("a", 3),
        ("channel.a", 3),
    ],
)
def test_coerce_resolves_channel_member_enum_without_inline_choices(name, expected):
    spec = _meta()["effects"]["filter/channel"]["params"]["channel"]
    assert _coerce(spec, name, "channel") == expected


def test_coerce_resolves_shared_enum_member_default_when_enum_is_declared():
    spec = {"type": "member", "enum": "palette", "default": "palette.brushedMetal"}
    assert _coerce(spec, None, "index") == 7
    assert _coerce(spec, "heatmap", "index") == 19
    assert _coerce(spec, "palette.heatmap", "index") == 19


@pytest.mark.parametrize("osc_arg", ["sawtooth", "oscType.sawtooth"])
def test_osc2d_member_enum_renders_sawtooth_distinct_from_sine(osc_arg):
    sine_px = render_dsl("search synth\nosc2d(oscType: sine).write(o0)\nrender(o0)", width=8, height=8).to_rgba8()
    saw_numeric = render_dsl("search synth\nosc2d(oscType: 2).write(o0)\nrender(o0)", width=8, height=8).to_rgba8()
    saw_dsl = render_dsl(f"search synth\nosc2d(oscType: {osc_arg}).write(o0)\nrender(o0)", width=8, height=8).to_rgba8()
    saw_direct = render_effect("synth/osc2d", {"oscType": osc_arg}, width=8, height=8).to_rgba8()
    assert saw_numeric != sine_px
    assert saw_dsl == saw_numeric
    assert saw_direct == saw_numeric


@pytest.mark.parametrize("chan_arg", ["b", "channel.b"])
def test_channel_member_enum_renders_blue_channel(chan_arg):
    # Input #1040c0 has R=16, G=64, B=192; selecting channel b must render [192, 192, 192, 255].
    expected = render_dsl(
        "search synth, filter\nsolid(color: #1040c0).channel(channel: 2).write(o0)\nrender(o0)",
        width=4,
        height=4,
    ).to_rgba8()
    actual_dsl = render_dsl(
        f"search synth, filter\nsolid(color: #1040c0).channel(channel: {chan_arg}).write(o0)\nrender(o0)",
        width=4,
        height=4,
    ).to_rgba8()
    assert list(actual_dsl[:4]) == [192, 192, 192, 255]
    assert actual_dsl == expected


@pytest.mark.parametrize(
    ("effect_id", "param_name", "dsl_call", "bad_value", "valid_prefix"),
    [
        (
            "synth/osc2d",
            "oscType",
            "search synth\nosc2d(oscType: {v}).write(o0)\nrender(o0)",
            "not_an_osc",
            "sine, linear, sawtooth",
        ),
        (
            "synth/osc2d",
            "oscType",
            "search synth\nosc2d(oscType: {v}).write(o0)\nrender(o0)",
            "oscType.not_an_osc",
            "sine, linear, sawtooth",
        ),
        (
            "filter/channel",
            "channel",
            "search synth, filter\nsolid().channel(channel: {v}).write(o0)\nrender(o0)",
            "not_a_channel",
            "r, g, b, a",
        ),
        (
            "filter/channel",
            "channel",
            "search synth, filter\nsolid().channel(channel: {v}).write(o0)\nrender(o0)",
            "channel.not_a_channel",
            "r, g, b, a",
        ),
    ],
)
@pytest.mark.parametrize("entrypoint", ["effect", "dsl"])
def test_member_enum_without_inline_choices_rejects_unknown_names(
    effect_id, param_name, dsl_call, bad_value, valid_prefix, entrypoint
):
    pattern = f'Parameter "{param_name}" must be one of {re.escape(valid_prefix)}'
    with pytest.raises(ValueError, match=pattern):
        if entrypoint == "effect":
            render_effect(effect_id, {param_name: bad_value}, width=2, height=2)
        else:
            render_dsl(dsl_call.format(v=bad_value), width=2, height=2)
