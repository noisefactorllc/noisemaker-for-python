import pytest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl


def _effects():
    return _meta()["effects"]


@pytest.mark.parametrize(
    ("name", "source", "check_effect", "check_param", "expected_value"),
    [
        (
            "let_shadows_noise",
            "search synth\nlet noise = 5\nnoise(scaleX: noise).write(o0)\nrender(o0)\n",
            "synth/noise",
            "scaleX",
            5,
        ),
        (
            "let_shadows_invert",
            "search synth, filter\nlet invert = 2\nnoise(scaleX: invert).invert().write(o0)\nrender(o0)\n",
            "synth/noise",
            "scaleX",
            2,
        ),
        (
            "let_shadows_solid",
            "search synth\nlet solid = #ff0000\nsolid(color: solid).write(o0)\nrender(o0)\n",
            "synth/solid",
            "color",
            [1.0, 0.0, 0.0],
        ),
        (
            "let_shadows_reassigned",
            "search synth\nlet noise = noise(scaleX: 2)\nlet noise = 5\nnoise(scaleX: noise).write(o0)\nrender(o0)\n",
            "synth/noise",
            "scaleX",
            5,
        ),
        (
            "let_shadows_from",
            "search synth\nlet noise = 5\nfrom(synth, noise(scaleX: noise)).write(o0)\nrender(o0)\n",
            "synth/noise",
            "scaleX",
            5,
        ),
        (
            "let_shadows_partial_over_value",
            "search synth\nlet noise = 5\nlet p = noise(scaleX: noise)\np().write(o0)\nrender(o0)\n",
            "synth/noise",
            "scaleX",
            5,
        ),
    ],
)
def test_value_let_binding_does_not_shadow_effect_calls(
    name, source, check_effect, check_param, expected_value
):
    plan = compile_dsl(source, _effects())
    effect_steps = [
        step for step in plan["chains"][0]["steps"] if step["kind"] == "effect"
    ]
    matching = [step for step in effect_steps if step["effect_id"] == check_effect]
    assert matching, name
    assert matching[0]["params"][check_param] == expected_value, name


def test_value_let_binding_does_not_shadow_inline_chain_or_subchain_calls():
    inline_src = (
        "search synth, mixer\n"
        "let solid = #ff0000\n"
        "noise().blendMode(tex: solid(color: solid)).write(o0)\n"
        "render(o0)\n"
    )
    inline_plan = compile_dsl(inline_src, _effects())
    blend_step = inline_plan["chains"][0]["steps"][1]
    assert blend_step["effect_id"] == "mixer/blendMode"
    inline_steps = blend_step["inlineChains"][0]["chain"]["steps"]
    assert inline_steps[0]["effect_id"] == "synth/solid"
    assert inline_steps[0]["params"]["color"] == [1.0, 0.0, 0.0]

    subchain_src = (
        'search synth, filter\n'
        'let invert = 2\n'
        'noise(scaleX: invert).subchain("s") { .invert() }.write(o0)\n'
        'render(o0)\n'
    )
    subchain_plan = compile_dsl(subchain_src, _effects())
    steps = subchain_plan["chains"][0]["steps"]
    assert steps[0]["effect_id"] == "synth/noise"
    assert steps[0]["params"]["scaleX"] == 2
    assert steps[1]["effect_id"] == "filter/invert"


def test_value_let_binding_does_not_shadow_builtin_io_calls():
    read_src = (
        "search synth, filter\n"
        "let read = 5\n"
        "noise(scaleX: read).write(o0)\n"
        "read(o0).invert().write(o1)\n"
        "render(o1)\n"
    )
    read_plan = compile_dsl(read_src, _effects())
    assert read_plan["chains"][0]["steps"][0]["params"]["scaleX"] == 5
    assert read_plan["chains"][1]["steps"][0]["kind"] == "read"
    assert read_plan["chains"][1]["steps"][0]["surface"] == "o0"
    assert read_plan["chains"][1]["steps"][1]["effect_id"] == "filter/invert"

    write_src = (
        "search synth\n"
        "let write = 7\n"
        "noise(scaleX: write).write(o0)\n"
        "render(o0)\n"
    )
    write_plan = compile_dsl(write_src, _effects())
    assert write_plan["chains"][0]["steps"][0]["params"]["scaleX"] == 7
    assert write_plan["chains"][0]["steps"][1]["kind"] == "write"

    vol_src = (
        "search synth3d, render\n"
        "let read3d = 4\n"
        "let write3d = 4\n"
        "noise3d(volumeSize: write3d).write3d(vol0, geo0)\n"
        "read3d(vol0, geo0).render3d().write(o0)\n"
        "render(o0)\n"
    )
    vol_plan = compile_dsl(vol_src, _effects())
    assert vol_plan["chains"][0]["steps"][1]["kind"] == "write3d"
    assert vol_plan["chains"][1]["steps"][0]["kind"] == "read3d"


