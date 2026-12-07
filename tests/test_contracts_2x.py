"""Contract tests for 2.x language, integer math, Portable v2 admission, and state isolation."""

from __future__ import annotations

import math

import pytest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.parser import parse_dsl
from noisemaker_cpu.portable import (
    SUPPORTED_PORTABLE_FORMAT,
    SUPPORTED_PORTABLE_VERSIONS,
    assert_supported_portable_definition,
    normalize_passes,
)
from noisemaker_cpu.renderer import (
    DISCRETE_INT_LIMIT,
    CpuRenderer,
    ParameterRangeError,
    _coerce,
    coerce_discrete_int,
)
from transpiler.preprocess import normalize


def _mini_effects():
    return {
        "synth/noise": {
            "kind": "generator",
            "starter": True,
            "domain": "image",
            "params": {
                "seed": {"type": "int", "default": 1, "min": 0, "max": 1000},
                "speed": {"type": "int", "default": 0, "min": -10, "max": 10},
            },
            "passes": [{"name": "main", "inputs": {}, "outputs": {"fragColor": "outputTex"}}],
        },
        "synth/imageStarter": {
            "kind": "generator",
            "starter": True,
            "domain": "image",
            "params": {
                "bgTex": {"type": "surface", "default": "none", "unset": "transparent"},
                "maskTex": {"type": "surface", "default": "none", "unset": "transparent"},
                "seed": {"type": "int", "default": 1, "min": 0, "max": 100},
            },
            "passes": [{"name": "main", "inputs": {}, "outputs": {"fragColor": "outputTex"}}],
        },
        "filter/blur": {
            "kind": "filter",
            "domain": "image",
            "params": {
                "radius": {"type": "int", "default": 2, "min": 0, "max": 32},
            },
            "paramAliases": {"blurRadius": "radius"},
            "passes": [{"name": "main", "inputs": {"inputTex": "inputTex"}, "outputs": {"fragColor": "outputTex"}}],
        },
        "synth/cellularAutomata": {
            "kind": "generator",
            "starter": True,
            "iterated": True,
            "domain": "image",
            "textures": {"global_ca_state": {"width": 64, "height": 64}},
            "params": {"iterationCount": {"type": "int", "default": 1, "min": 0, "max": 60}},
            "passes": [
                {
                    "name": "step",
                    "inputs": {"stateTex": "global_ca_state"},
                    "outputs": {"fragColor": "global_ca_state"},
                }
            ],
        },
    }


def test_preprocess_expands_hash_includes_and_fails_closed_on_missing_or_cyclic():
    # Default built-in shared/hash.glsl expands without explicit includes and deduplicates.
    builtin_src = (
        '#version 300 es\n'
        '#include "shared/hash.glsl"\n'
        '#include "shared/hash.glsl"\n'
        'void main() { uint x = nm_hash_u32(42u); }\n'
    )
    builtin_res = normalize(builtin_src)
    assert builtin_res["source"].count("uint nm_hash_u32(uint u)") == 1
    assert "uvec3 nm_pcg3d(uvec3 v)" in builtin_res["source"]
    assert "#include" not in builtin_res["source"]

    includes = {
        "shared/hash.glsl": "uint nm_pcg(uint v) { return v * 747796405u + 2891336453u; }\n",
        "shared/a.glsl": '#include "shared/b.glsl"\n',
        "shared/b.glsl": '#include "shared/a.glsl"\n',
    }
    src = '#version 300 es\n#include "shared/hash.glsl"\nvoid main() { uint x = nm_pcg(1u); }\n'
    result = normalize(src, includes=includes)
    assert "uint nm_pcg(uint v)" in result["source"]
    assert "#include" not in result["source"]

    with pytest.raises(FileNotFoundError, match=r"shared/missing\.glsl"):
        normalize('#include "shared/missing.glsl"\nvoid main() {}\n', includes=includes)

    with pytest.raises(ValueError, match=r"[Cc]yclic"):
        normalize('#include "shared/a.glsl"\nvoid main() {}\n', includes=includes)

    for bad in (
        '#include "../shared/hash.glsl"\nvoid main() {}\n',
        '#include "other/hash.glsl"\nvoid main() {}\n',
        '#include <shared/hash.glsl>\nvoid main() {}\n',
        '#include "shared/hash.glsl" extra\nvoid main() {}\n',
    ):
        with pytest.raises(ValueError):
            normalize(bad)


