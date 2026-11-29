"""Regression: string parameters enforce string type, declared choices, and
choice-key normalization, mirroring the pinned CPU authority
(src/effects/definition.js).
"""

import pytest

from noisemaker_cpu.renderer import _coerce, _meta, render_dsl, render_effect


def _text_params():
    return _meta()["effects"]["filter/text"]["params"]


def _bg():
    return render_effect("synth/solid", {"color": [0, 0, 0]}, width=4, height=4)


@pytest.mark.parametrize("param_name", ["font", "justify", "text", "style"])
@pytest.mark.parametrize("bad_value", [123, True, False, 3.14, ["sans-serif"], {"font": "Nunito"}])
def test_coerce_rejects_non_string_values(param_name, bad_value):
    spec = _text_params()[param_name]
    with pytest.raises(TypeError, match=rf'Parameter "{param_name}" must be a string'):
        _coerce(spec, bad_value, param_name)


@pytest.mark.parametrize(
    "bad_font",
    ["bogus", "", "font.Nunito", "sansSerif.", "font.bogus", "NUNITO"],
)
def test_coerce_rejects_invalid_font_choices(bad_font):
    spec = _text_params()["font"]
    with pytest.raises(
        TypeError,
        match=r'Parameter "font" must be one of nunito, sansSerif, serif, monospace, cursive, fantasy',
    ):
        _coerce(spec, bad_font, "font")


@pytest.mark.parametrize(
    "bad_justify",
    ["bogus", "", "Center", "justify.bogus", "center."],
)
def test_coerce_rejects_invalid_justify_choices(bad_justify):
    spec = _text_params()["justify"]
    with pytest.raises(
        TypeError,
        match=r'Parameter "justify" must be one of left, center, right',
    ):
        _coerce(spec, bad_justify, "justify")


@pytest.mark.parametrize(
    ("param_name", "raw", "expected"),
    [
        ("font", "sansSerif", "sans-serif"),
        ("font", "font.sansSerif", "sans-serif"),
        ("font", "a.b.sansSerif", "sans-serif"),
        ("font", "nunito", "Nunito"),
        ("font", "font.nunito", "Nunito"),
        ("font", "Nunito", "Nunito"),
        ("font", "sans-serif", "sans-serif"),
        ("font", None, "Nunito"),
        ("justify", "left", "left"),
        ("justify", "justify.left", "left"),
        ("justify", "justify.center", "center"),
        ("justify", "center", "center"),
        ("justify", None, "center"),
        ("text", "anything goes", "anything goes"),
        ("style", "italic bold", "italic bold"),
    ],
)
def test_coerce_normalizes_string_choices_and_preserves_freeform(param_name, raw, expected):
    spec = _text_params()[param_name]
    assert _coerce(spec, raw, param_name) == expected


def test_coerce_rejects_none_dropdown_group_heading_in_string_choices():
    spec = {"type": "string", "default": "a", "choices": {"Group:": None, "alpha": "a"}}
    assert _coerce(spec, "alpha", "mode") == "a"
    assert _coerce(spec, "mode.alpha", "mode") == "a"
    assert _coerce(spec, "a", "mode") == "a"
    with pytest.raises(TypeError, match=r'Parameter "mode" must be one of alpha'):
        _coerce(spec, "Group:", "mode")


@pytest.mark.parametrize(
    ("params", "pattern"),
    [
        ({"text": "hi", "font": "bogus"}, r'Parameter "font" must be one of'),
        ({"text": "hi", "font": "font.Nunito"}, r'Parameter "font" must be one of'),
        ({"text": "hi", "font": 123}, r'Parameter "font" must be a string'),
        ({"text": 123}, r'Parameter "text" must be a string'),
        ({"text": "hi", "justify": "bogus"}, r'Parameter "justify" must be one of'),
        ({"text": "hi", "justify": "Center"}, r'Parameter "justify" must be one of'),
    ],
)
def test_render_effect_rejects_invalid_string_parameters(params, pattern):
    bg = _bg()
    with pytest.raises(TypeError, match=pattern):
        render_effect("filter/text", params, inputs={"inputTex": bg, "textTex": bg}, width=4, height=4)


@pytest.mark.parametrize(
    "params",
    [
        {"text": "hi", "font": "sansSerif", "justify": "justify.left"},
        {"text": "hi", "font": "font.nunito", "justify": "center"},
        {"text": "free-form text", "style": "italic bold", "font": "sans-serif", "justify": "right"},
    ],
)
def test_render_effect_accepts_valid_string_parameters(params):
    bg = _bg()
    out = render_effect("filter/text", params, inputs={"inputTex": bg, "textTex": bg}, width=4, height=4)
    assert out.width == 4 and out.height == 4


@pytest.mark.parametrize(
    ("dsl_line", "pattern"),
    [
        ('solid().text(text: "hi", justify: "bogus").write(o0)', r'Parameter "justify" must be one of'),
        ('solid().text(text: "hi", font: "bogus").write(o0)', r'Parameter "font" must be one of'),
        ('solid().text(text: "hi", font: font.bogus).write(o0)', r'Parameter "font" must be one of'),
        ('solid().text(text: "hi", font: 123).write(o0)', r'Parameter "font" must be a string'),
    ],
)
def test_render_dsl_rejects_invalid_string_parameters(dsl_line, pattern):
    bg = _bg()
    source = f"search synth, filter\n{dsl_line}\nrender(o0)\n"
    with pytest.raises(TypeError, match=pattern):
        render_dsl(source, width=4, height=4, external_textures={"textTex": bg})


@pytest.mark.parametrize(
    "dsl_line",
    [
        'solid().text(text: "hi", font: "sansSerif", justify: "center").write(o0)',
        'solid().text(text: "hi", font: font.sansSerif, justify: justify.left).write(o0)',
        'solid().text(text: "hi", font: "Nunito", justify: "right").write(o0)',
    ],
)
def test_render_dsl_accepts_valid_string_choices(dsl_line):
    bg = _bg()
    source = f"search synth, filter\n{dsl_line}\nrender(o0)\n"
    out = render_dsl(source, width=4, height=4, external_textures={"textTex": bg})
    assert out.width == 4 and out.height == 4
