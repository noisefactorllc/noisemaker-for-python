"""Program seed agreement with the 2.x compiler."""

import pytest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.parser import parse_dsl
from noisemaker_cpu.renderer import _meta, render_dsl


def _steps(body, seed=7):
    directive = "" if seed is None else f"seed {seed}\n"
    source = f"search synth, render, points, mixer\n{directive}{body}\nrender(o0)"
    return compile_dsl(source, _meta()["effects"])["chains"][0]["steps"]


@pytest.mark.parametrize("prefix", ["", ";", "gamut p3\n", "migration 1\n"])
def test_seed_directive_order(prefix):
    ast = parse_dsl(f"search synth\n{prefix}seed\n007 noise().write(o0)")
    assert ast["seed"]["value"] == 7
    assert ast["seed"]["loc"]["column"] == (2 if prefix == ";" else 1)


@pytest.mark.parametrize("value", ["", "4294967296", "1.0", "-1", '"7"', "abc", "7\nseed 8"])
def test_bad_seed_reports_p011(value):
    with pytest.raises(DslError) as exc:
        parse_dsl(f"search synth\nseed {value}")
    assert exc.value.code == "P011"


def test_seed_placement_and_calls():
    for source in ("seed 7\nsearch synth", "search synth\nnoise().write(o0)\nseed 7"):
        with pytest.raises(DslError) as exc:
            parse_dsl(source)
        assert exc.value.code == "P011"
    assert parse_dsl("search synth\nseed(7).write(o0)").get("seed") is None
    with pytest.raises(DslError) as exc:
        parse_dsl("search synth\nseed.noise().write(o0)")
    assert exc.value.code != "P011"
    assert exc.value.column == 5


def test_seed_range_and_omission():
    assert "seed" not in _steps("noise().write(o0)", None)[0]["params"]
    assert _steps("noise().write(o0)", 0)[0]["params"]["seed"] == 88
    assert _steps("noise().write(o0)", 4294967295)[0]["params"]["seed"] == 67


@pytest.mark.parametrize(("body", "expected"), [
    ("noise().noise()", [8, 22]),
    ("noise(seed: 42).noise()", [42, 22]),
    ("noise().noise(seed: 1).noise()", [8, 1, 61]),
    ('noise(_id: "noise_2").noise()', [22, 99]),
    ("let a = noise()\na().noise()", [96, 22]),
    ("let a = noise()\nnoise()", [22]),
])
def test_draw_occurrences(body, expected):
    steps = _steps(body + ".write(o0)")
    assert [step["params"]["seed"] for step in steps[:-1]] == expected


@pytest.mark.parametrize(("label", "expected"), [("", 93), ('_id: "emit"', 39)])
def test_particle_seed_parameters(label, expected):
    steps = _steps(f"noise().pointsEmit({label}).life().pointsRender().write(o0)")
    assert steps[0]["params"]["seed"] == 8
    assert steps[1]["params"]["seed"] == expected
    assert steps[2]["params"]["matrixSeed"] == 210
    assert "seed" not in steps[1].get("explicit_params", [])


def test_migrated_surface_parameter_uses_original_draw_key():
    steps = _steps("noise().blendMode(blendTex: noise()).noise().write(o0)")
    assert steps[1]["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"] == 93
    assert steps[2]["params"]["seed"] == 61


def test_part_use_scopes_its_draws():
    steps = _steps("part p { noise().write(o0) }\nuse(p)")
    assert steps[0]["params"]["seed"] == 24


def test_explicit_seed_does_not_shift_next_modifier():
    steps = _steps("noise().pointsEmit().life(matrixSeed: 5).life().pointsRender().write(o0)")
    assert [step["params"]["matrixSeed"] for step in steps[2:4]] == [5, 926]


def test_held_draws_use_the_declaration_and_site_labels():
    steps = _steps('let a = noise()\na(_id: "q").write(o0)')
    assert steps[0]["params"]["seed"] == 22
    steps = _steps("let a = noise()\nnoise().blendMode(blendTex: a).write(o0)")
    assert steps[0]["params"]["seed"] == 22
    assert steps[1]["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"] == 96


