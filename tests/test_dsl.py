"""Unit tests for the Polymorphic DSL front-end and graph evaluator (no oracle).

These exercise tokenize -> parse -> compile -> render_dsl end to end, plus the
diagnostic errors, mirroring noisemaker-cpu test/dsl.test.js against the real
catalog bundle.
"""

import numpy as np
import pytest

from noisemaker_cpu.dsl import compiler, DslError, compile_dsl, parse_dsl, tokenize_dsl
from noisemaker_cpu.renderer import _meta, ParameterRangeError, render_dsl, render_effect


def _effects():
    return _meta()["effects"]


def _rgba8(surface):
    return np.frombuffer(surface.to_rgba8(), dtype=np.uint8)


def test_tokenize_classifies_lexemes():
    types = [t["type"] for t in tokenize_dsl("search synth\nnoise(scaleX: 8).write(o0)")]
    assert "keyword" in types  # search
    assert "surface" in types  # o0
    assert types[-1] == "eof"
    color = tokenize_dsl("#3af")[0]
    assert color["type"] == "color" and color["lexeme"] == "#3af"


def test_parse_program_shape():
    ast = parse_dsl("search synth, filter\nsolid(color: #336699).invert().write(o0)\nrender(o0)")
    assert ast["search"] == ["synth", "filter"]
    assert len(ast["chains"]) == 1
    assert [call["name"] for call in ast["chains"][0]["calls"]] == ["solid", "invert", "write"]
    assert ast["render"]["name"] == "o0"


def test_parse_render_namespace_in_search_directive():
    ast = parse_dsl("search synth, render\nsolid().write(o0)\nrender(o0)")

    assert ast["search"] == ["synth", "render"]


def test_compile_resolves_effect_and_splits_surface_params():
    plan = compile_dsl("search synth, mixer\nnoise().cellSplit(tex: o1).write(o0)\nrender(o0)", _effects())
    effect_step = plan["chains"][0]["steps"][1]
    assert effect_step["effect_id"] == "mixer/cellSplit"
    assert effect_step["surfaces"]["blendTex"] == ("surface", "o1")


def test_compile_render_surface_defaults_to_last_write():
    plan = compile_dsl("search synth\nsolid().write(o3)", _effects())
    assert plan["render_surface"] == "o3"


def test_render_solid_exact_color():
    surface = render_dsl("search synth\nsolid(color: #336699).write(o0)\nrender(o0)", width=4, height=4)
    assert list(_rgba8(surface)[:4]) == [0x33, 0x66, 0x99, 0xFF]


def test_render_generator_filter_chain_runs():
    surface = render_dsl(
        "search synth, filter\nnoise(seed: 3, scaleX: 8, scaleY: 8).vignette().write(o0)\nrender(o0)",
        width=8,
        height=8,
        seed=3,
    )
    assert (surface.width, surface.height) == (8, 8)


def test_mashup_inherits_the_chain_image_only_when_inline():
    def render(chain):
        return _rgba8(render_dsl(f"search synth, mixer\n{chain}.write(o0)\nrender(o0)", width=32, height=32, seed=7))

    noise = render("noise()")
    assert noise.any()
    np.testing.assert_array_equal(render("noise().mashup()"), noise)
    assert not render("mashup()").any()


@pytest.mark.parametrize(("effect", "first", "second"), [
    ("mashup", "baseTex", "layer0Tex"),
    ("remap", "zone0Tex", "zone1Tex"),
])
def test_inline_starter_keeps_authored_surface_and_binds_next_input(effect, first, second):
    plan = compile_dsl(
        f"search synth, mixer\nnoise().write(o1)\nnoise().{effect}({first}: read(o1)).write(o0)\nrender(o0)",
        _effects(),
    )
    step = plan["chains"][1]["steps"][1]
    assert step["inline_starter"] is True
    assert step["surfaces"][first] == ("surface", "o1")
    assert step["surfaces"][second] == "@current"


