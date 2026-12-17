"""Keyed media texture IDs, plan mediaSteps, and external texture lookup order.

Mirrors noisemaker-for-cpu src/runtime/state-scope.js:174-186,
src/runtime/renderer.js:736-739, and src/dsl/compiler.js:3050.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import CpuRenderer, _meta, _run_effect_step, render_dsl, render_effect
from noisemaker_cpu.surface import Surface

CPU_DIR = os.environ.get("NOISEMAKER_CPU_DIR") or os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "noisemaker-for-cpu")
)
ORACLE_INDEX = os.path.join(CPU_DIR, "src", "index.js")


def _rgba_surface(width: int, height: int, pixels: list[int]) -> Surface:
    return Surface.from_rgba8(width, height, bytes(pixels))


def _solid(r: int, g: int, b: int, a: int = 255, width: int = 1, height: int = 1) -> Surface:
    return _rgba_surface(width, height, [r, g, b, a] * (width * height))


def _rgba8_list(surface: Surface) -> list[int]:
    return list(surface.to_rgba8())


def _oracle_render_dsl(
    source: str,
    *,
    width: int,
    height: int,
    seed: int = 1,
    time: float = 0.0,
    external_textures: dict[str, Surface] | None = None,
) -> list[int]:
    payload = {
        "cpuDir": os.path.abspath(CPU_DIR),
        "source": source,
        "width": width,
        "height": height,
        "seed": seed,
        "time": time,
        "externalTextures": {
            key: {
                "width": surf.width,
                "height": surf.height,
                "rgba8": list(surf.to_rgba8()),
            }
            for key, surf in (external_textures or {}).items()
        },
    }
    script = r"""
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const chunks = []
for await (const chunk of process.stdin) chunks.push(chunk)
const req = JSON.parse(Buffer.concat(chunks).toString('utf8'))
const mod = await import(pathToFileURL(path.join(req.cpuDir, 'src', 'index.js')).href)
const { CpuRenderer, Surface, createDefaultRegistry, kernels, kernelFactories } = mod
const registry = createDefaultRegistry()
const renderer = new CpuRenderer({ registry, kernels, kernelFactories })
const externalTextures = {}
for (const [k, v] of Object.entries(req.externalTextures)) {
  externalTextures[k] = Surface.fromRgba8(v.width, v.height, new Uint8Array(v.rgba8))
}
const out = renderer.render(req.source, {
  width: req.width,
  height: req.height,
  seed: req.seed,
  time: req.time,
  externalTextures,
})
process.stdout.write(JSON.stringify([...out.toRgba8()]))
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(proc.stdout)


def test_keyed_media_ids_and_media_steps_persist_across_edits():
    """Ports noisemaker-for-cpu test/element-state-keys.test.js:87-109."""
    effects = _meta()["effects"]
    source_a = 'search synth, filter\nmedia(_id: "photo", imageSize: vec2(1, 1)).write(o0)\nrender(o0)'
    source_b = (
        'search synth, filter\n'
        'noise().write(o1)\n'
        'media(_id: "photo", imageSize: vec2(1, 1)).write(o0)\n'
        'render(o0)'
    )
    plan_a = compile_dsl(source_a, effects)
    plan_b = compile_dsl(source_b, effects)

    expected_id = "id_photo@synth.media_imageTex"
    assert plan_a["elementKeys"]["photo"]["mediaTextureId"] == expected_id
    assert plan_b["elementKeys"]["photo"]["mediaTextureId"] == expected_id
    assert plan_a["chains"][0]["steps"][0]["mediaTextureId"] == expected_id
    assert plan_b["chains"][1]["steps"][0]["mediaTextureId"] == expected_id
    assert plan_a["mediaSteps"] == [
        {
            "stepIndex": 0,
            "op": "synth.media",
            "textureId": expected_id,
            "externalTexture": "imageTex",
            "stateKey": "id_photo@synth.media",
            "id": "photo",
        }
    ]
    assert plan_b["mediaSteps"] == [
        {
            "stepIndex": 2,
            "op": "synth.media",
            "textureId": expected_id,
            "externalTexture": "imageTex",
            "stateKey": "id_photo@synth.media",
            "id": "photo",
        }
    ]

    red = _solid(255, 0, 0)
    blue = _solid(0, 0, 255)
    external_textures = {
        expected_id: red,
        "imageTex": blue,
    }
    renderer = CpuRenderer()
    out_a = renderer.render(source_a, width=1, height=1, external_textures=external_textures)
    out_b = renderer.render(source_b, width=1, height=1, external_textures=external_textures)
    out_fallback = renderer.render(source_a, width=1, height=1, external_textures={"imageTex": blue})
    assert _rgba8_list(out_a) == [255, 0, 0, 255]
    assert _rgba8_list(out_b) == [255, 0, 0, 255]
    assert _rgba8_list(out_fallback) == [0, 0, 255, 255]


