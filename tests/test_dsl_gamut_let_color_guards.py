"""Tests for gamut p3 directive, let vector/partial values, color guards, and strict DSL validation."""

from __future__ import annotations

import numpy as np
import pytest

from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl
from noisemaker_cpu.renderer import _meta, render_dsl, render_effect


def _effects():
    return _meta()["effects"]


def _rgba8(surface):
    return list(np.frombuffer(surface.to_rgba8(), dtype=np.uint8))


def test_gamut_p3_directive_parses_compiles_and_renders():
    source = "search synth, filter\ngamut p3\n\nnoise(scaleX: 4).invert().write(o0)\nrender(o0)\n"
    ast = parse_dsl(source)
    assert ast["gamut"] is not None
    assert ast["gamut"]["value"] == "p3"
    assert (ast["gamut"]["loc"]["line"], ast["gamut"]["loc"]["column"]) == (2, 1)

    plan = compile_dsl(source, _effects())
    assert plan["gamut"] == "p3"

    plain_source = source.replace("gamut p3\n", "")
    assert parse_dsl(plain_source)["gamut"] is None
    assert compile_dsl(plain_source, _effects())["gamut"] is None

    surface = render_dsl(source, width=4, height=4)
    assert (surface.width, surface.height) == (4, 4)

    for ordered in (
        "search synth\ngamut p3\nmigration 9\nsolid().write(o0)\nrender(o0)\n",
        "search synth\nmigration 9\ngamut p3\nsolid().write(o0)\nrender(o0)\n",
        "search synth\ngamut p3;\nmigration 9;\nsolid().write(o0)\nrender(o0)\n",
        "search synth\n// wide gamut comment\ngamut p3\nsolid().write(o0)\nrender(o0)\n",
    ):
        ordered_plan = compile_dsl(ordered, _effects())
        assert ordered_plan["gamut"] == "p3", ordered


@pytest.mark.parametrize(
    ("source", "pattern", "expected_loc"),
    [
        ("search synth\ngamut p3\ngamut p3\nnoise().write(o0)\n", "Only one gamut directive", (3, 1)),
        ("search synth\nnoise().write(o0)\ngamut p3\n", "must appear before other statements", (3, 1)),
        ("search synth\nlet x = 1\ngamut p3\nnoise().write(o0)\n", "must appear before other statements", (3, 1)),
        (
            "search synth\npart edge {\n  .invert()\n}\ngamut p3\nnoise().write(o0)\n",
            "must appear before other statements",
            (5, 1),
        ),
        ("gamut p3\nsearch synth\nnoise().write(o0)\n", "must follow the search directive", (1, 1)),
        ("search synth\ngamut rec2020\nnoise().write(o0)\n", "The gamut must be p3", (2, 7)),
        ("search synth\ngamut\nnoise().write(o0)\n", "The gamut must be p3", (3, 1)),
    ],
)
def test_gamut_directive_errors_report_p012_with_token_location(source, pattern, expected_loc):
    with pytest.raises(DslError, match=pattern) as exc_info:
        compile_dsl(source, _effects())
    assert exc_info.value.code == "P012"
    assert (exc_info.value.line, exc_info.value.column) == expected_loc


def test_gamut_stays_ordinary_identifier_in_bindings_and_calls():
    named = compile_dsl("search synth\nlet gamut = 4\nnoise(scaleX: gamut).write(o0)\nrender(o0)\n", _effects())
    assert named["gamut"] is None
    assert named["chains"][0]["steps"][0]["params"]["scaleX"] == 4

    assert parse_dsl("search synth\ngamut().write(o0)\n")["gamut"] is None
    with pytest.raises(DslError, match='Unknown effect "gamut"') as exc_info:
        compile_dsl("search synth\ngamut().write(o0)\n", _effects())
    assert exc_info.value.code != "P012"