def test_callable_partials_aliases_and_unknown_value_calls_keep_existing_behavior():
    partial_src = (
        "search synth\n"
        "let base = solid(color: #00ff00)\n"
        "let alias_solid = solid\n"
        "base().write(o0)\n"
        "alias_solid(color: #0000ff).write(o1)\n"
        "render(o1)\n"
    )
    plan = compile_dsl(partial_src, _effects())
    assert plan["chains"][0]["steps"][0]["params"]["color"] == [0.0, 1.0, 0.0]
    assert plan["chains"][1]["steps"][0]["params"]["color"] == [0.0, 0.0, 1.0]

    with pytest.raises(DslError, match='Binding "foo" is not callable'):
        compile_dsl("search synth\nlet foo = 5\nfoo().write(o0)\nrender(o0)\n", _effects())

    with pytest.raises(DslError, match='Binding "f" is not callable'):
        compile_dsl(
            "search synth\nlet noise = 5\nlet f = noise\nf().write(o0)\nrender(o0)\n",
            _effects(),
        )


def test_value_shadowed_effect_and_read_render_identically():
    shadowed = (
        "search synth, filter\n"
        "let solid = #3366aa\n"
        "let read = 1\n"
        "solid(color: solid).write(o0)\n"
        "read(o0).invert().write(o1)\n"
        "render(o1)\n"
    )
    direct = (
        "search synth, filter\n"
        "solid(color: #3366aa).write(o0)\n"
        "read(o0).invert().write(o1)\n"
        "render(o1)\n"
    )
    assert (
        render_dsl(shadowed, width=4, height=4, time=0.25).to_rgba8()
        == render_dsl(direct, width=4, height=4, time=0.25).to_rgba8()
    )


@pytest.mark.parametrize("binding_expr", ["5", "true", "#3366aa"])
def test_value_shadowing_palette_preserves_member_default_fallback(binding_expr):
    shadowed = (
        "search synth, filter\n"
        f"let palette = {binding_expr}\n"
        "solid(color: #3366aa).palette().write(o0)\n"
        "render(o0)\n"
    )
    explicit_zero = (
        "search synth, filter\n"
        "solid(color: #3366aa).palette(index: 0).write(o0)\n"
        "render(o0)\n"
    )
    unbound = (
        "search synth, filter\n"
        "solid(color: #3366aa).palette().write(o0)\n"
        "render(o0)\n"
    )
    plan = compile_dsl(shadowed, _effects())
    palette_step = plan["chains"][0]["steps"][1]
    assert palette_step["effect_id"] == "filter/palette"
    assert palette_step["params"]["index"] == 0

    shadowed_rgba = render_dsl(shadowed, width=4, height=4, time=0.25).to_rgba8()
    explicit_zero_rgba = render_dsl(explicit_zero, width=4, height=4, time=0.25).to_rgba8()
    unbound_rgba = render_dsl(unbound, width=4, height=4, time=0.25).to_rgba8()
    assert shadowed_rgba == explicit_zero_rgba
    assert shadowed_rgba != unbound_rgba


def test_member_enum_root_shadowing_matches_authority():
    # Explicit numeric or bound variable argument still passes through.
    num_plan = compile_dsl(
        "search synth, filter\nlet palette = 5\nsolid(color: #3366aa).palette(index: 3).write(o0)\nrender(o0)\n",
        _effects(),
    )
    assert num_plan["chains"][0]["steps"][1]["params"]["index"] == 3

    var_plan = compile_dsl(
        "search synth, filter\nlet palette = 5\nsolid(color: #3366aa).palette(index: palette).write(o0)\nrender(o0)\n",
        _effects(),
    )
    assert var_plan["chains"][0]["steps"][1]["params"]["index"] == 5

    # Explicit dotted or bare enum names fall back to 0 when the enum root is shadowed.
    for expr in ("palette.rainbow", "rainbow"):
        plan = compile_dsl(
            "search synth, filter\n"
            "let palette = 5\n"
            f"solid(color: #3366aa).palette(index: {expr}).write(o0)\n"
            "render(o0)\n",
            _effects(),
        )
        assert plan["chains"][0]["steps"][1]["params"]["index"] == 0, expr

    # Other member-default effects (palette3d, channel, osc2d) follow the same rule.
    p3d_plan = compile_dsl(
        "search synth3d, filter3d, render\n"
        "let palette = 5\n"
        "noise3d().palette3d().write3d(vol0, geo0)\n"
        "read3d(vol0, geo0).render3d().write(o0)\n"
        "render(o0)\n",
        _effects(),
    )
    assert p3d_plan["chains"][0]["steps"][1]["params"]["index"] == 0

    for suffix in ("", "channel: channel.g", "channel: g"):
        plan = compile_dsl(
            f"search synth, filter\nlet channel = 5\nsolid(color: #3366aa).channel({suffix}).write(o0)\nrender(o0)\n",
            _effects(),
        )
        assert plan["chains"][0]["steps"][1]["params"]["channel"] == 0, suffix

    for suffix in ("", "oscType: oscType.square", "oscType: square"):
        plan = compile_dsl(
            f"search synth\nlet oscType = 5\nosc2d({suffix}).write(o0)\nrender(o0)\n",
            _effects(),
        )
        assert plan["chains"][0]["steps"][0]["params"]["oscType"] == 0, suffix