def test_discrete_int_rounding_clamping_and_2_24_refusal():
    assert DISCRETE_INT_LIMIT == 16777216
    spec = {"type": "int", "default": 0, "min": -10, "max": 10}

    assert coerce_discrete_int(-2.5, min_val=-10, max_val=10, clamp=True) == -2
    assert coerce_discrete_int(2.5, min_val=-10, max_val=10, clamp=True) == 3
    assert coerce_discrete_int(0.49999999999999994, min_val=-10, max_val=10, clamp=True) == 0
    assert coerce_discrete_int(-0.0, min_val=-10, max_val=10, clamp=True) == 0
    assert coerce_discrete_int(25.4, min_val=-10, max_val=10, clamp=True) == 10
    assert coerce_discrete_int(-25.4, min_val=-10, max_val=10, clamp=True) == -10

    assert _coerce(spec, -2.5, "speed") == -2
    assert _coerce(spec, 2.5, "speed") == 3
    assert _coerce(spec, 0.49999999999999994, "speed") == 0

    for bad in (16777216, -16777216, 16777215.5, -16777216.1, 1e9):
        with pytest.raises(ParameterRangeError, match=r"2\^24"):
            coerce_discrete_int(bad, name="seed", clamp=True)
        with pytest.raises(ParameterRangeError, match=r"2\^24"):
            _coerce({"type": "int", "default": 0}, bad, "seed")

    for non_finite in (math.nan, math.inf, -math.inf):
        with pytest.raises(TypeError):
            _coerce(spec, non_finite, "speed")


@pytest.mark.parametrize(
    ("pragma", "expected_version", "expected_precision"),
    [
        ("shaders 1", "1", "major"),
        ("shaders 1.0", "1.0", "minor"),
        ("shaders 1.0.353", "1.0.353", "patch"),
    ],
)
def test_shaders_pragma_parses_all_precisions_and_reaches_compiled_plan(
    pragma, expected_version, expected_precision
):
    src = f"search synth, filter\n{pragma}\nnoise().blur().write(o0)\nrender(o0)\n"
    ast = parse_dsl(src)
    assert ast["shaders"] is not None
    assert ast["shaders"]["version"] == expected_version
    assert ast["shaders"]["precision"] == expected_precision

    plan = compile_dsl(src, _mini_effects())
    assert plan["shaders"]["version"] == expected_version
    assert plan["shaders"]["precision"] == expected_precision


def test_shaders_pragma_enforces_1x_version_and_placement():
    for bad in (
        "shaders 1\nsearch synth\nnoise().write(o0)\nrender(o0)\n",
        "search synth\nshaders 2\nnoise().write(o0)\nrender(o0)\n",
        "search synth\nshaders 1.01\nnoise().write(o0)\nrender(o0)\n",
        "search synth\nshaders 1.0 .353\nnoise().write(o0)\nrender(o0)\n",
        "search synth\nshaders 1\nshaders 1.0\nnoise().write(o0)\nrender(o0)\n",
        "search synth\nnoise().write(o0)\nshaders 1\nrender(o0)\n",
    ):
        with pytest.raises(DslError):
            parse_dsl(bad)