def test_mixer_starter_uses_pass_routes_and_honors_explicit_flags():
    def inline(route, **overrides):
        spec = {**_effects()["mixer/mashup"], "passes": {"draw": {"inputs": {"source": route}}}, **overrides}
        effects = {**_effects(), "mixer/mashup": spec}
        step = compile_dsl("search synth, mixer\nnoise().mashup().write(o0)", effects)["chains"][0]["steps"][1]
        return step.get("inline_starter", False)

    assert inline("baseTex")
    assert inline("global_local", textures={"global_local": {}})
    assert not inline("global_external")
    for route in ("inputTex", "inputTex3d", "inputGeo", "inputXyz", "inputVel", "inputRgba", "src", "o0", "o7"):
        assert not inline(route)
    assert not inline("baseTex", starter=False)
    assert inline("inputTex", starter=True)


@pytest.mark.parametrize(("effect", "starter"), [("mashup", True), ("shapes3d", True), ("meshLoader", False)])
def test_inline_starter_matches_catalog_and_shaders_directive(effect, starter):
    effects = _effects()
    search = "search synth, mixer, classicNoisedeck, render\n"
    body = f"noise().{effect}().write(o0)\nrender(o0)"
    step = compile_dsl(search + body, effects)["chains"][0]["steps"][1]
    assert step.get("inline_starter", False) is starter
    options = {"legacy_shaders_provider": {"1": {"resolved_version": "1.5.48", "effects": effects}}}
    if starter:
        with pytest.raises(DslError, match="must begin a chain"):
            compile_dsl(search + "shaders 1\n" + body, effects, options)
    else:
        compile_dsl(search + "shaders 1\n" + body, effects, options)


def test_render_let_value_and_partial_bindings():
    program = (
        "search synth, filter\n"
        "let amt = 3\n"
        "let base = noise(scaleX: 7, scaleY: 7)\n"
        "base(seed: 11).posterize(levels: amt).write(o0)\n"
        "render(o0)\n"
    )
    surface = render_dsl(program, width=8, height=8, seed=1)
    assert (surface.width, surface.height) == (8, 8)


def test_render_cross_chain_read_into_mixer():
    program = (
        "search synth, mixer\n"
        "solid(color: #f80).write(o0)\n"
        "noise(seed: 2).cellSplit(tex: read(o0)).write(o1)\n"
        "render(o1)\n"
    )
    surface = render_dsl(program, width=8, height=8, seed=2)
    assert (surface.width, surface.height) == (8, 8)


def test_arithmetic_and_array_values_render():
    surface = render_dsl("search synth\nsolid(color: [0.2, 0.4, 0.6]).write(o0)\nrender(o0)", width=2, height=2)
    assert list(_rgba8(surface)[:3]) == [51, 102, 153]  # 0.2/0.4/0.6 * 255
    # arithmetic in a scalar param compiles and renders
    render_dsl("search synth\nnoise(scaleX: 4 * 2, scaleY: 16 / 2, seed: 3).write(o0)\nrender(o0)", width=4, height=4)


def test_missing_search_directive():
    with pytest.raises(DslError, match="Missing required search directive"):
        compile_dsl("solid().write(o0)\nrender(o0)", _effects())


def test_unknown_effect():
    with pytest.raises(DslError, match='Unknown effect "wat" in search namespaces synth'):
        compile_dsl("search synth\nwat().write(o0)\nrender(o0)", _effects())


def test_unknown_parameter_lists_accepted():
    with pytest.raises(DslError, match='Unknown parameter "bogus" for synth/noise'):
        compile_dsl("search synth\nnoise(bogus: 1).write(o0)\nrender(o0)", _effects())


def test_generator_chain_must_end_with_write():
    with pytest.raises(DslError, match="Generator chain must end with write"):
        compile_dsl("search synth\nnoise()\nrender(o0)", _effects())


def test_cannot_mix_positional_and_named_arguments():
    with pytest.raises(DslError, match="Cannot mix positional and named arguments"):
        parse_dsl("search synth\nnoise(4, seed: 2).write(o0)")


