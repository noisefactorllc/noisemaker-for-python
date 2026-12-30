"""Contract tests for 2.x language, integer math, Portable v2 admission, and state isolation."""

from __future__ import annotations

import math

import pytest

from noisemaker_cpu import legacy_1x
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
    _inherit_volume_size,
    _meta,
    coerce_discrete_int,
    render_dsl,
)
from transpiler.preprocess import compute_include_digest, expand_includes_with_deps, normalize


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
    import os

    # Real tracked shared/hash.glsl file expands cleanly and produces nm-include-v1 digest.
    hash_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "src", "noisemaker_cpu", "shaders", "shared", "hash.glsl")
    )
    assert os.path.isfile(hash_path)

    builtin_src = (
        "#version 300 es\n"
        "// #include \"shared/commented_line.glsl\"\n"
        "/*\n#include \"shared/commented_block.glsl\"\n*/\n"
        '#include "shared/hash.glsl"\n'
        "void main() { uint x = nm_hash_u32(42u); }\n"
    )
    builtin_res = normalize(builtin_src)
    assert builtin_res["source"].count("uint nm_hash_u32(uint u)") == 1
    assert "uvec3 nm_pcg3d(uvec3 v)" in builtin_res["source"]
    assert "#include" not in builtin_res["source"]

    _exp1, deps1 = expand_includes_with_deps(builtin_src)
    assert "shared/hash.glsl" in deps1
    dig1 = compute_include_digest("test/eff:main", builtin_src, deps1)
    _exp2, deps2 = expand_includes_with_deps(
        builtin_src, includes={"shared/hash.glsl": "// changed\nfloat f() { return 1.0; }\n"}
    )
    dig2 = compute_include_digest("test/eff:main", builtin_src, deps2)
    assert dig1 != dig2

    # Fixed cross-engine nm-include-v1 digest vector (u64be length framing).
    vec_entry = '#include "shared/hash.glsl"\nvoid main(){}\n'
    vec_dep = "uint h(){return 1u;}\n"
    _vexp, vdeps = expand_includes_with_deps(vec_entry, includes={"shared/hash.glsl": vec_dep})
    assert compute_include_digest("glsl/main.glsl", vec_entry, vdeps) == (
        "d70f5102b3651409f6b64e5d6c92c6db88333a75576b16ececebbe3824efb5f0"
    )

    # Duplicate #include fails closed with duplicate-include.
    dup_src = '#include "shared/hash.glsl"\n#include "shared/hash.glsl"\nvoid main() {}\n'
    with pytest.raises(ValueError, match="duplicate-include"):
        normalize(dup_src)

    includes = {
        "shared/hash.glsl": "uint nm_pcg(uint v) { return v * 747796405u + 2891336453u; }\n",
        "shared/a.glsl": '#include "shared/b.glsl"\n',
        "shared/b.glsl": '#include "shared/a.glsl"\n',
        "shared/ver.glsl": "#version 300 es\nfloat x;\n",
    }
    src = '#version 300 es\n#include "shared/hash.glsl"\nvoid main() { uint x = nm_pcg(1u); }\n'
    result = normalize(src, includes=includes)
    assert "uint nm_pcg(uint v)" in result["source"]
    assert "#include" not in result["source"]

    with pytest.raises(FileNotFoundError, match=r"shared/missing\.glsl"):
        normalize('#include "shared/missing.glsl"\nvoid main() {}\n', includes=includes)

    with pytest.raises(ValueError, match=r"[Cc]yclic"):
        normalize('#include "shared/a.glsl"\nvoid main() {}\n', includes=includes)

    with pytest.raises(ValueError, match=r"#version"):
        normalize('#include "shared/ver.glsl"\nvoid main() {}\n', includes=includes)

    for bad in (
        '#include "../shared/hash.glsl"\nvoid main() {}\n',
        '#include "other/hash.glsl"\nvoid main() {}\n',
        "#include <shared/hash.glsl>\nvoid main() {}\n",
        '#include "shared/hash.glsl" extra\nvoid main() {}\n',
        '#include "shared/hash.glsl" // trailing\nvoid main() {}\n',
        '#include "shared/hash.glsl" /* trailing */\nvoid main() {}\n',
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

    # A declared clamp bound is read through the same finite-number contract:
    # an unusable bound must not leak the interpreter's ValueError
    # ('cannot convert float NaN to integer') or OverflowError out of the
    # coercion, and must not raise the value's ParameterRangeError either.
    for unusable in (math.nan, math.inf, -math.inf, 10**400):
        with pytest.raises(TypeError):
            coerce_discrete_int(0, min_val=unusable, max_val=10, clamp=True, name="speed")
        with pytest.raises(TypeError):
            coerce_discrete_int(0, min_val=-10, max_val=unusable, clamp=True, name="speed")
    assert coerce_discrete_int(0, min_val=5, max_val=9, clamp=True, name="speed") == 5


@pytest.mark.parametrize(
    ("pragma", "expected_version", "expected_precision", "resolved_version", "revision"),
    [
        ("shaders 1", "1", "major", "1.5.48", "8fe30fe6729f520fbb06951d0df7c2b86c2583c2"),
        ("shaders 1.0", "1.0", "minor", "1.0.359", "bd38cd7f91caab0914711022da72b24526640a16"),
        ("shaders 1.0.353", "1.0.353", "patch", "1.0.353", "7c1ec2270057f89981b336aebad505fad351bc63"),
    ],
)
def test_shaders_pragma_parses_all_precisions_and_reaches_compiled_plan(
    pragma, expected_version, expected_precision, resolved_version, revision
):
    src = f"search synth, filter\n{pragma}\nnoise(seed: 7).blur().write(o0)\nrender(o0)\n"
    ast = parse_dsl(src)
    assert ast["shaders"] is not None
    assert ast["shaders"]["version"] == expected_version
    assert ast["shaders"]["precision"] == expected_precision

    plan = compile_dsl(src, _meta()["effects"])
    assert plan["shaders"]["version"] == expected_version
    assert plan["shaders"]["precision"] == expected_precision
    assert plan["legacy_1x"] is True
    assert plan["shaders_edition"]["resolved_version"] == resolved_version
    assert plan["shaders_edition"]["revision"] == revision

    rendered = render_dsl(src, width=6, height=6)
    rgba = rendered.to_rgba8()
    assert len(rgba) == 6 * 6 * 4
    assert len(set(rgba)) > 4


def test_immutable_legacy_1x_editions_are_independent_and_differentiate_pixels():
    import os
    import re

    legacy_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "src", "noisemaker_cpu", "legacy_1x.py")
    )
    with open(legacy_path, encoding="utf-8") as f:
        legacy_src = f.read()
    assert not re.search(r"""['"/]bundle['"/]""", legacy_src)

    eds = {ver: legacy_1x.resolve(ver) for ver in ("1", "1.0", "1.0.353")}
    assert len({e["revision"] for e in eds.values()}) == 3
    assert len({e["source_manifest_digest"] for e in eds.values()}) == 3
    assert len({e["kernel_files"]["render/renderLandscape3d:landscape"] for e in eds.values()}) == 3
    assert (
        eds["1.0"]["kernel_files"]["synth3d/heightmap3d:precompute"]
        != eds["1.0.353"]["kernel_files"]["synth3d/heightmap3d:precompute"]
    )
    assert eds["1.0"]["effects"]["render/render3d"]["passes"][0]["inputs"].get("analyticalGeo") == "inputGeo"
    assert "analyticalGeo" not in eds["1"]["effects"]["render/render3d"]["passes"][0]["inputs"]

    terrain_10 = render_dsl(
        "search synth, synth3d, render\nshaders 1.0\nnoise(seed: 3).write(o0)\n"
        "heightmap3d(heightTex: read(o0), tex: read(o0), volumeSize: x16).renderLandscape3d(zoom: 1.4).write(o1)\n"
        "render(o1)\n",
        width=16,
        height=8,
    ).to_rgba8()
    terrain_10353 = render_dsl(
        "search synth, synth3d, render\nshaders 1.0.353\nnoise(seed: 3).write(o0)\n"
        "heightmap3d(heightTex: read(o0), tex: read(o0), volumeSize: x16).renderLandscape3d(zoom: 1.4).write(o1)\n"
        "render(o1)\n",
        width=16,
        height=8,
    ).to_rgba8()
    assert len(terrain_10) == 16 * 8 * 4
    assert len(terrain_10353) == 16 * 8 * 4
    assert terrain_10 != terrain_10353

    # Fail closed on missing/disabled provider or unknown 1.x version.
    with pytest.raises(DslError):
        compile_dsl(
            "search synth\nshaders 1\nsolid().write(o0)\nrender(o0)\n",
            _meta()["effects"],
            {"legacy_shaders_provider": None},
        )
    with pytest.raises(DslError):
        compile_dsl("search synth\nshaders 1.99.999\nsolid().write(o0)\nrender(o0)\n", _meta()["effects"])
    with pytest.raises(ValueError):
        render_dsl(
            "search synth\nshaders 1\nsolid().write(o0)\nrender(o0)\n",
            width=4,
            height=4,
            legacy_shaders_provider=None,
        )