def test_positional_media_step_counts_reads_and_writes():
    """Ports noisemaker-for-cpu test/element-state-keys.test.js:111-122."""
    effects = _meta()["effects"]
    source = (
        "search synth, filter\n"
        "noise().write(o1)\n"
        "read(o1).invert().write(o2)\n"
        "media(imageSize: vec2(1, 1)).write(o0)\n"
        "render(o0)"
    )
    plan = compile_dsl(source, effects)
    assert plan["mediaSteps"] == [
        {
            "stepIndex": 5,
            "op": "synth.media",
            "textureId": "imageTex_step_5",
            "externalTexture": "imageTex",
        }
    ]
    assert "stateKey" not in plan["mediaSteps"][0]
    assert "id" not in plan["mediaSteps"][0]
    assert plan["chains"][2]["steps"][0]["stepIndex"] == 5
    assert plan["chains"][2]["steps"][0]["mediaTextureId"] == "imageTex_step_5"

    red = _solid(255, 0, 0)
    blue = _solid(0, 0, 255)
    out = render_dsl(source, width=1, height=1, external_textures={"imageTex_step_5": red, "imageTex": blue})
    assert _rgba8_list(out) == [255, 0, 0, 255]


def test_duplicate_id_media_falls_back_to_positional_step_key():
    effects = _meta()["effects"]
    source = (
        'search synth, mixer\n'
        'media(_id: "dup", imageSize: vec2(1, 1)).write(o1)\n'
        'media(_id: "dup", imageSize: vec2(1, 1)).write(o2)\n'
        'read(o1).blendMode(blendTex: read(o2), mode: add, mix: 0).write(o0)\n'
        'render(o0)'
    )
    plan = compile_dsl(source, effects)
    assert any(d["code"] == "S010" for d in plan["diagnostics"])
    assert plan["mediaSteps"] == [
        {
            "stepIndex": 0,
            "op": "synth.media",
            "textureId": "id_dup@synth.media_imageTex",
            "externalTexture": "imageTex",
            "stateKey": "id_dup@synth.media",
            "id": "dup",
        },
        {
            "stepIndex": 2,
            "op": "synth.media",
            "textureId": "imageTex_step_2",
            "externalTexture": "imageTex",
        },
    ]
    out = render_dsl(
        source,
        width=1,
        height=1,
        external_textures={
            "id_dup@synth.media_imageTex": _solid(100, 0, 0),
            "imageTex_step_2": _solid(0, 120, 0),
            "imageTex": _solid(0, 0, 255),
        },
    )
    assert _rgba8_list(out) == [100, 120, 0, 255]