def test_surface_reference_out_of_range():
    with pytest.raises(DslError, match="Surface reference must be o0 through o7"):
        parse_dsl("search synth\nnoise().write(o9)")


def test_read_unwritten_surface_raises():
    with pytest.raises(ValueError, match="Surface o5 has not been written"):
        render_dsl("search synth, filter\nread(o5).invert().write(o0)\nrender(o0)", width=4, height=4)


def test_truncated_exponent_splits_and_is_a_located_dsl_error():
    # An exponent is never part of the literal, so `1e` is the number `1` plus the
    # identifier `e`; the malformed statement is reported by the parser as a
    # located DslError rather than a bare ValueError escaping from float().
    assert [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl("noise(scaleX: 1e)")
            if tok["type"] != "eof"] == [
        ("identifier", "noise"), ("punctuation", "("), ("identifier", "scaleX"),
        ("punctuation", ":"), ("number", "1"), ("identifier", "e"), ("punctuation", ")")]
    with pytest.raises(DslError, match="Expected"):
        parse_dsl("search synth\nnoise(scaleX: 1e).write(o0)\nrender(o0)")


def test_render_effect_samples_pooled_inputs_nearest():
    # The JS oracle binds ONLY the declared externalTexture as 'linear'; every pooled
    # surface stays 'nearest'. Forcing pooled inputs to linear diverges from node for
    # warp effects that sample at fractional coordinates. A regression here would
    # silently reintroduce that (identity/solid sampling can't detect it).
    src = render_effect("synth/noise", {"seed": 3, "ridges": True}, width=8, height=8, seed=3)
    render_effect("filter/octaveWarp", {}, {"inputTex": src}, width=8, height=8, seed=3)
    assert src.filter == "nearest"


def test_render_effect_binds_external_texture_linear():
    # filter/text declares externalTexture=textTex: that sampler must be 'linear',
    # while the pooled inputTex stays 'nearest' — mirroring JS buildBindings.
    assert _meta()["effects"]["filter/text"].get("externalTexture") == "textTex"
    src = render_effect("synth/noise", {"seed": 1}, width=8, height=8, seed=1)
    tex = render_effect("synth/noise", {"seed": 2}, width=8, height=8, seed=2)
    render_effect("filter/text", {}, {"inputTex": src, "textTex": tex}, width=8, height=8, seed=1)
    assert tex.filter == "linear"
    assert src.filter == "nearest"


def _typed_effects():
    effects = {
        "synth3d/volumeSeed": {
            "kind": "generator",
            "domain": "volume-generator",
            "params": {},
            "passes": [{"inputs": {}}],
        },
        "synth3d/volumeState": {
            "kind": "generator",
            "domain": "volume-generator",
            "iterated": True,
            "params": {"iterationCount": {"type": "int", "default": 1}},
            "passes": [{"inputs": {"seedTex": "source"}}],
        },
        "synth3d/otherSeed": {
            "kind": "generator",
            "domain": "volume-generator",
            "params": {},
            "passes": [{"inputs": {}}],
        },
        "filter3d/volumeFilter": {
            "kind": "filter",
            "domain": "volume-filter",
            "params": {},
            "passes": [{"inputs": {"inputTex3d": "inputTex3d"}}],
        },
        "render/volumeRender": {
            "kind": "filter",
            "domain": "volume-renderer",
            "params": {},
            "passes": [{"inputs": {"volumeCache": "inputTex3d"}}],
        },
        "render/loopBegin": {
            "kind": "filter",
            "domain": "loop-begin",
            "loopRole": "begin",
            "iterated": True,
            "params": {"iterationCount": {"type": "int", "default": 3}},
            "passes": [{"inputs": {"inputTex": "inputTex"}}],
        },
        "render/loopEnd": {
            "kind": "filter",
            "domain": "loop-end",
            "loopRole": "end",
            "params": {},
            "passes": [{"inputs": {"inputTex": "inputTex"}}],
        },
        "synth/solid": {
            "kind": "generator",
            "domain": "image",
            "params": {},
            "passes": [{"inputs": {}}],
        },
        "filter/blur": {
            "kind": "filter",
            "domain": "image",
            "params": {},
            "passes": [{"inputs": {"inputTex": "inputTex"}}],
        },
    }
    return effects


