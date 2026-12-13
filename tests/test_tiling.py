"""Tiling runtime helpers: sampling-radius evaluation and clamped tile layout."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from noisemaker_cpu.tiling import (
    TilingRangeError,
    _format_diagnostic_value,
    compute_clamped_tile_layout,
    compute_program_overlap,
    evaluate_sampling_radius,
    infer_effect_tiling_restrictions,
)

GOLDENS = json.loads((Path(__file__).parent / "data" / "tiling-goldens.json").read_text(encoding="utf-8"))
NUMBER_FORMAT_GOLDENS = json.loads(
    (Path(__file__).parent / "data" / "number-format-goldens.json").read_text(encoding="utf-8")
)


def _expected(value):
    if value == "Infinity":
        return math.inf
    if value == "-Infinity":
        return -math.inf
    return value


def _decode_args(args):
    decoded = []
    for value in args:
        if value == "Infinity":
            decoded.append(math.inf)
        elif value == "-Infinity":
            decoded.append(-math.inf)
        elif value == "NaN":
            decoded.append(math.nan)
        else:
            decoded.append(value)
    return decoded


@pytest.mark.parametrize("case", GOLDENS["radius"], ids=[c["name"] for c in GOLDENS["radius"]])
def test_evaluate_sampling_radius_matches_reference(case):
    options = dict(case["options"])
    options["globals"] = case["globals"]
    actual = evaluate_sampling_radius(case["spec"], case["values"], options)
    expected = _expected(case["result"])
    if isinstance(expected, float) and math.isinf(expected):
        assert math.isinf(actual) and (actual > 0) == (expected > 0)
    else:
        assert actual == expected


@pytest.mark.parametrize("case", GOLDENS["layout"], ids=[c["name"] for c in GOLDENS["layout"]])
def test_compute_clamped_tile_layout_matches_reference(case):
    assert compute_clamped_tile_layout(*_decode_args(case["args"])) == case["result"]


@pytest.mark.parametrize("case", GOLDENS["errors"], ids=[c["name"] for c in GOLDENS["errors"]])
def test_compute_clamped_tile_layout_rejects_like_reference(case):
    with pytest.raises(ValueError) as excinfo:
        compute_clamped_tile_layout(*_decode_args(case["args"]))
    assert str(excinfo.value) == case["error"]


@pytest.mark.parametrize(
    "case",
    NUMBER_FORMAT_GOLDENS["cases"],
    ids=[f"{index}:{c['text']}" for index, c in enumerate(NUMBER_FORMAT_GOLDENS["cases"])],
)
def test_diagnostic_numbers_format_like_ecmascript(case):
    assert _format_diagnostic_value(case["value"]) == case["text"]


def test_tile_layout_covers_the_frame_without_gaps():
    tiles = compute_clamped_tile_layout(10, 9, 4, 4, 1)
    for tile in tiles:
        assert tile["offsetX"] + tile["renderWidth"] <= 10
        assert tile["offsetY"] + tile["renderHeight"] <= 9
        assert tile["cropX"] == tile["regionX"] - tile["offsetX"]
        assert tile["cropY"] == tile["regionY"] - tile["offsetY"]
    covered = {(tile["regionX"], tile["regionY"]) for tile in tiles}
    assert covered == {(x, y) for y in (0, 4, 8) for x in (0, 4, 8)}


def test_sampling_radius_sum_of_overlap_and_param_is_bounded():
    globals_map = {"radius": {"type": "float", "min": 0, "max": 8, "default": 4}}
    spec = {"sum": [{"px": 1}, {"param": "radius"}]}
    assert evaluate_sampling_radius(spec, {"radius": 6}, {"globals": globals_map}) == 7


def _overlap_options():
    effects = {
        "synth/blur": {"tiling": "overlap", "samplingRadius": {"px": 4}},
        "synth/solid": {"tiling": "exact"},
        "synth/feedback": {"tiling": "none", "tilingReason": "reads previous-frame feedback"},
    }
    return {"getEffect": effects.get}


def _plan(*steps, final=0, write="o0", render="o0"):
    return {"render": render, "plans": [{"chain": list(steps), "final": final, "write": write}]}


def test_program_overlap_single_overlap_effect():
    result = compute_program_overlap(_plan({"temp": 0, "op": "synth/blur", "args": {}}), _overlap_options())
    assert result["canTile"] is True
    assert result["overlap"] == 4
    assert result["blockers"] == []


def test_program_overlap_accumulates_across_chain():
    steps = [{"temp": 0, "op": "synth/blur", "args": {}}, {"temp": 1, "op": "synth/blur", "args": {}, "from": 0}]
    result = compute_program_overlap(_plan(*steps, final=1), _overlap_options())
    assert result["canTile"] is True
    assert result["overlap"] == 8


def test_program_overlap_none_mode_blocks():
    result = compute_program_overlap(_plan({"temp": 0, "op": "synth/feedback", "args": {}}), _overlap_options())
    assert result["canTile"] is False
    assert "reads previous-frame feedback" in result["blockers"][0]["reason"]


def test_program_overlap_unknown_effect_blocks():
    result = compute_program_overlap(_plan({"temp": 0, "op": "synth/missing", "args": {}}), _overlap_options())
    assert result["canTile"] is False
    assert "unknown effect" in result["blockers"][0]["reason"]


def test_program_overlap_legacy_pragma_blocks():
    result = compute_program_overlap("shaders 1.4.0\nsearch o0", {})
    assert result["canTile"] is False
    assert result["overlap"] is None


def test_program_overlap_plan_tail_without_render():
    compiled = {"plans": [{"chain": [{"temp": 0, "op": "synth/blur", "args": {}}], "final": 0}]}
    result = compute_program_overlap(compiled, _overlap_options())
    assert result["canTile"] is True
    assert result["overlap"] == 4


def test_program_overlap_unwritten_render_blocks():
    compiled = {
        "render": "o1",
        "plans": [{"chain": [{"temp": 0, "op": "synth/solid", "args": {}}], "final": 0, "write": "o0"}],
    }
    result = compute_program_overlap(compiled, _overlap_options())
    assert result["canTile"] is False
    assert "never written" in result["blockers"][0]["reason"]


_UNDEFINED = object()


def _decode_golden_value(value):
    if isinstance(value, list):
        return [_decode_golden_value(item) for item in value]
    if not isinstance(value, dict):
        return value
    if value.get("__undefined__") is True:
        return _UNDEFINED
    if value.get("__null__") is True:
        return None
    return {key: _decode_golden_value(item) for key, item in value.items() if item != {"__undefined__": True}}


def test_infer_restrictions_matches_goldens():
    data = json.loads((Path(__file__).parent / "data" / "tiling-restriction-goldens.json").read_text(encoding="utf-8"))
    for case in data["cases"]:
        result = infer_effect_tiling_restrictions(_decode_golden_value(case["def"]))
        assert result["requiresNone"] is case["result"]["requiresNone"], case["name"]
        assert result["reasons"] == case["result"]["reasons"], case["name"]


def test_program_overlap_scene_missing_ast_blocks():
    options = {**_overlap_options(), "compileScene": lambda program: {"nodes": []}}
    compiled = _plan({"temp": 0, "op": "_scene.scene", "scene": True, "args": {}})
    result = compute_program_overlap(compiled, options)
    assert result["canTile"] is False
    assert result["blockers"][0]["reason"] == "scene() step is missing AST metadata"


def test_program_overlap_unknown_scene_step_blocks():
    compiled = _plan({"temp": 0, "op": "_scene.other", "scene": True, "args": {}})
    result = compute_program_overlap(compiled, _overlap_options())
    assert result["canTile"] is False
    assert result["blockers"][0]["reason"] == "unknown scene step '_scene.other'"


def test_program_overlap_duplicate_scene_blocks():
    steps = [
        {"temp": 0, "op": "_scene.scene", "scene": True, "args": {"_ast": {"type": "Scene"}}},
        {"temp": 1, "op": "_scene.scene", "scene": True, "args": {"_ast": {"type": "Scene"}}, "from": 0},
    ]
    options = {**_overlap_options(), "compileScene": lambda program: {"nodes": []}}
    result = compute_program_overlap(_plan(*steps, final=1), options)
    assert result["canTile"] is False
    assert any(blocker["reason"] == "Only one scene() per program is supported" for blocker in result["blockers"])


def test_program_overlap_scene_compile_failure_blocks():
    def _boom(program):
        raise RuntimeError("scene compile exploded")

    options = {**_overlap_options(), "compileScene": _boom}
    compiled = _plan({"temp": 0, "op": "_scene.scene", "scene": True, "args": {"_ast": {"type": "Scene"}}})
    result = compute_program_overlap(compiled, options)
    assert result["canTile"] is False
    assert result["blockers"][0]["reason"] == "scene compile exploded"


def test_program_overlap_empty_program_uses_plan_tails():
    compiled = {"plans": [{"chain": [{"temp": 0, "op": "synth/blur", "args": {}}], "final": 0}]}
    result = compute_program_overlap(compiled, _overlap_options())
    assert result["canTile"] is True
    assert result["overlap"] == 4


def test_clamped_tile_layout_raises_range_error():
    with pytest.raises(TilingRangeError):
        compute_clamped_tile_layout(0, 10, 10, 10, 0)
    assert issubclass(TilingRangeError, ValueError)


OVERLAP_GOLDENS = json.loads((Path(__file__).parent / "data" / "overlap-goldens.json").read_text(encoding="utf-8"))

_OVERLAP_EFFECTS = {
    "synth/blur": {"tiling": "overlap", "samplingRadius": {"px": 4}},
    "synth/scale": {"tiling": "overlap", "samplingRadius": {"px": 2, "renderScale": True}},
    "synth/solid": {"tiling": "exact"},
    "synth/none": {"tiling": "none", "tilingReason": "reads the previous frame"},
    "synth/persistent": {"tiling": "overlap", "samplingRadius": {"px": 1}, "textures": {"state": {"persistent": True}}},
    "synth/feedback": {"tiling": "overlap", "samplingRadius": {"px": 1}, "passes": [{"inputs": {"prev": "feedback"}}]},
}


@pytest.mark.parametrize("case", OVERLAP_GOLDENS["cases"], ids=lambda case: case["name"])
def test_program_overlap_matches_reference_goldens(case):
    options = {"getEffect": _OVERLAP_EFFECTS.get, **(case["options"] or {})}
    assert compute_program_overlap(case["compiled"], options) == case["result"]


def test_default_compile_accepts_dsl_source():
    source = "search synth, filter\nnoise(seed: 1, ridges: true).feedback(iterationCount: 2).write(o0)\nrender(o0)\n"
    result = compute_program_overlap(source)
    assert set(result) == {"canTile", "overlap", "blockers", "stepRadii"}
    assert result["canTile"] in (True, False)
    assert result["stepRadii"]


def test_default_lookup_resolves_bundled_effect():
    from noisemaker_cpu.tiling import _default_get_effect

    definition = _default_get_effect("synth/noise")
    assert isinstance(definition, dict)
    assert definition.get("namespace") == "synth"


def test_compiled_from_plan_keeps_surface_args_and_volume_steps():
    from noisemaker_cpu.tiling import _compiled_from_plan

    plan = {
        "render_surface": "o0",
        "diagnostics": [],
        "chains": [
            {
                "steps": [
                    {"kind": "effect", "effect_id": "synth/noise", "params": {"seed": 1}, "surfaces": {"src": "o1"}},
                    {"kind": "write3d", "volume": "vol0", "geometry": "geo0"},
                ]
            }
        ],
    }
    compiled = _compiled_from_plan(plan)
    step = compiled["plans"][0]["chain"][0]
    assert step["args"] == {"seed": 1, "src": "o1"}
    assert compiled["plans"][0]["write3d"] == {
        "tex3d": {"kind": "vol", "name": "vol0"},
        "geo": {"kind": "geo", "name": "geo0"},
    }
    assert [step["op"] for step in compiled["plans"][0]["chain"]] == ["synth/noise", "_write3d"]


def test_default_compile_inlines_chain_arguments_as_temps():
    from noisemaker_cpu.tiling import _default_compile

    source = (
        "search synth, mixer\nlet solid = #ff0000\nnoise().blendMode(tex: solid(color: solid)).write(o0)\nrender(o0)\n"
    )
    compiled = _default_compile(source)
    assert len(compiled["plans"]) == 1
    chain = compiled["plans"][0]["chain"]
    assert [step["op"] for step in chain] == ["synth/noise", "synth/solid", "mixer/blendMode", "_write"]
    assert chain[1]["args"] == {"color": [1.0, 0.0, 0.0]}
    assert chain[2]["args"] == {"blendTex": {"kind": "temp", "index": 1}}
    assert chain[3]["args"] == {"tex": {"kind": "output", "name": "o0"}}
    assert compiled["plans"][0]["final"] == 3


def test_default_compile_binds_surface_args_like_authority_plan():
    from noisemaker_cpu.tiling import _default_compile

    source = "search synth, mixer\nnoise(seed: 1).write(o0)\nnoise(seed: 2).blendMode(tex: o0).write(o1)\nrender(o1)\n"
    compiled = _default_compile(source)
    binding = compiled["plans"][1]["chain"][1]["args"]["blendTex"]
    assert binding == {"kind": "output", "name": "o0"}
    authority_shaped = {
        "render": "o1",
        "plans": [
            {"chain": [{"temp": 0, "op": "synth/noise", "args": {"seed": 1.0}}], "final": 0, "write": "o0"},
            {
                "chain": [
                    {"temp": 0, "op": "synth/noise", "args": {"seed": 2.0}},
                    {"temp": 1, "op": "mixer/blendMode", "args": {"tex": {"kind": "output", "name": "o0"}}},
                ],
                "final": 1,
                "write": "o1",
            },
        ],
    }
    assert compute_program_overlap(source) == compute_program_overlap(authority_shaped)


def test_default_compile_keeps_mid_chain_write_as_builtin_step():
    from noisemaker_cpu.tiling import _default_compile

    source = "search synth, filter\nnoise(seed: 1).write(o0).blur().write(o1)\nrender(o1)\n"
    compiled = _default_compile(source)
    chain = compiled["plans"][0]["chain"]
    assert [step["op"] for step in chain] == ["synth/noise", "_write", "filter/blur", "_write"]
    assert chain[1]["args"] == {"tex": {"kind": "output", "name": "o0"}}
    assert chain[1]["from"] == 0
    assert chain[3]["args"] == {"tex": {"kind": "output", "name": "o1"}}
    blockers = compute_program_overlap(source)["blockers"]
    assert not [entry for entry in blockers if "before it is written" in entry["reason"]]


def test_contradictory_tiling_declaration_is_rejected():
    from noisemaker_cpu.portable import _validate_tiling_and_loop

    definition = {"tiling": "none", "tilingReason": "stateful", "samplingRadius": 1}
    with pytest.raises(ValueError):
        _validate_tiling_and_loop(definition, "filter/test")


def test_surface_object_maps_reference_kinds():
    from noisemaker_cpu.tiling import _surface_object

    assert _surface_object("o3") == {"kind": "output", "name": "o3"}
    assert _surface_object("vol1") == {"kind": "vol", "name": "vol1"}
    assert _surface_object("oddName") is None
    assert _surface_object("none") == {"kind": "output", "name": "none"}


def test_write_to_none_keeps_its_step():
    from noisemaker_cpu.tiling import _append_chain_steps

    chain = []
    _append_chain_steps(chain, [{"kind": "write", "surface": "none"}], {})
    assert chain[-1]["args"]["tex"] == {"kind": "output", "name": "none"}


def test_write_to_invalid_surface_is_rejected():
    from noisemaker_cpu.tiling import _append_chain_steps

    with pytest.raises(ValueError, match="valid surface reference"):
        _append_chain_steps([], [{"kind": "write", "surface": "oddName"}], {})


def test_draw_op_origin_validation():
    from noisemaker_cpu.dsl.error import DslError
    from noisemaker_cpu.dsl.migration_entries import is_valid_draw_origin
    from noisemaker_cpu.tiling import _default_compile

    assert is_valid_draw_origin("classicNoisedeck.noise", "synth.noise")
    assert not is_valid_draw_origin("classicNoisedeck.noise", "filter.blur")

    header = "search synth\n"
    _default_compile(header + 'noise(_drawOp: "classicNoisedeck.noise").write(o0)\nrender(o0)\n')
    with pytest.raises(DslError, match="not a recorded migration origin"):
        _default_compile(header + 'noise(_drawOp: "classicNoisedeck.nope").write(o0)\nrender(o0)\n')