def test_shaders_pragma_enforces_1x_version_and_placement():
    # A multi-digit version component is a valid 1.x spelling at parse time
    # (precision is decided by the number of parts alone); only the edition
    # lookup is what refuses it later, so the parser must not reject it here.
    wide = parse_dsl("search synth\nshaders 1.123456789012345678\nnoise().write(o0)\n")
    assert wide["shaders"]["version"] == "1.123456789012345678"
    assert wide["shaders"]["precision"] == "minor"
    assert parse_dsl("search synth\nshaders 1.0.1234\nnoise().write(o0)\n")["shaders"]["precision"] == "patch"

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


@pytest.mark.parametrize(
    ("src", "line", "column", "fragment"),
    [
        ("shaders 99", 2, 9, "The shaders version '99' must be a 1.x version"),
        ("shaders version", 2, 9, "The shaders version must be a 1.x version"),
        ("shaders 1", 1, 1, "'shaders' directive must follow the search directive"),
        ("shaders 1.0 .353", 2, 13, "Unexpected token '.353' in shaders directive"),
        ("shaders 1", 3, 1, "'shaders' directive must appear before other statements"),
    ],
)
def test_shaders_directive_failures_report_p014(src, line, column, fragment):
    program = f"search synth\n{src}\nnoise().write(o0)" if line == 2 else (
        f"{src}\nsearch synth\nnoise().write(o0)" if column == 1 and line == 1
        else f"search synth\nnoise().write(o0)\n{src}\nrender(o0)\n"
    )
    with pytest.raises(DslError) as exc:
        parse_dsl(program)
    assert (exc.value.code, exc.value.line, exc.value.column) == ("P014", line, column)
    assert fragment in str(exc.value)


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