def test_compile_typed_volume_chain_and_iterated_volume_generator():
    plan = compile_dsl(
        "search synth3d, filter3d, render\n"
        "volumeSeed().volumeState(iterationCount: 1).volumeFilter().volumeRender().write(o0)\n"
        "render(o0)",
        _typed_effects(),
    )

    assert [step.get("effect_id") for step in plan["chains"][0]["steps"][:-1]] == [
        "synth3d/volumeSeed",
        "synth3d/volumeState",
        "filter3d/volumeFilter",
        "render/volumeRender",
    ]


@pytest.mark.parametrize(
    ("source", "message"),
    [
        (
            "search synth, filter3d\nsolid().volumeFilter().write(o0)",
            "volume filter filter3d/volumeFilter requires a volume input",
        ),
        (
            "search synth, render\nsolid().volumeRender().write(o0)",
            "volume renderer render/volumeRender requires a volume input",
        ),
        ("search synth3d\nvolumeSeed().write(o0)", "write(surface) requires a current image"),
        (
            "search synth3d\nshaders 1\nvolumeSeed().otherSeed().write(o0)",
            "Generator synth3d/otherSeed must begin a chain",
        ),
    ],
)
def test_compile_rejects_invalid_typed_volume_chains(source, message):
    typed = _typed_effects()
    opts = {"legacy_shaders_provider": {"1": {"resolved_version": "1.5.48", "effects": typed}}} if "shaders 1" in source else None
    with pytest.raises(DslError, match=message.replace("(", r"\(").replace(")", r"\)")):
        compile_dsl(source, typed, opts)


def test_compile_balanced_loop_and_rejects_malformed_markers():
    plan = compile_dsl(
        "search synth, filter, render\nsolid().loopBegin().blur().loopEnd().write(o0)\nrender(o0)",
        _typed_effects(),
    )
    assert [step.get("effect_id") for step in plan["chains"][0]["steps"][:-1]] == [
        "synth/solid",
        "render/loopBegin",
        "filter/blur",
        "render/loopEnd",
    ]

    malformed = (
        ("search synth, render\nsolid().loopEnd().write(o0)", "loopEnd has no matching loopBegin"),
        (
            "search synth, render\nsolid().loopBegin().write(o0)",
            "loopBegin must be closed by loopEnd before write",
        ),
        (
            "search synth, render\nsolid().loopBegin().loopBegin().loopEnd().loopEnd().write(o0)",
            "nested loopBegin regions are not supported",
        ),
    )
    for source, message in malformed:
        with pytest.raises(DslError, match=message):
            compile_dsl(source, _typed_effects())


@pytest.mark.parametrize(
    ("program", "expanded"),
    [
        (
            'search synth, filter; solid(color: #36a).subchain("finish") { .invert() .posterize(levels: 3) }.write(o0)',
            "search synth, filter; solid(color: #36a).invert().posterize(levels: 3).write(o0)",
        ),
        (
            "search synth; pattern(rotation: Math.PI / 4).write(o0)",
            "search synth; pattern(rotation: 0.7853981633974483).write(o0)",
        ),
        (
            "search synth; let base = solid; let copy = base; copy(color: #36a).write(o0)",
            "search synth; solid(color: #36a).write(o0)",
        ),
        (
            "search synth; let base = solid(color: #36a); let copy = base; copy().write(o0)",
            "search synth; solid(color: #36a).write(o0)",
        ),
        ("search synth; from(synth, solid(color: #36a)).write(o0)", "search synth; solid(color: #36a).write(o0)"),
        (
            "search synth, mixer, filter; solid(color: #36a).cellSplit(tex: solid(color: #b63).invert()).write(o0)",
            "search synth, mixer, filter; solid(color: #b63).invert().write(o1); so"
            "lid(color: #36a).cellSplit(tex: o1).write(o0)",
        ),
        (
            "search synth; let base = solid(color: tint); let tint = #36a; base().write(o0)",
            "search synth; solid(color: #36a).write(o0)",
        ),
        (
            "search synth3d, render; noise3d(volumeSize: 2).write3d(vol0, geo0); re"
            "ad3d(vol0, geo0).render3d().write(o0)",
            "search synth3d, render; noise3d(volumeSize: 2).render3d().write(o0)",
        ),
    ],
)
def test_cpu_sync_offline_dsl_render_forms(program, expanded):
    assert (
        render_dsl(program, width=2, height=2, seed=3, time=0.25).to_rgba8()
        == render_dsl(expanded, width=2, height=2, seed=3, time=0.25).to_rgba8()
    )