def test_labelled_part_scopes_both_invocation_and_effect():
    steps = _steps('part p { noise(_id: "k").write(o0) }\nuse(p, _id: "u")')
    assert steps[0]["params"]["seed"] == 26


def test_directive_changes_pixels_like_the_derived_effect_seed():
    def render(body):
        source = f"search synth\n{body}.write(o0)\nrender(o0)"
        return bytes(render_dsl(source, width=8, height=8).to_rgba8())

    pixels = render("seed 7\nnoise()")
    assert pixels == render("noise(seed: 8)")
    assert pixels != render("noise()")


@pytest.mark.parametrize(("body", "expected"), [
    ('let a = noise(_id: "k")\na().noise(_id: "k")', [28, 77]),
    ('let c = noise()\nc().write(o1)\nlet a = noise(_id: "noise_1")\na()', [83]),
    ('let a = noise(_id: "k")\na(_id: "k")', [87]),
    ("let c = noise().blendMode(blendTex: noise())\nnoise()", [61]),
])
def test_let_draw_names_are_local(body, expected):
    steps = _steps(body + ".write(o0)")
    assert [step["params"]["seed"] for step in steps[:-1]] == expected


def test_inline_argument_counts_once_at_partial_declaration():
    steps = _steps("let c = blendMode(blendTex: noise())\nnoise().c().c().noise().write(o0)")
    assert [steps[i]["params"]["seed"] for i in (0, 3)] == [22, 61]
    assert [step["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"] for step in steps[1:3]] == [60, 60]


def test_second_partial_draw_order():
    steps = _steps("let a = noise()\nlet b = a()\nb().noise().write(o0)")
    assert [step["params"]["seed"] for step in steps[:2]] == [22, 22]


def test_second_partial_output_order():
    source = (
        "search synth\nseed 7\n"
        "noise().write(o1)\nlet a = noise()\nnoise().write(o2)\n"
        "let b = a()\nnoise().write(o3)\nb().write(o0)\nrender(o0)"
    )
    chains = compile_dsl(source, _meta()["effects"])["chains"]
    assert [chain["steps"][0]["params"]["seed"] for chain in chains] == [8, 61, 33, 85]
    labelled = 'search synth\nseed 7\nlet a = noise()\nlet b = a(_id: "q")\nb().write(o0)\nrender(o0)'
    assert compile_dsl(labelled, _meta()["effects"])["chains"][0]["steps"][0]["params"]["seed"] == 88
    unseeded = "search synth\nlet a = noise()\nlet b = a()\nb().write(o0)\nrender(o0)"
    assert compile_dsl(unseeded, _meta()["effects"])["chains"][0]["steps"][0]["params"] == {}


@pytest.mark.parametrize(("body", "expected"), [
    ('noise(_id: "k").noise()', [1, 85]),
    ('noise().noise(_id: "noise_1")', [47, 22]),
])
def test_chain_let_reserves_its_labels_before_naming_elements(body, expected):
    steps = _steps(f"let b = {body}\nnoise().blendMode(blendTex: b).write(o0)")
    inner = steps[1]["inlineChains"][0]["chain"]["steps"]
    assert [step["params"]["seed"] for step in inner] == expected


def test_direct_inline_effect_claims_its_label():
    source = ('search synth, mixer\nseed 7\nnoise().blendMode(blendTex: noise(_id: "z")).write(o0)\n'
              'noise(_id: "z").write(o1)\nrender(o0)')
    first, second = compile_dsl(source, _meta()["effects"])["chains"]
    assert first["steps"][0]["params"]["seed"] == 8
    assert first["steps"][1]["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"] == 93
    assert second["steps"][0]["params"]["seed"] == 61


def test_unknown_partial_with_inline_argument_reports_the_call_location():
    with pytest.raises(DslError, match='Unknown effect "nope"') as exc:
        _steps("let c = nope(noise())\nc().write(o0)")
    assert (exc.value.line, exc.value.column) == (4, 1)