def test_inline_3d_generator_isolates_volume_size_on_2x():
    from noisemaker_cpu.surface import Surface

    vol_gen = {
        "domain": "volume-generator",
        "params": {"volumeSize": {"type": "int", "default": 16}},
    }
    vol_flt = {
        "domain": "volume-filter",
        "params": {"volumeSize": {"type": "int", "default": 16}},
    }
    upstream = {"volume": Surface(32, 32 * 32)}
    assert _inherit_volume_size(vol_gen, {"volumeSize": 16}, upstream)["volumeSize"] == 16
    assert _inherit_volume_size(vol_flt, {"volumeSize": 16}, upstream)["volumeSize"] == 32


def test_element_id_grammar_s010_dot_keys_and_invocation_local_renderer():
    effects = _mini_effects()
    plan = compile_dsl(
        'search synth\ncellularAutomata(_id: "ca_2d").write(o0)\nrender(o0)\n',
        effects,
    )
    step = plan["chains"][0]["steps"][0]
    assert step["element_id"] == "ca_2d"
    assert step["state_key"] == "id_ca_2d@synth.cellularAutomata"

    renderer = CpuRenderer()
    assert renderer.key_of(step, 0) == "id_ca_2d@synth.cellularAutomata"
    assert renderer.state_keys_of(step, 0, effects["synth/cellularAutomata"]) == {
        "global_ca_state": "id_ca_2d@synth.cellularAutomata_global_ca_state"
    }
    assert not hasattr(renderer, "state_buffers")
    assert not hasattr(renderer, "move_state")

    unkeyed = {"kind": "effect", "effect_id": "synth/cellularAutomata", "params": {}, "surfaces": {}}
    assert renderer.key_of(unkeyed, 2) == "node_2"
    assert renderer.state_keys_of(unkeyed, 2, effects["synth/cellularAutomata"]) == {
        "global_ca_state": "node_2_global_ca_state"
    }

    # Duplicate _id emits S010 warning, falls back to positional key, and compiles.
    dup_plan = compile_dsl(
        'search synth, filter\nnoise(_id: "dup").blur(_id: "dup").write(o0)\nrender(o0)\n',
        effects,
    )
    assert dup_plan["chains"][0]["steps"][0]["element_id"] == "dup"
    assert "element_id" not in dup_plan["chains"][0]["steps"][1]
    s010 = [d for d in dup_plan["diagnostics"] if d["code"] == "S010" and d["severity"] == "warning"]
    assert len(s010) == 1

    # Grammar ^[A-Za-z][A-Za-z0-9_]*$: invalid _id fails with S001.
    for bad_id in ('""', "42", '"_leading"', '"9digit"', '"bad-dash"'):
        with pytest.raises(DslError, match="S001"):
            compile_dsl(f"search synth\nnoise(_id: {bad_id}).write(o0)\nrender(o0)\n", effects)


