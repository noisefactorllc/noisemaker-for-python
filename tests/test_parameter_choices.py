import re

import numpy as np
import pytest

from noisemaker_cpu.renderer import ParameterRangeError, _coerce, _meta, render_dsl, render_effect


@pytest.mark.parametrize("value", ["not_a_noise_type", "noise.not_a_noise_type"])
def test_render_effect_rejects_unknown_integer_choice(value):
    choices = _meta()["effects"]["synth/noise"]["params"]["type"]["choices"]
    message = f'Parameter "type" must be one of {", ".join(choices)}'
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        render_effect("synth/noise", {"type": value}, width=2, height=2)


@pytest.mark.parametrize("value", ["not_a_noise_type", "noise.not_a_noise_type", '"not_a_noise_type"'])
def test_render_dsl_rejects_unknown_integer_choice(value):
    program = f"search synth\nnoise(type: {value}).write(o0)\nrender(o0)"
    with pytest.raises(ValueError, match='Parameter "type" must be one of'):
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
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        if entrypoint == "effect":
            render_effect("classicNoisedeck/effects", {"flip": "Flip:"}, width=2, height=2)
        else:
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
@pytest.mark.parametrize("value", ["inf", "nan"])
def test_numeric_choice_contract_rejects_non_finite_numeric_strings(kind, value):
    spec = {"type": kind, "choices": {"group": None, "first": 0, "second": 2}}
    with pytest.raises(ValueError, match=r'^Parameter "mode" must be one of first, second$'):
        _coerce(spec, value, "mode")


@pytest.mark.parametrize("kind", ["int", "enum", "member"])
@pytest.mark.parametrize(("value", "expected"), [("first", 0), ("mode.second", 2), ("2", 2), (2, 2)])
def test_numeric_choice_contract_preserves_valid_names_and_numeric_values(kind, value, expected):
    spec = {"type": kind, "choices": {"group": None, "first": 0, "second": 2}}
    assert _coerce(spec, value, "mode") == expected


@pytest.mark.parametrize("value", [None, float("inf"), float("-inf"), float("nan")])
def test_int_rejects_null_and_non_finite_numbers(value):
    spec = {"type": "int", "choices": {"first": 0, "second": 2}}
    with pytest.raises(TypeError, match='Parameter "mode" must be an integer'):
        _coerce(spec, value, "mode", explicit_null=True)


def test_enum_rejects_null_number_and_passes_non_finite_numbers_through():
    spec = {"type": "enum", "choices": {"first": 0, "second": 2}}
    with pytest.raises(TypeError, match='Parameter "mode" must be an enum value'):
        _coerce(spec, None, "mode", explicit_null=True)
    assert _coerce(spec, float("inf"), "mode", explicit_null=True) == float("inf")


@pytest.mark.parametrize("value", [None, float("inf")])
def test_direct_api_rejects_null_and_non_finite_member_arguments(value):
    with pytest.raises(TypeError, match='Parameter "channel" must be an enum value'):
        render_effect("filter/channel", {"channel": value}, width=2, height=2)


@pytest.mark.parametrize("value", [2, float("inf")])
def test_direct_api_rejects_numeric_boolean_arguments(value):
    with pytest.raises(TypeError, match='Parameter "ridges" must be boolean'):
        render_effect("synth/noise", {"ridges": value}, width=2, height=2)


@pytest.mark.parametrize("value", [None, float("inf")])
def test_direct_api_rejects_null_and_non_finite_palette_arguments(value):
    with pytest.raises(TypeError, match='Parameter "palette" must be an enum value'):
        render_effect("classicNoisedeck/fractal", {"palette": value}, width=2, height=2)


def test_classic_palette_expansion_rejects_non_integer_indices():
    """expandPalette returns null for a non-integer index, so the preset lookup
    keeps the declared palette uniforms instead of reading an entry."""
    settings = {"width": 4, "height": 4, "seed": 1, "time": 0.25}
    baseline = render_effect("classicNoisedeck/fractal", {"palette": 0}, **settings)
    for value in (1.5, "foo", "1", [1], True):
        out = render_effect("classicNoisedeck/fractal", {"palette": value}, **settings)
        assert np.array_equal(out.data, baseline.data), repr(value)
    preset = render_effect("classicNoisedeck/fractal", {"palette": 5}, **settings)
    assert not np.array_equal(preset.data, baseline.data)


@pytest.mark.parametrize("value", [None, float("inf")])
def test_direct_api_rejects_null_and_non_finite_int_arguments(value):
    spec = {"type": "int", "choices": {"first": 0, "second": 2}}
    with pytest.raises(TypeError, match='Parameter "mode" must be an integer'):
        _coerce(spec, value, "mode", explicit_null=True)


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_float_parameters_reject_non_finite_values(value):
    spec = {"type": "float", "min": 0, "max": 10}
    with pytest.raises(TypeError, match='Parameter "level" must be a finite number'):
        _coerce(spec, value, "level")
    with pytest.raises(TypeError, match='Parameter "brightness" must be a finite number'):
        render_effect("filter/adjust", {"brightness": value}, width=2, height=2)
    assert render_effect("filter/adjust", {"brightness": 2}, width=2, height=2).width == 2


@pytest.mark.parametrize("value", ["inf", "-inf", "nan", "1e999"])
def test_float_parameters_reject_non_finite_numeric_strings(value):
    spec = {"type": "float", "min": 1, "max": 100}
    with pytest.raises(TypeError, match='Parameter "scaleX" must be a finite number'):
        _coerce(spec, value, "scaleX")
    with pytest.raises(TypeError, match='Parameter "brightness" must be a finite number'):
        render_effect("filter/adjust", {"brightness": value}, width=2, height=2)


def test_float_parameters_keep_finite_coercion_and_range_validation():
    spec = {"type": "float", "min": 0, "max": 10}
    assert _coerce(spec, 2, "level") == 2
    assert _coerce(spec, "2.5", "level") == 2.5
    assert _coerce({"type": "float", "default": 1.5}, None, "level") == 1.5
    with pytest.raises(ParameterRangeError, match='Parameter "level" must be at most 10'):
        _coerce(spec, 12, "level")


def test_int_parameters_keep_rejecting_non_finite_number_arguments():
    with pytest.raises(TypeError, match='Parameter "speed" must be an integer'):
        render_effect("synth/noise", {"speed": float("inf")})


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
    assert render_dsl(
        f"search synth\nnoise(type: {value}).write(o0)\nrender(o0)", width=2, height=2
    ).to_rgba8() == expected