def test_let_vector_constructors_work_as_values():
    color_src = "search synth\nlet c = vec3(1, .5, 0)\nsolid(color: c).write(o0)\nrender(o0)\n"
    color_plan = compile_dsl(color_src, _effects())
    assert color_plan["chains"][0]["steps"][0]["params"]["color"] == [1.0, 0.5, 0.0]
    assert _rgba8(render_dsl(color_src, width=2, height=2))[:4] == [255, 128, 0, 255]

    vec2_plan = compile_dsl(
        "search synth\nlet sz = vec2(2, 3)\nmedia(imageSize: sz).write(o0)\nrender(o0)\n",
        _effects(),
    )
    assert vec2_plan["chains"][0]["steps"][0]["params"]["imageSize"] == [2.0, 3.0]

    vec4_plan = compile_dsl(
        "search synth\nlet bounds = vec4(0, 0, 1, 1)\nremap(zone0_bounds: bounds).write(o0)\nrender(o0)\n",
        _effects(),
    )
    assert vec4_plan["chains"][0]["steps"][0]["params"]["zone0_bounds"] == [0.0, 0.0, 1.0, 1.0]


def test_let_effect_partial_and_chain_work_as_surface_parameters():
    partial_src = (
        "search synth, mixer\n"
        "let n = noise(seed: 3)\n"
        "solid(color: #ff0000).blendMode(blendTex: n, mode: mix, mix: 0.5).write(o0)\n"
        "render(o0)\n"
    )
    direct_src = (
        "search synth, mixer\n"
        "solid(color: #ff0000).blendMode(blendTex: noise(seed: 3), mode: mix, mix: 0.5).write(o0)\n"
        "render(o0)\n"
    )
    assert (
        render_dsl(partial_src, width=4, height=4, seed=3).to_rgba8()
        == render_dsl(direct_src, width=4, height=4, seed=3).to_rgba8()
    )

    alias_src = (
        "search synth, mixer\n"
        "let n = noise(seed: 3)\n"
        "solid(color: #ff0000).blendMode(tex: n, mode: mix, mix: 0.5).write(o0)\n"
        "render(o0)\n"
    )
    assert (
        render_dsl(alias_src, width=4, height=4, seed=3).to_rgba8()
        == render_dsl(direct_src, width=4, height=4, seed=3).to_rgba8()
    )

    chain_src = (
        "search synth, filter, mixer\n"
        "let n = solid(color: #0000ff).invert()\n"
        "solid(color: #000000).blendMode(blendTex: n, mode: mix, mix: 100).write(o1)\n"
        "solid(color: #000000).blendMode(blendTex: n, mode: mix, mix: 100).write(o0)\n"
        "render(o0)\n"
    )
    assert _rgba8(render_dsl(chain_src, width=2, height=2))[:4] == [255, 255, 0, 255]

    non_surface_plan = compile_dsl("search synth\nlet n = noise()\nsolid(color: n).write(o0)\nrender(o0)\n", _effects())
    assert non_surface_plan["chains"][0]["steps"][0]["params"]["color"] == [0.5, 0.5, 0.5]
    assert any(d["code"] == "S002" for d in non_surface_plan["diagnostics"])