def test_inline_chain_media_counts_before_enclosing_step_and_text_uses_text_tex():
    effects = _meta()["effects"]
    source = (
        "search synth, filter, mixer\n"
        'solid(color: #000000).blendMode(blendTex: media(imageSize: vec2(1, 1)), mode: add, mix: 0)'
        '.text(_id: "label", text: "A").write(o0)\n'
        "render(o0)"
    )
    plan = compile_dsl(source, effects)
    # Step 0: solid, Step 1: inline media(), Step 2: blendMode, Step 3: text(_id: "label"), Step 4: write(o0)
    assert plan["mediaSteps"] == [
        {
            "stepIndex": 1,
            "op": "synth.media",
            "textureId": "imageTex_step_1",
            "externalTexture": "imageTex",
        },
        {
            "stepIndex": 3,
            "op": "filter.text",
            "textureId": "id_label@filter.text_textTex",
            "externalTexture": "textTex",
            "stateKey": "id_label@filter.text",
            "id": "label",
        },
    ]
    assert plan["elementKeys"]["label"]["mediaTextureId"] == "id_label@filter.text_textTex"


def test_two_keyed_media_elements_render_distinct_host_images():
    source = (
        'search synth, mixer\n'
        'media(_id: "left", imageSize: vec2(2, 2)).write(o1)\n'
        'media(_id: "right", imageSize: vec2(2, 2)).write(o2)\n'
        'read(o1).blendMode(blendTex: read(o2), mode: add, mix: 0).write(o0)\n'
        'render(o0)'
    )
    left_img = _rgba_surface(
        2,
        2,
        [
            40, 0, 0, 255,
            80, 0, 0, 255,
            120, 0, 0, 255,
            160, 0, 0, 255,
        ],
    )
    right_img = _rgba_surface(
        2,
        2,
        [
            0, 10, 20, 255,
            0, 30, 40, 255,
            0, 50, 60, 255,
            0, 70, 80, 255,
        ],
    )
    out = render_dsl(
        source,
        width=2,
        height=2,
        external_textures={
            "id_left@synth.media_imageTex": left_img,
            "id_right@synth.media_imageTex": right_img,
        },
    )
    # synth/media samples imageTex with upright image orientation (bottom row at y=0 in Surface layout).
    assert _rgba8_list(out) == [
        120, 50, 60, 255,
        160, 70, 80, 255,
        40, 10, 20, 255,
        80, 30, 40, 255,
    ]


@pytest.mark.oracle
@pytest.mark.skipif(
    not (shutil.which("node") and os.path.exists(ORACLE_INDEX)),
    reason="JS oracle (node + noisemaker-for-cpu) not available",
)
def test_two_keyed_media_elements_match_pinned_oracle():
    source = (
        'search synth, mixer\n'
        'media(_id: "left", imageSize: vec2(2, 2)).write(o1)\n'
        'media(_id: "right", imageSize: vec2(2, 2)).write(o2)\n'
        'read(o1).blendMode(blendTex: read(o2), mode: add, mix: 0).write(o0)\n'
        'render(o0)'
    )
    left_img = _rgba_surface(
        2,
        2,
        [
            40, 0, 5, 255,
            80, 15, 0, 255,
            120, 0, 25, 255,
            160, 35, 0, 255,
        ],
    )
    right_img = _rgba_surface(
        2,
        2,
        [
            10, 100, 20, 255,
            20, 120, 40, 255,
            30, 140, 60, 255,
            40, 160, 80, 255,
        ],
    )
    ext = {
        "id_left@synth.media_imageTex": left_img,
        "id_right@synth.media_imageTex": right_img,
        "imageTex": _solid(255, 255, 255, width=2, height=2),
    }
    py_rgba = _rgba8_list(render_dsl(source, width=2, height=2, seed=1, time=0.0, external_textures=ext))
    js_rgba = _oracle_render_dsl(source, width=2, height=2, seed=1, time=0.0, external_textures=ext)
    assert py_rgba == js_rgba


def test_lookup_1_media_texture_id_wins_over_state_key_step_and_bare():
    effects = _meta()["effects"]
    source = (
        'search synth\n'
        'noise().write(o1)\n'
        'media(_id: "photo", imageSize: vec2(1, 1)).write(o0)\n'
        'render(o0)'
    )
    plan = compile_dsl(source, effects)
    step = dict(plan["chains"][1]["steps"][0])
    step["mediaTextureId"] = "explicit_media_slot"

    out = _run_effect_step(
        step,
        None,
        {},
        {
            "explicit_media_slot": _solid(11, 22, 33),
            "id_photo@synth.media_imageTex": _solid(44, 55, 66),
            "imageTex_step_2": _solid(77, 88, 99),
            "imageTex": _solid(200, 210, 220),
        },
        1,
        1,
        1,
        0.0,
    )
    assert _rgba8_list(out) == [11, 22, 33, 255]