def test_inline_starters_compile_on_2x_and_reject_under_shaders_1x_precisions():
    effects = _mini_effects()

    # Inline starter with unset surface fills its first unset surface in definition order.
    plan = compile_dsl(
        "search synth, filter\nnoise().imageStarter().write(o0)\nrender(o0)\n",
        effects,
    )
    step = plan["chains"][0]["steps"][1]
    assert step["effect_id"] == "synth/imageStarter"
    assert step["inline_starter"] is True
    assert step["surfaces"]["bgTex"] == "@current"
    assert "maskTex" not in step["surfaces"]

    # Explicitly authored surface argument is never replaced; next unset surface fills instead.
    plan_explicit = compile_dsl(
        "search synth, filter\nnoise().write(o1)\nnoise().imageStarter(bgTex: read(o1)).write(o0)\nrender(o0)\n",
        effects,
    )
    step_explicit = plan_explicit["chains"][1]["steps"][1]
    assert step_explicit["surfaces"]["bgTex"] == ("surface", "o1")
    assert step_explicit["surfaces"]["maskTex"] == "@current"

    # Starter with no unset surface replaces the chain image.
    plan_replace = compile_dsl(
        "search synth, filter\nnoise().blur().noise(seed: 7).write(o0)\nrender(o0)\n",
        effects,
    )
    assert plan_replace["chains"][0]["steps"][2]["effect_id"] == "synth/noise"
    assert plan_replace["chains"][0]["steps"][2]["inline_starter"] is True

    # Real bundled catalog generators (which carry kind=="generator" without explicit starter: true)
    # also compile and render inline on 2.x, and are rejected under shaders 1.x.
    from noisemaker_cpu.renderer import render_dsl

    inline_surface = render_dsl(
        "search synth\nsolid(color: #f80).noise(seed: 7).write(o0)\nrender(o0)\n",
        width=8,
        height=8,
    )
    assert inline_surface.width == 8 and inline_surface.height == 8

    # Under all three shaders 1.x precisions, inline starters remain rejected.
    for pragma in ("shaders 1", "shaders 1.0", "shaders 1.0.353"):
        with pytest.raises(DslError, match="must begin a chain"):
            compile_dsl(
                f"search synth, filter\n{pragma}\nnoise().blur().noise().write(o0)\nrender(o0)\n",
                effects,
            )


def test_element_id_parameter_keys_step_state_and_supports_move_state():
    effects = _mini_effects()
    plan = compile_dsl(
        'search synth\ncellularAutomata(_id: "ca_2d").write(o0)\nrender(o0)\n',
        effects,
    )
    step = plan["chains"][0]["steps"][0]
    assert step["element_id"] == "ca_2d"
    assert step["state_key"] == "id_ca_2d"

    renderer = CpuRenderer()
    assert renderer.key_of(step, 0) == "id_ca_2d"
    assert renderer.state_keys_of(step, 0, effects["synth/cellularAutomata"]) == {
        "global_ca_state": "id_ca_2d_global_ca_state"
    }

    unkeyed = {"kind": "effect", "effect_id": "synth/cellularAutomata", "params": {}, "surfaces": {}}
    assert renderer.key_of(unkeyed, 2) == "node_2"
    assert renderer.state_keys_of(unkeyed, 2, effects["synth/cellularAutomata"]) == {
        "global_ca_state": "node_2_global_ca_state"
    }

    # move_state transfers persistent buffers from positional keys to _id_ keys.
    sentinel = object()
    renderer.state_buffers["node_2_global_ca_state"] = sentinel
    assert renderer.move_state(
        {"global_ca_state": "node_2_global_ca_state"},
        {"global_ca_state": "id_ca_2d_global_ca_state"},
    )
    assert "node_2_global_ca_state" not in renderer.state_buffers
    assert renderer.state_buffers["id_ca_2d_global_ca_state"] is sentinel