@pytest.mark.parametrize("value", ["-", "+", ")", "(", ";", "let"])
def test_cpu_sync_quoted_tokens_stay_values(value):
    import json

    ast = parse_dsl(f"search synth; let label = {json.dumps(value)}; solid().write(o0)")
    assert ast["bindings"][0]["value"] == value


def test_cpu_sync_triple_quoted_string_keeps_raw_content_and_location():
    source = 'search synth; let label = """first\n\\n second"""; solid().write(o0)'
    ast = parse_dsl(source)
    assert ast["bindings"][0]["value"] == "first\n\\n second"
    assert ast["chains"][0]["loc"]["line"] == 2


@pytest.mark.parametrize("choice", ["fwd", "filter.palette.rotation.fwd"])
def test_cpu_sync_float_choice_renders_like_its_numeric_value(choice):
    named = f"search synth, filter; solid(color: #36a).palette(rotation: {choice}).write(o0)"
    numeric = "search synth, filter; solid(color: #36a).palette(rotation: 1).write(o0)"
    assert (
        render_dsl(named, width=2, height=2, time=0.25).to_rgba8()
        == render_dsl(numeric, width=2, height=2, time=0.25).to_rgba8()
    )


def test_cpu_sync_search_rejects_quoted_namespace_keyword():
    with pytest.raises(DslError, match="Expected namespace after search"):
        parse_dsl('search "render"; solid().write(o0)')


def test_cpu_sync_zero_iteration_volume_io_retains_typed_empty_volume():
    source = (
        "search synth3d, render; reactionDiffusion3d(volumeSize: 4, iterationCount: 0).write3d(vol0, geo0); "
        "read3d(vol0, geo0).render3d().write(o0)"
    )
    result = render_dsl(source, width=3, height=2)
    assert (result.width, result.height) == (3, 2)


def test_cpu_sync_nonpositive_volume_size_keeps_the_atlas_invariant():
    """volumeSize below 1 allocates a clamped 1x1 atlas (textureDimension clamps
    both axes to a positive extent), so the generator's own atlas-shape check
    must compare against that clamp. Comparing against the raw parameter raised
    a bogus internal "expected 0x0, received 1x1" for volumeSize 0 and
    "expected 1x1, received 1x9" for -3."""
    for volume_size in ("0", "-1", "0.0", "0.5", "-3"):
        source = (
            f"search synth3d, render; noise3d(volumeSize: {volume_size}).write3d(vol0, geo0); "
            "read3d(vol0, geo0).render3d().write(o0)"
        )
        result = render_dsl(source, width=3, height=2)
        assert (result.width, result.height) == (3, 2)

    smallest = render_dsl(
        "search synth3d, render; noise3d(volumeSize: 1).write3d(vol0, geo0); "
        "read3d(vol0, geo0).render3d().write(o0)",
        width=3,
        height=2,
    )
    assert (smallest.width, smallest.height) == (3, 2)