def test_lookup_2_state_key_wins_over_step_and_bare():
    effects = _meta()["effects"]
    source = (
        'search synth\n'
        'noise().write(o1)\n'
        'media(_id: "photo", imageSize: vec2(1, 1)).write(o0)\n'
        'render(o0)'
    )
    plan = compile_dsl(source, effects)
    step = dict(plan["chains"][1]["steps"][0])
    # Unbound mediaTextureId falls through to <stateKey>_<externalTexture>.
    step["mediaTextureId"] = "unbound_media_slot"

    out = _run_effect_step(
        step,
        None,
        {},
        {
            "id_photo@synth.media_imageTex": _solid(44, 55, 66),
            "imageTex_step_2": _solid(77, 88, 99),
            "imageTex": _solid(200, 210, 220),
        },
        1,
        1,
        1,
        0.0,
    )
    assert _rgba8_list(out) == [44, 55, 66, 255]

    # Compiled source directly also lets <stateKey>_<externalTexture> beat step and bare.
    out_direct = render_dsl(
        source,
        width=1,
        height=1,
        external_textures={
            "id_photo@synth.media_imageTex": _solid(44, 55, 66),
            "imageTex_step_2": _solid(77, 88, 99),
            "imageTex": _solid(200, 210, 220),
        },
    )
    assert _rgba8_list(out_direct) == [44, 55, 66, 255]


def test_lookup_3_step_index_wins_over_bare():
    source = (
        'search synth\n'
        'noise().write(o1)\n'
        'media(_id: "photo", imageSize: vec2(1, 1)).write(o0)\n'
        'render(o0)'
    )
    out = render_dsl(
        source,
        width=1,
        height=1,
        external_textures={
            "imageTex_step_2": _solid(77, 88, 99),
            "imageTex": _solid(200, 210, 220),
        },
    )
    assert _rgba8_list(out) == [77, 88, 99, 255]


def test_lookup_4_bare_external_texture_reaches_all_media_steps():
    source = (
        'search synth, mixer\n'
        'media(_id: "first", imageSize: vec2(1, 1)).write(o1)\n'
        'media(imageSize: vec2(1, 1)).write(o2)\n'
        'read(o1).blendMode(blendTex: read(o2), mode: add, mix: 0).write(o0)\n'
        'render(o0)'
    )
    out = render_dsl(
        source,
        width=1,
        height=1,
        external_textures={"imageTex": _solid(50, 60, 70)},
    )
    assert _rgba8_list(out) == [100, 120, 140, 255]


def test_missing_external_texture_raises_value_error():
    source = 'search synth\nmedia(_id: "photo", imageSize: vec2(1, 1)).write(o0)\nrender(o0)'
    for ext in (
        None,
        {},
        {"id_other@synth.media_imageTex": _solid(255, 0, 0)},
        {"imageTex_step_99": _solid(255, 0, 0)},
        {"imageTex": None},
    ):
        with pytest.raises(ValueError, match=r'synth/media requires external texture "imageTex"'):
            render_dsl(source, width=1, height=1, external_textures=ext)

    with pytest.raises(ValueError, match=r'synth/media requires external texture "imageTex"'):
        render_effect("synth/media", {"imageSize": [1, 1]}, {}, width=1, height=1)

    text_source = 'search synth, filter\nsolid(color: #000000).text(_id: "t", text: "hi").write(o0)\nrender(o0)'
    with pytest.raises(ValueError, match=r'filter/text requires external texture "textTex"'):
        render_dsl(text_source, width=1, height=1, external_textures={})