def test_portable_v2_format_admission_and_object_keyed_passes():
    assert SUPPORTED_PORTABLE_FORMAT == "noisemaker-portable-effect"
    assert SUPPORTED_PORTABLE_VERSIONS == (1, 2)
    assert_supported_portable_definition({"format": "noisemaker-portable-effect", "version": 1}, "synth/a")
    assert_supported_portable_definition({"format": "noisemaker-portable-effect", "version": 2}, "synth/b")
    assert_supported_portable_definition({"name": "Legacy", "passes": []}, "synth/legacy")

    with pytest.raises(ValueError, match="unsupported portable format version"):
        assert_supported_portable_definition({"format": "noisemaker-portable-effect", "version": 3}, "synth/v3")
    with pytest.raises(ValueError, match="unsupported portable format"):
        assert_supported_portable_definition({"format": "other-format", "version": 2}, "synth/other")

    passes = normalize_passes({"main": {"program": "main", "inputs": {}}, "post": {"program": "post", "inputs": {}}})
    assert [p["program"] for p in passes] == ["main", "post"]


def test_particle_surface_forwarding_and_explicit_overrides():
    from noisemaker_cpu.renderer import _effect_step_inputs
    from noisemaker_cpu.surface import Surface

    emit_def = {
        "namespace": "render",
        "func": "pointsEmit",
        "kind": "filter",
        "textures": {"global_xyz": {"width": 4, "height": 4}},
        "params": {
            "heightTex": {"type": "surface", "default": "none"},
            "diffuseTex": {"type": "surface", "default": "none"},
        },
        "passes": [],
    }
    behave_def = {
        "namespace": "points",
        "func": "flow",
        "kind": "filter",
        "textures": {},
        "params": {
            "heightTex": {"type": "surface", "default": "inputTex"},
            "diffuseTex": {"type": "surface", "default": "none"},
        },
        "passes": [],
    }
    effects = {
        "synth/solid": {
            "namespace": "synth",
            "func": "solid",
            "kind": "generator",
            "textures": {},
            "params": {},
            "passes": [],
        },
        "render/pointsEmit": emit_def,
        "points/flow": behave_def,
    }
    plan = compile_dsl(
        "search synth, render, points\n"
        "solid().write(o1)\n"
        "solid().write(o2)\n"
        "solid().write(o3)\n"
        "solid().pointsEmit(heightTex: o1, diffuseTex: o2)"
        ".flow()"
        ".flow(heightTex: o3)"
        ".flow(heightTex: none)"
        ".flow()"
        ".write(o0)\nrender(o0)\n",
        effects,
    )
    steps = plan["chains"][3]["steps"]
    s_o1, s_o2, s_o3, s_cur = Surface(2, 2), Surface(2, 2), Surface(2, 2), Surface(2, 2)
    surfaces = {"o1": s_o1, "o2": s_o2, "o3": s_o3}
    emit_inputs = _effect_step_inputs(steps[1], s_cur, surfaces, None, effect=emit_def)
    forwarded = {k: emit_inputs[k] for k in ("heightTex", "diffuseTex") if emit_inputs.get(k) is not None}
    assert forwarded == {"heightTex": s_o1, "diffuseTex": s_o2}

    # Unspecified behavior inherits emitter heightTex/diffuseTex even over default inputTex.
    beh0 = _effect_step_inputs(steps[2], s_cur, surfaces, None, particle_surfaces=forwarded, effect=behave_def)
    assert beh0["heightTex"] is s_o1 and beh0["diffuseTex"] is s_o2
    # Explicit override replaces heightTex without mutating forwarded surfaces.
    beh1 = _effect_step_inputs(steps[3], s_cur, surfaces, None, particle_surfaces=forwarded, effect=behave_def)
    assert beh1["heightTex"] is s_o3 and beh1["diffuseTex"] is s_o2
    # Explicit none suppresses inheritance for heightTex while keeping diffuseTex.
    beh2 = _effect_step_inputs(steps[4], s_cur, surfaces, None, particle_surfaces=forwarded, effect=behave_def)
    assert "heightTex" not in beh2 and beh2["diffuseTex"] is s_o2
    # Sibling after override still inherits emitter's original heightTex.
    beh3 = _effect_step_inputs(steps[5], s_cur, surfaces, None, particle_surfaces=forwarded, effect=behave_def)
    assert beh3["heightTex"] is s_o1 and beh3["diffuseTex"] is s_o2
