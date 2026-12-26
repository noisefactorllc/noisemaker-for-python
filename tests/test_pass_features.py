import hashlib

import numpy as np

from noisemaker_cpu import renderer
from noisemaker_cpu.kernel_loader import load_kernel
from noisemaker_cpu.pass_runner import Ctx
from noisemaker_cpu.renderer import render_dsl
from noisemaker_cpu.runtime import Runtime
from noisemaker_cpu.surface import Surface
from transpiler.codegen import emit_python
from transpiler.parser import parse
from transpiler.preprocess import normalize


def test_multi_output_kernel_renders_distinct_attachments():
    source = """
        layout(location = 0) out vec4 outA;
        layout(location = 1) out vec4 outB;
        void main() {
            outA = vec4(1.0, 0.0, 0.0, 1.0);
            outB = vec4(0.0, 1.0, 0.0, 1.0);
        }
    """
    normalized = normalize(source, {})
    kernel = load_kernel(emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"]))
    from noisemaker_cpu.pass_runner import run_pass_mrt

    surfaces = run_pass_mrt(kernel, Ctx(Runtime()), 1, 1)

    assert kernel.output_names == ("outA", "outB")
    assert np.array_equal(surfaces[0].data, np.array([1.0, 0.0, 0.0, 1.0], dtype=np.float32))
    assert np.array_equal(surfaces[1].data, np.array([0.0, 1.0, 0.0, 1.0], dtype=np.float32))


def test_texture_dimensions_support_catalog_size_specs():
    from noisemaker_cpu.renderer import _texture_dimensions

    params = {"stateSize": 64, "zoom": 4}

    assert _texture_dimensions({}, params, 80, 40) == (80, 40)
    assert _texture_dimensions({"width": "50%", "height": "25%"}, params, 80, 40) == (40, 10)
    assert _texture_dimensions({"width": {"param": "stateSize", "default": 256}}, params, 80, 40) == (64, 40)
    assert _texture_dimensions({"height": {"screenDivide": "zoom", "default": 8}}, params, 80, 40) == (80, 10)
    assert _texture_dimensions(
        {
            "width": {"screenDivide": "zoom", "default": 8},
            "height": {"screenDivide": "zoom", "default": 8},
        },
        params,
        65,
        63,
    ) == (17, 16)
    assert _texture_dimensions({"width": 8, "height": 4}, params, 80, 40) == (8, 4)


def test_texture_dimensions_ported_cpu_specs():
    """Mirrors noisemaker-for-cpu's canonical-render-graph viewport-scale test
    and the textureDimension semantics introduced through noisemaker@8eeb7b5a."""
    from noisemaker_cpu.renderer import _texture_dimensions

    # w/h aliases with scale + clamp: 64 -> floor(32)/floor(16); 8 -> min clamp 8; 512 -> max clamp 128.
    spec = {"w": {"scale": 0.5, "clamp": {"min": 8, "max": 128}}, "h": {"scale": 0.25}}
    assert _texture_dimensions(spec, {}, 64, 64) == (32, 16)
    assert _texture_dimensions(spec, {}, 8, 8) == (8, 2)
    assert _texture_dimensions(spec, {}, 512, 512) == (128, 128)

    # 'auto' resolves like 'screen'.
    assert _texture_dimensions({"width": "auto", "height": "auto"}, {}, 48, 24) == (48, 24)

    # { param } with multiply: applied to the param value.
    assert _texture_dimensions({"width": {"param": "size", "multiply": 2}}, {"size": 12}, 80, 40) == (24, 40)
    # Param absent: paramDefault/default chain bottoms out at 64 (then the
    # transform applies); a transform present with an explicit default
    # restores that default verbatim.
    assert _texture_dimensions({"width": {"param": "size", "multiply": 2}}, {}, 80, 40) == (128, 40)
    assert (
        _texture_dimensions({"width": {"param": "size", "multiply": 2, "paramDefault": 5, "default": 9}}, {}, 80, 40)[0]
        == 9
    )
    assert (
        _texture_dimensions({"width": {"param": "size", "power": 2, "paramDefault": 5, "default": 9}}, {}, 80, 40)[0]
        == 9
    )
    # Without a transform, paramDefault is the plain fallback.
    assert _texture_dimensions({"width": {"param": "size", "paramDefault": 5}}, {}, 80, 40) == (5, 40)

    # JS Math.round is half-up; Python round() is banker's. Fractional specs
    # landing exactly on .5 must resolve like the -cpu engine.
    assert _texture_dimensions({"width": 2.5, "height": "50%"}, {}, 9, 9) == (3, 5)
    assert _texture_dimensions({"width": {"param": "size", "multiply": 0.5}}, {"size": 5}, 80, 40) == (3, 40)
    assert _texture_dimensions({"width": "25%"}, {}, 6, 6) == (2, 6)


def test_unset_surface_input_stays_blank_instead_of_reading_prior_pass_result(monkeypatch):
    # A multi-pass effect whose later pass reads an unset surface parameter
    # mapped to `inputTex` must receive the zero-filled blank surface, never the
    # prior pass's working attachment (`result`) or an unrelated chain image.
    effect = {
        "namespace": "synth",
        "kind": "generator",
        "params": {"forceTex": {"type": "surface", "default": "none"}},
        "textures": {"_work": {"width": "screen", "height": "screen"}},
        "passes": [
            {
                "name": "work",
                "program": "work",
                "key": "synth/test_unset:work",
                "inputs": {},
                "outputs": {"fragColor": "_work"},
            },
            {
                "name": "final",
                "program": "final",
                "key": "synth/test_unset:final",
                "inputs": {"workTex": "_work", "inputTex": "forceTex"},
                "outputs": {"fragColor": "outputTex"},
            },
        ],
    }

    def work_kernel(ctx, out):
        out[:] = [0.9, 0.2, 0.5, 1.0]

    seen_input = []

    def final_kernel(ctx, out):
        tex = ctx.textures["inputTex"]
        seen_input.append(tex.data.copy())
        out[:] = tex.data[:4].tolist()

    kernels = {"synth/test_unset:work": work_kernel, "synth/test_unset:final": final_kernel}
    monkeypatch.setattr(renderer, "_meta", lambda: {"effects": {"synth/test_unset": effect}})
    monkeypatch.setattr(renderer, "_kernel_for", lambda key: kernels[key])

    # Standalone with no inputs: unset forceTex stays zero-filled blank, not _work.
    out_standalone = renderer.render_effect("synth/test_unset", {}, {}, width=2, height=2)
    assert np.all(out_standalone.data == 0.0)
    assert np.all(seen_input[-1] == 0.0)

    # Unrelated chain inputTex without forceTex: unset forceTex still stays blank.
    chain_img = Surface(2, 2)
    chain_img.data[:] = 0.75
    out_with_chain = renderer.render_effect("synth/test_unset", {}, {"inputTex": chain_img}, width=2, height=2)
    assert np.all(out_with_chain.data == 0.0)
    assert np.all(seen_input[-1] == 0.0)

    # Explicit forceTex binding reaches final pass's inputTex sampler.
    out_explicit = renderer.render_effect("synth/test_unset", {}, {"forceTex": chain_img}, width=2, height=2)
    assert np.allclose(out_explicit.data, 0.75)


def test_navier_stokes_without_texture_matches_pinned_cpu_oracle():
    # Pinned noisemaker-for-cpu authority frames (32x32, seed 1, time 0.25):
    # standalone and explicit `forceTex: none` render grayscale with blank
    # forceTex instead of reading navierStokes's own smoothed velocity buffer.
    expected_unset = "878a598b060c8c3145c671bef11c759f620de117ecfc318eb3acf9f96e406b81"
    expected_wired = "ea252fed997df3f5c35439e4eeb7e318eec15a7a3db0267837ec2cb38db5acfc"

    for dsl in (
        "search synth\nnavierStokes().write(o0)\nrender(o0)\n",
        "search synth\nnavierStokes(forceTex: none).write(o0)\nrender(o0)\n",
        "search synth\nnoise(seed: 1).navierStokes(forceTex: none).write(o0)\nrender(o0)\n",
    ):
        rgba = render_dsl(dsl, width=32, height=32, seed=1, time=0.25).to_rgba8()
        assert hashlib.sha256(rgba).hexdigest() == expected_unset, dsl
        pixels = np.frombuffer(rgba, dtype=np.uint8).reshape(-1, 4)
        assert np.array_equal(pixels[:, 0], pixels[:, 1])
        assert np.array_equal(pixels[:, 1], pixels[:, 2])

    for dsl in (
        "search synth\nnoise(seed: 1).navierStokes().write(o0)\nrender(o0)\n",
        "search synth\nnoise(seed: 1).write(o0)\nnavierStokes(forceTex: read(o0)).write(o1)\nrender(o1)\n",
    ):
        rgba = render_dsl(dsl, width=32, height=32, seed=1, time=0.25).to_rgba8()
        assert hashlib.sha256(rgba).hexdigest() == expected_wired, dsl