def test_portable_v2_format_admission_and_object_keyed_passes():
    assert SUPPORTED_PORTABLE_FORMAT == "noisemaker-portable-effect"
    assert SUPPORTED_PORTABLE_VERSIONS == (2,)
    assert_supported_portable_definition({"format": "noisemaker-portable-effect", "version": 2}, "synth/b")
    assert_supported_portable_definition({"name": "Legacy", "passes": []}, "synth/legacy")
    # Legacy non-portable definitions omitting `format` pass even with unrelated `version` metadata.
    assert_supported_portable_definition({"name": "LegacyWithVersion", "version": 1, "passes": []}, "synth/legacy_v1")

    for bad_ver in (1, 3):
        with pytest.raises(ValueError, match="unsupported portable format version"):
            assert_supported_portable_definition(
                {"format": "noisemaker-portable-effect", "version": bad_ver}, f"synth/v{bad_ver}"
            )
    with pytest.raises(ValueError, match="unsupported portable format"):
        assert_supported_portable_definition({"format": None, "version": 2}, "synth/null_fmt")
    with pytest.raises(ValueError, match="unsupported portable format"):
        assert_supported_portable_definition({"format": "other-format", "version": 2}, "synth/other")

    # Authoritative tiling-spec and loopLevel validation.
    assert_supported_portable_definition(
        {
            "format": "noisemaker-portable-effect",
            "version": 2,
            "tiling": "overlap",
            "samplingRadius": {
                "max": [
                    {"px": 4, "renderScale": True},
                    {"param": "radius", "scale": 1.5, "add": 1, "min": 0, "max": 16, "abs": True, "renderScale": True},
                ]
            },
            "loopLevel": "noise",
            "globals": {"radius": {"type": "float", "default": 2}},
        },
        "user/ok_overlap",
    )
    assert_supported_portable_definition(
        {"format": "noisemaker-portable-effect", "version": 2, "tiling": "none", "tilingReason": "stateful", "loopLevel": "exact"},
        "user/ok_none",
    )
    for label, extra in (
        ("invalid tiling", {"tiling": "seamless"}),
        ("overlap missing samplingRadius", {"tiling": "overlap"}),
        ("overlap with tilingReason", {"tiling": "overlap", "samplingRadius": 1, "tilingReason": "nope"}),
        ("overlap negative radius", {"tiling": "overlap", "samplingRadius": -1}),
        ("overlap empty radius object", {"tiling": "overlap", "samplingRadius": {}}),
        ("overlap mixed px/param", {"tiling": "overlap", "globals": {"r": {"type": "float"}}, "samplingRadius": {"px": 2, "param": "r"}}),
        ("overlap unknown param", {"tiling": "overlap", "globals": {"r": {"type": "float"}}, "samplingRadius": {"param": "missing"}}),
        ("overlap min>max", {"tiling": "overlap", "globals": {"r": {"type": "float"}}, "samplingRadius": {"param": "r", "min": 5, "max": 2}}),
        ("overlap empty max array", {"tiling": "overlap", "samplingRadius": {"max": []}}),
        ("exact non-zero radius", {"tiling": "exact", "samplingRadius": 2}),
        ("exact with tilingReason", {"tiling": "exact", "tilingReason": "nope"}),
        ("none missing tilingReason", {"tiling": "none"}),
        ("none with samplingRadius", {"tiling": "none", "tilingReason": "stateful", "samplingRadius": 1}),
        ("samplingRadius without tiling", {"samplingRadius": 1}),
        ("invalid loopLevel", {"loopLevel": "frame"}),
    ):
        with pytest.raises(ValueError, match="user/"):
            assert_supported_portable_definition(
                {"format": "noisemaker-portable-effect", "version": 2, **extra}, f"user/{label}"
            )

    passes = normalize_passes({"main": {"program": "main", "inputs": {}}, "post": {"program": "post", "inputs": {}}})
    assert [(p["name"], p["program"]) for p in passes] == [("main", "main"), ("post", "post")]