def test_dsl_resolves_a_deprecated_param_alias():
    """The 12751c78 deprecated aliases: a named alias migrates its value, both
    names present lets the canonical name win, and the alias is always
    consumed — points/flow, points/dla and points/physarum all accept the
    fieldTex -> heightTex alias."""
    spec = _meta()["effects"]["points/flow"]
    params, surfaces = compiler._normalize_effect(
        "points/flow",
        spec,
        [{"name": "fieldTex", "value": "inputTex", "loc": (1, 1)}],
    )
    assert "heightTex" in surfaces and "fieldTex" not in surfaces
    assert surfaces["heightTex"] == "@current"

    both_params, both_surfaces = compiler._normalize_effect(
        "points/flow",
        spec,
        [
            {"name": "fieldTex", "value": "none", "loc": (1, 1)},
            {"name": "heightTex", "value": "inputTex", "loc": (1, 1)},
        ],
    )
    assert both_surfaces["heightTex"] == "@current"
    assert "fieldTex" not in both_surfaces


def test_dsl_alias_hits_the_real_catalog_effects():
    for eid in ("points/flow", "points/dla", "points/physarum"):
        spec = _meta()["effects"][eid]
        aliased_params, aliased_surfaces = compiler._normalize_effect(
            eid, spec, [{"name": "fieldTex", "value": "inputTex", "loc": (1, 1)}]
        )
        canonical_params, canonical_surfaces = compiler._normalize_effect(
            eid, spec, [{"name": "heightTex", "value": "inputTex", "loc": (1, 1)}]
        )
        assert aliased_params == canonical_params and aliased_surfaces == canonical_surfaces, eid


def test_dsl_a_repeated_alias_after_the_first_hit_is_consumed():
    """As upstream's aliasWarned set does, only the first hit of one deprecated
    alias name in a single call migrates its value; later repeats are consumed
    without migrating again."""
    spec = _meta()["effects"]["points/flow"]
    params, surfaces = compiler._normalize_effect(
        "points/flow",
        spec,
        [
            {"name": "fieldTex", "value": "none", "loc": (1, 1)},
            {"name": "fieldTex", "value": "inputTex", "loc": (1, 1)},
        ],
    )
    assert "fieldTex" not in surfaces and "fieldTex" not in params
    assert surfaces == {} and params == {}
    first_params, first_surfaces = compiler._normalize_effect(
        "points/flow", spec, [{"name": "fieldTex", "value": "none", "loc": (1, 1)}]
    )
    assert surfaces == first_surfaces


def test_dsl_alias_deprecation_warns_once_per_alias(capsys):
    """The port emits upstream's alias deprecation diagnostic on stderr for
    the first defined hit of each alias name, once per name per call."""
    spec = _meta()["effects"]["points/flow"]
    compiler._normalize_effect(
        "points/flow", spec, [{"name": "fieldTex", "value": "none", "loc": (1, 1)}]
    )
    err = capsys.readouterr().err
    assert (
        "param 'fieldTex' is deprecated, use 'heightTex' instead. "
        "Aliases will be removed on 2028-06-01." in err
    )
    compiler._normalize_effect(
        "points/flow",
        spec,
        [
            {"name": "fieldTex", "value": "none", "loc": (1, 1)},
            {"name": "fieldTex", "value": "inputTex", "loc": (1, 1)},
        ],
    )
    assert capsys.readouterr().err.count("is deprecated") == 1