@pytest.mark.parametrize(
    ("source", "expected_color", "expected_rgba", "expect_s002", "expected_messages"),
    [
        # Inline folded literals (0/0, 1/0) are still array *literals* at repair
        # time, so they take the mat3/color early default and keep only the
        # whole declared default -- one S002 per offending element naming it.
        (
            "search synth\nsolid(color: vec4(0 / 0, 1, 1, 1)).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Array element nan must be finite for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: vec4(1 / 0, 1, 1, 1)).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Array element inf must be finite for 'color' in solid()"],
        ),
        # A bound width-4 vec4 is *not* cloned away here: `solid.color` declares
        # a 3-element default, so the matching_vector branch repairs the whole
        # value to the declared neutral default -- the same observable result as
        # the inline spelling, reached through the "Argument out of range" arm.
        (
            "search synth\nlet c = vec4(1 / 0, 1, 1, 1)\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        # A *list* bound through let keeps the literal-normalization path, which
        # zeroes the component silently -- no S002 at all -- unlike `vec4(...)`.
        (
            "search synth\nlet c = [1 / 0, 1, 1, 1]\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0, 1.0, 1.0, 1.0],
            [0, 255, 255, 255],
            False,
            [],
        ),
        (
            "search synth\nsolid(color: .5).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: vec2(1, 0)).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nlet c = .5\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nlet c = vec2(1, 0)\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: true).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: foo.bar).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: bogus).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            False,
            [],
        ),
        # A bare [NaN, ...] list is a literal, so the non-numeric element takes
        # the "must be a number" S002 and zeroes; a *let*-bound list of the same
        # value reaches normalization instead and is zeroed silently.
        (
            "search synth\nsolid(color: [NaN, 1, 1]).write(o0)\nrender(o0)\n",
            [0, 1, 1],
            [0, 255, 255, 255],
            True,
            ["Array element must be a number for 'color' in solid()"],
        ),
        (
            "search synth\nlet c = [NaN, 1, 1]\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0, 1, 1],
            [0, 255, 255, 255],
            True,
            ["Array element must be a number for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: vec3(NaN, 1, 1)).write(o0)\nrender(o0)\n",
            [0, 1, 1],
            [0, 255, 255, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: vec3(0 / 0, 1, 1)).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Array element nan must be finite for 'color' in solid()"],
        ),
        (
            "search synth\nlet c = [0 / 0, 1, 1]\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0, 1, 1],
            [0, 255, 255, 255],
            False,
            [],
        ),
        # The bare `NaN`/`Infinity` spellings are not numbers to the parser, so
        # they never reach the "Array element ... must be finite" repair above:
        # they arrive as an unsupported token, take the component-zeroing arm's
        # "Argument out of range" S002 and zero only that component. The folded
        # `0 / 0` spelling of the same NaN takes the opposite repair (whole
        # neutral default), so both spellings are pinned here side by side.
        (
            "search synth\nsolid(color: vec4(NaN, 1, 1, 1)).write(o0)\nrender(o0)\n",
            [0, 1.0, 1.0, 1.0],
            [0, 255, 255, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nsolid(color: vec4(Infinity, 1, 1, 1)).write(o0)\nrender(o0)\n",
            [0, 1.0, 1.0, 1.0],
            [0, 255, 255, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        # `-Infinity` is not a value token at all (compile-time DslError
        # "Expected number"), so the `-inf` element label is reachable only
        # through a folded literal such as `-1 / 0`.
        (
            "search synth\nlet c = vec4(Infinity, 1, 1, 1)\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0, 1.0, 1.0, 1.0],
            [0, 255, 255, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        (
            "search synth\nlet c = vec4(0 / 0, 1, 1, 1)\nsolid(color: c).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Argument out of range for 'color' in solid()"],
        ),
        # One S002 per offending element, in element order, when a literal
        # carries all three nonfinite spellings at once. The repair is still a
        # single whole-default fallback, so the three messages must not be
        # collapsed into one.
        (
            "search synth\nsolid(color: vec4(1 / 0, 0 / 0, -1 / 0, 1)).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            [
                "Array element inf must be finite for 'color' in solid()",
                "Array element nan must be finite for 'color' in solid()",
                "Array element -inf must be finite for 'color' in solid()",
            ],
        ),
        # A narrower constructor (vec2) still reaches the same early repair:
        # the branch is keyed on the parameter's declared type, not the
        # constructor's width, so an inf in a 2-wide literal is repaired whole.
        (
            "search synth\nsolid(color: vec2(1 / 0, 0)).write(o0)\nrender(o0)\n",
            [0.5, 0.5, 0.5],
            [128, 128, 128, 255],
            True,
            ["Array element inf must be finite for 'color' in solid()"],
        ),
    ],
)
def test_malformed_and_nan_color_values_default_without_nan_pixels(
    source, expected_color, expected_rgba, expect_s002, expected_messages
):
    plan = compile_dsl(source, _effects())
    assert plan["chains"][0]["steps"][0]["params"]["color"] == expected_color
    s002 = [d for d in plan["diagnostics"] if d["code"] == "S002"]
    assert bool(s002) is expect_s002
    # The diagnostic text is the contract: it says *which* repair ran (whole
    # default vs component zeroing) and *why*, so a silent behavior change
    # cannot pass by keeping only the count.
    assert [d["message"] for d in s002] == expected_messages

    surface = render_dsl(source, width=2, height=2)
    assert np.all(np.isfinite(surface.data))
    assert _rgba8(surface)[:4] == expected_rgba


@pytest.mark.parametrize(
    "source",
    [
        "search synth\nnoise(_id: a).write(o0)\nrender(o0)\n",
        "search synth\nnoise(_id: null).write(o0)\nrender(o0)\n",
        'search synth\nlet x = "foo"\nnoise(_id: x).write(o0)\nrender(o0)\n',
        "search synth\npart p {\n  noise().write(o0)\n}\nuse(p, _id: a)\nrender(o0)\n",
        "search synth\npart p {\n  noise().write(o0)\n}\nuse(p, _id: null)\nrender(o0)\n",
        'search synth\nlet x = "foo"\npart p {\n  noise().write(o0)\n}\nuse(p, _id: x)\nrender(o0)\n',
    ],
)
def test_element_id_rejects_identifiers_null_and_let_bindings(source):
    with pytest.raises(DslError) as exc_info:
        compile_dsl(source, _effects())
    assert exc_info.value.code == "S001"


@pytest.mark.parametrize(
    "source",
    [
        'search synth\nnoise(scaleX: "5").write(o0)\nrender(o0)\n',
        'search synth\nnoise(seed: "5").write(o0)\nrender(o0)\n',
        'search synth\nnoise(type: "simplex").write(o0)\nrender(o0)\n',
        'search synth\nsolid(color: "#ff0000").write(o0)\nrender(o0)\n',
        'search synth\nlet s = "5"\nnoise(scaleX: s).write(o0)\nrender(o0)\n',
        'search synth\nlet c = "#ff0000"\nsolid(color: c).write(o0)\nrender(o0)\n',
        'search synth\nnoise(ridges: "true").write(o0)\nrender(o0)\n',
        'search synth, filter\nsolid().palette(index: "rainbow").write(o0)\nrender(o0)\n',
        'search synth, mixer\nsolid().blendMode(blendTex: "o0").write(o0)\nrender(o0)\n',
        'search synth\nmedia(imageSize: "1,1").write(o0)\nrender(o0)\n',
    ],
)
def test_dsl_rejects_string_literals_for_non_string_parameters(source):
    with pytest.raises(DslError, match="String literal not allowed") as exc_info:
        compile_dsl(source, _effects())
    assert exc_info.value.code == "S001"


def test_direct_render_effect_still_accepts_hex_color_string():
    out = render_effect("synth/solid", {"color": "#ff0000"}, width=2, height=2)
    assert _rgba8(out)[:4] == [255, 0, 0, 255]


@pytest.mark.parametrize(
    "source",
    [
        "search synth\nnoise(type: noise.type.hermite).write(o0)\nrender(o0)\n",
        "search synth\nnoise(type: noise.simplex).write(o0)\nrender(o0)\n",
        "search synth\nnoise(scaleX: foo.bar).write(o0)\nrender(o0)\n",
        "search synth, filter\nsolid(color: #36a).palette(rotation: rotation.fwd).write(o0)\nrender(o0)\n",
    ],
)
def test_dsl_rejects_unresolved_dotted_enum_paths(source):
    with pytest.raises(DslError, match="Cannot resolve enum value") as exc_info:
        compile_dsl(source, _effects())
    assert exc_info.value.code == "S001"


def test_dsl_accepts_full_qualified_and_bare_enum_paths():
    expected = render_dsl("search synth\nnoise(type: 2).write(o0)\nrender(o0)\n", width=2, height=2).to_rgba8()
    for expr in ("hermite", "synth.noise.type.hermite"):
        out = render_dsl(f"search synth\nnoise(type: {expr}).write(o0)\nrender(o0)\n", width=2, height=2).to_rgba8()
        assert out == expected, expr

    expected_rot = render_dsl(
        "search synth, filter\nsolid(color: #36a).palette(rotation: 1).write(o0)\nrender(o0)\n",
        width=2,
        height=2,
        time=0.25,
    ).to_rgba8()
    for expr in ("fwd", "filter.palette.rotation.fwd"):
        out = render_dsl(
            f"search synth, filter\nsolid(color: #36a).palette(rotation: {expr}).write(o0)\nrender(o0)\n",
            width=2,
            height=2,
            time=0.25,
        ).to_rgba8()
        assert out == expected_rot, expr