def test_shaders_1x_overlays_caller_user_effects_without_mutating_edition():
    from noisemaker_cpu import legacy_1x

    user_fx = {
        "namespace": "user",
        "func": "customFx",
        "kind": "filter",
        "domain": "image",
        "format": "noisemaker-portable-effect",
        "version": 2,
        "params": {},
        "textures": {},
        "passes": [],
    }
    caller_effects = {"user/customFx": user_fx}
    for pragma in ("1", "1.0", "1.0.353"):
        edition = legacy_1x.resolve(pragma)
        assert "user/customFx" not in edition["effects"]
        plan = compile_dsl(
            f"search synth, user\nshaders {pragma}\nnoise(seed: 1).customFx().write(o0)\nrender(o0)\n",
            caller_effects,
        )
        assert plan["legacy_1x"] is True
        step_ids = [step["effect_id"] for step in plan["chains"][0]["steps"] if step["kind"] == "effect"]
        assert step_ids == ["synth/noise", "user/customFx"]
        assert "user/customFx" not in edition["effects"]


def test_2x_isolates_private_particle_globals_per_step_instance():
    from noisemaker_cpu import renderer as renderer_mod
    from noisemaker_cpu.iteration import cooperating_group_for, is_shared_global_texture

    effects = renderer_mod._meta()["effects"]
    flow_def = effects["points/flow"]
    render_def = effects["render/pointsRender"]
    loop_begin_def = effects["render/loopBegin"]
    loop_end_def = effects["render/loopEnd"]
    mesh_render_def = effects["render/meshRender"]

    # Native 2.x cooperatingGroups: points/flow shares xyz/vel/rgba; pointsRender reads xyz/rgba.
    for shared_name in ("global_xyz", "global_vel", "global_rgba"):
        assert is_shared_global_texture(flow_def, shared_name, legacy_1x=False) is True
    for shared_name in ("global_xyz", "global_rgba"):
        assert is_shared_global_texture(render_def, shared_name, legacy_1x=False) is True
    assert is_shared_global_texture(render_def, "global_vel", legacy_1x=False) is False
    assert is_shared_global_texture(loop_begin_def, "global_accum", legacy_1x=False) is True
    assert is_shared_global_texture(loop_end_def, "global_accum", legacy_1x=False) is True
    assert is_shared_global_texture(flow_def, "global_accum", legacy_1x=False) is False
    assert is_shared_global_texture(mesh_render_def, "global_mesh0_positions", legacy_1x=False) is True
    assert is_shared_global_texture(mesh_render_def, "global_mesh0_normals", legacy_1x=False) is True

    # Private behavior/renderer globals stay isolated per step in 2.x (shared only under shaders 1).
    for private_name in ("global_flow_base_color", "global_life_data", "global_points_trail"):
        assert is_shared_global_texture(flow_def, private_name, legacy_1x=False) is False
        assert is_shared_global_texture(render_def, private_name, legacy_1x=False) is False
        assert is_shared_global_texture(flow_def, private_name, legacy_1x=True) is True

    # Admitted Portable v2 user definition without cooperatingGroups must NOT share by coincidental name.
    user_v2_no_groups = assert_supported_portable_definition(
        {
            "id": "user/first",
            "namespace": "user",
            "func": "first",
            "format": "noisemaker-portable-effect",
            "version": 2,
            "textures": {"global_accum": {"width": "screen", "height": "screen"}},
        },
        "user/first",
    )
    for name in ("global_accum", "global_xyz", "global_mesh0_positions"):
        assert is_shared_global_texture(user_v2_no_groups, name, legacy_1x=False) is False
    user_v2_empty_groups = {**user_v2_no_groups, "cooperatingGroups": []}
    assert is_shared_global_texture(user_v2_empty_groups, "global_accum", legacy_1x=False) is False
    user_v2_explicit = {
        **user_v2_no_groups,
        "cooperatingGroups": [{"group": "loop", "role": "writer", "resources": {"global_accum": "write"}}],
    }
    assert cooperating_group_for(user_v2_explicit, "global_accum")["group"] == "loop"
    assert is_shared_global_texture(user_v2_explicit, "global_accum", legacy_1x=False) is True
    assert is_shared_global_texture(user_v2_explicit, "global_xyz", legacy_1x=False) is False

    # Native 2.x render/points definitions carrying 2.x metadata (format/tiling/loopLevel) and
    # unrelated namespaces never infer legacy groups without explicit cooperatingGroups.
    for non_inferred in (
        {"namespace": "filter", "func": "custom", "textures": {"global_accum": {}}},
        {"namespace": "render", "func": "v2Loop", "loopRole": "begin", "format": "noisemaker-portable-effect", "version": 2},
        {"namespace": "points", "func": "v2Flow", "tiling": "none", "tilingReason": "stateful"},
        {"namespace": "render", "func": "v2Render", "loopLevel": "noise"},
    ):
        assert is_shared_global_texture(non_inferred, "global_accum", legacy_1x=False) is False
        assert is_shared_global_texture(non_inferred, "global_xyz", legacy_1x=False) is False

    explicit_def = {
        "cooperatingGroups": [
            {"group": "particles", "role": "reader-writer", "resources": {"global_xyz": "read-write"}}
        ]
    }
    assert cooperating_group_for(explicit_def, "global_xyz")["group"] == "particles"
    assert is_shared_global_texture(explicit_def, "global_xyz", legacy_1x=False) is True
    assert is_shared_global_texture(explicit_def, "global_flow_base_color", legacy_1x=False) is False

    # End-to-end 2.x iteration group: two flow() and two pointsRender() steps share
    # global_xyz/vel/rgba while keeping distinct global_flow_base_color & global_points_trail surfaces.
    records: list[tuple[str, dict[str, int], dict[str, int]]] = []
    orig_render_once = renderer_mod._render_effect_once

    def spy_render_once(effect_id, params=None, inputs=None, *args, attachments=None, **kwargs):
        before = {k: id(v) for k, v in attachments.items()} if attachments is not None else None
        res = orig_render_once(effect_id, params, inputs, *args, attachments=attachments, **kwargs)
        if attachments is not None:
            after = {k: id(v) for k, v in attachments.items()}
            records.append((effect_id, before, after))
        return res

    renderer_mod._render_effect_once = spy_render_once
    try:
        out = renderer_mod.render_dsl(
            "search synth, render, points\n"
            "noise(seed: 1, speed: 0).pointsEmit(stateSize: 64, iterationCount: 2)"
            ".flow().flow().pointsRender().pointsRender().write(o0)\n"
            "render(o0)\n",
            width=8,
            height=8,
            seed=1,
            time=0.0,
        )
    finally:
        renderer_mod._render_effect_once = orig_render_once

    assert out.width == 8 and out.height == 8
    # 2 frames x 5 steps (pointsEmit, flow#1, flow#2, pointsRender#1, pointsRender#2)
    assert len(records) == 10
    _, f0_flow1_in, f0_flow1_out = records[1]
    _, f0_flow2_in, f0_flow2_out = records[2]
    _, f0_pr1_in, f0_pr1_out = records[3]
    _, f0_pr2_in, f0_pr2_out = records[4]
    _, f1_flow1_in, _ = records[6]
    _, f1_flow2_in, _ = records[7]
    _, f1_pr1_in, _ = records[8]
    _, f1_pr2_in, _ = records[9]
    # Shared particle state threads across steps: flow#2 receives flow#1's written global_xyz.
    assert f0_flow2_in["global_xyz"] == f0_flow1_out["global_xyz"]
    assert f0_pr1_in["global_xyz"] == f0_flow2_out["global_xyz"]
    # Private behavior/renderer globals stay isolated per step on frame 0 and persist per step on frame 1.
    assert "global_flow_base_color" not in f0_flow1_in
    assert "global_flow_base_color" not in f0_flow2_in
    assert f0_flow1_out["global_flow_base_color"] != f0_flow2_out["global_flow_base_color"]
    assert f1_flow1_in["global_flow_base_color"] == f0_flow1_out["global_flow_base_color"]
    assert f1_flow2_in["global_flow_base_color"] == f0_flow2_out["global_flow_base_color"]
    assert "global_points_trail" not in f0_pr1_in
    assert "global_points_trail" not in f0_pr2_in
    assert f0_pr1_out["global_points_trail"] != f0_pr2_out["global_points_trail"]
    assert f1_pr1_in["global_points_trail"] == f0_pr1_out["global_points_trail"]
    assert f1_pr2_in["global_points_trail"] == f0_pr2_out["global_points_trail"]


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
        "synth/noise": {
            "namespace": "synth",
            "func": "noise",
            "kind": "generator",
            "textures": {},
            "params": {"seed": {"type": "int", "default": 1}},
            "passes": [],
        },
        "render/pointsEmit": emit_def,
        "points/flow": behave_def,
    }
    plan = compile_dsl(
        "search synth, render, points\n"
        "noise(seed: 1).write(o1)\n"
        "noise(seed: 2).write(o2)\n"
        "noise(seed: 3).write(o3)\n"
        "noise(seed: 4).pointsEmit(heightTex: o1, diffuseTex: o2)"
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


def test_2x_program_camera_statement_and_migration_directive():
    effects = _meta()["effects"]
    plan = compile_dsl(
        "search synth, synth3d, render\n"
        "migration 9\n"
        "camera(pos: [0, 0, 2], target: [0, 0, 0], up: [0, 1, 0], fov: 60, height: 2)\n"
        "solid().write(o0)\n"
        "render(o0)\n",
        effects,
    )
    assert plan["migration"] == 9
    assert plan["camera"]["source"] == "statement"
    assert plan["camera"]["fields"]["pos"] == [0, 0, 2]
    assert plan["camera"]["fields"]["fov"] == 60
    assert plan["camera"]["bound"] == []

    # Bound vec3 component and bound scalar field in camera().
    bound_plan = compile_dsl(
        "search synth\n"
        "camera(pos: vec3(0, osc(), 4), fov: osc())\n"
        "solid().write(o0)\n"
        "render(o0)\n",
        effects,
    )
    assert set(bound_plan["camera"]["bound"]) == {"pos", "fov"}

    # Duplicate camera() declarations, positional args, unknown keys, and degenerate poses fail closed.
    for bad in (
        "search synth\ncamera(fov: 50)\ncamera(fov: 60)\nsolid().write(o0)\nrender(o0)\n",
        "search synth\ncamera(60)\nsolid().write(o0)\nrender(o0)\n",
        "search synth\ncamera(bogus: 1)\nsolid().write(o0)\nrender(o0)\n",
        "search synth\ncamera(pos: [1, 2, 3], target: [1, 2, 3])\nsolid().write(o0)\nrender(o0)\n",
        "search synth\ncamera(fov: 180)\nsolid().write(o0)\nrender(o0)\n",
        "search synth\ncamera(near: 10, far: 5)\nsolid().write(o0)\nrender(o0)\n",
        "search synth\nmigration 0\nsolid().write(o0)\nrender(o0)\n",
    ):
        with pytest.raises(DslError):
            compile_dsl(bad, effects)


def test_2x_fixed_step_iteration_time_and_animated_image_grouping():
    from noisemaker_cpu.iteration import compute_iteration_groups, iteration_time

    # 2.x snaps to the 600-tick grid; legacy 1.x subtracts directly.
    assert iteration_time(0.25, 0, legacy_1x=False) == 150 / 600
    assert iteration_time(0.25, 1, legacy_1x=False) == 149 / 600
    assert iteration_time(0.0, 1, legacy_1x=False) == 599 / 600
    assert abs(iteration_time(0.2505, 0, legacy_1x=False) - 150 / 600) < 1e-12
    assert abs(iteration_time(0.2505, 0, legacy_1x=True) - 0.2505) < 1e-12

    effects = _meta()["effects"]
    plan = compile_dsl(
        "search synth, filter\nnoise(seed: 1).motionBlur(iterationCount: 2).write(o0)\nrender(o0)\n",
        effects,
    )
    steps = plan["chains"][0]["steps"]
    groups_2x = compute_iteration_groups(steps, effects, legacy_1x=False)
    assert groups_2x[0]["iterated"] is True
    assert [s["effect_id"] for s in groups_2x[0]["steps"]] == ["synth/noise", "filter/motionBlur"]
    groups_1x = compute_iteration_groups(steps, effects, legacy_1x=True)
    assert groups_1x[0]["iterated"] is False
    assert [s["effect_id"] for s in groups_1x[0]["steps"]] == ["synth/noise"]
    assert groups_1x[1]["iterated"] is True
    assert [s["effect_id"] for s in groups_1x[1]["steps"]] == ["filter/motionBlur"]


def test_2x_lighting_explicit_heighttex_overrides_implicit_chain_input():
    # 490dc2b9 / 16120fa6: filter/lighting heightTex must route an explicit
    # read(o1) through the real DSL graph, beating the implicit "@current"
    # chain input.
    effects = _meta()["effects"]
    plan = compile_dsl(
        "search synth, filter\n"
        "noise().write(o1)\n"
        "read(o1).lighting(heightTex: read(o0)).write(o0)\n"
        "render(o0)\n",
        effects,
    )
    assert plan["migration"] is None
    step = plan["chains"][1]["steps"][1]
    assert step["effect_id"] == "filter/lighting"
    assert step["surfaces"] == {"heightTex": ("surface", "o0")}
    assert step["explicit_params"] == ["heightTex"]

    # Without the explicit argument the same call keeps the implicit chain input.
    implicit = compile_dsl(
        "search synth, filter\n"
        "noise().write(o1)\n"
        "read(o1).lighting().write(o0)\n"
        "render(o0)\n",
        effects,
    )
    assert implicit["chains"][1]["steps"][1]["surfaces"] == {"heightTex": "@current"}

    # The deprecated heightMap alias binds the same heightTex surface.
    alias = compile_dsl(
        "search synth, filter\n"
        "noise().write(o1)\n"
        "read(o1).lighting(heightMap: read(o2)).write(o0)\n"
        "render(o0)\n",
        effects,
    )
    assert alias["chains"][1]["steps"][1]["surfaces"] == {"heightTex": ("surface", "o2")}