def test_dsl_division_by_zero_and_signed_zero():
    """GAP-037: binary `/` follows IEEE-754 non-finite arithmetic and preserves -0.0."""
    import math

    effects = _effects()
    recip_dsl = "search synth\nlet y = 1 / (1 / 0)\nnoise(speed: y).write(o0)\nrender(o0)\n"
    plan = compile_dsl(recip_dsl, effects)
    speed = plan["chains"][0]["steps"][0]["params"]["speed"]
    assert speed == 0.0 and math.copysign(1.0, speed) == 1.0
    surface = render_dsl(recip_dsl, width=4, height=4)
    assert surface.width == 4 and surface.height == 4

    sign_dsl = (
        "search synth\n"
        "let pos_inf = 1 / 0\n"
        "let neg_inf = -1 / 0\n"
        "let neg_zero_inf = 1 / (-0)\n"
        "let pos_zero_inf = -1 / (-0)\n"
        "let zero_div_zero = 0 / 0\n"
        "noise(scaleX: pos_inf, scaleY: neg_inf, speed: neg_zero_inf, "
        "octaves: pos_zero_inf, seed: zero_div_zero).write(o0)\n"
        "render(o0)\n"
    )
    params = compile_dsl(sign_dsl, effects)["chains"][0]["steps"][0]["params"]
    assert math.isinf(params["scaleX"]) and params["scaleX"] > 0
    assert math.isinf(params["scaleY"]) and params["scaleY"] < 0
    assert math.isinf(params["speed"]) and params["speed"] < 0
    assert math.isinf(params["octaves"]) and params["octaves"] > 0
    assert math.isnan(params["seed"])

    for expr in (
        "1 / (1 / -0)",
        "1 / (1 / -0.0)",
        "1 / (1 / -(3 - 3))",
        "1 / (1 / (-1 * 0))",
        "1 / (1 / (-0 + -0))",
        "1 / (1 / (-0 - 0))",
    ):
        val = compile_dsl(
            f"search synth\nnoise(speed: {expr}).write(o0)\nrender(o0)\n", effects
        )["chains"][0]["steps"][0]["params"]["speed"]
        assert val == 0.0 and math.copysign(1.0, val) == -1.0, expr

    osc_ok = compile_dsl(
        "search synth\nnoise(speed: osc(min: 1 / (1 / 0))).write(o0)\nrender(o0)\n", effects
    )
    assert osc_ok["chains"][0]["steps"][0]["params"]["speed"]["min"] == 0.0

    with pytest.raises(DslError, match=r"osc\(\) min must be a number or a nested osc\(\)"):
        compile_dsl("search synth\nnoise(speed: osc(min: 1 / 0)).write(o0)\nrender(o0)\n", effects)
    with pytest.raises(DslError, match=r"osc\(\) type must resolve to a supported oscKind value"):
        compile_dsl("search synth\nnoise(speed: osc(type: 1 / 0)).write(o0)\nrender(o0)\n", effects)
    with pytest.raises(DslError, match=r"osc\(\) type must resolve to a supported oscKind value"):
        compile_dsl("search synth\nnoise(speed: osc(type: 0 / 0)).write(o0)\nrender(o0)\n", effects)

    finite = compile_dsl("search synth\nnoise(speed: 12 / 3).write(o0)\nrender(o0)\n", effects)
    assert finite["chains"][0]["steps"][0]["params"]["speed"] == 4.0


def test_nonfinite_numeric_parameters_rejected_cleanly():
    """GAP-037: non-finite float/int parameters raise TypeError instead of OverflowError/ValueError or passing NaN."""
    for expr in ("1 / 0", "-1 / 0", "0 / 0"):
        with pytest.raises(TypeError, match='Parameter "speed" must be an integer'):
            render_dsl(
                f"search synth\nnoise(speed: {expr}).write(o0)\nrender(o0)\n",
                width=4,
                height=4,
            )
        with pytest.raises(TypeError, match='Parameter "brightness" must be a finite number'):
            render_dsl(
                f"search synth, filter\nnoise().adjust(brightness: {expr}).write(o0)\nrender(o0)\n",
                width=4,
                height=4,
            )

    for bad in (float("inf"), float("-inf"), float("nan"), "inf", "-inf", "nan"):
        with pytest.raises(TypeError, match='Parameter "speed" must be an integer'):
            render_effect("synth/noise", {"speed": bad}, width=4, height=4)
        with pytest.raises(TypeError, match='Parameter "brightness" must be a finite number'):
            render_effect("filter/adjust", {"brightness": bad}, width=4, height=4)
