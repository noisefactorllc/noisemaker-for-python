import numpy as np
import pytest

from noisemaker_cpu.kernel_loader import load_kernel
from noisemaker_cpu.pass_runner import Ctx, run_pass, run_pass_deriv, run_pass_mrt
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


def test_pass_viewport_box_resolves_origins_dims_and_fallbacks():
    """Mirrors noisemaker-for-cpu's passViewportBox: null origins resolve to 0
    (min bound 0, not 1), percentages resolve against the render canvas, and
    unspecified w/h cover the whole attachment."""
    from noisemaker_cpu.renderer import _pass_viewport_box

    assert _pass_viewport_box({}, 6, 5, {}, 9, 9) is None
    # An empty viewport object still resolves to the full-attachment box.
    assert _pass_viewport_box({"viewport": {}}, 6, 5, {}, 9, 9) == {"x": 0, "y": 0, "w": 6, "h": 5}
    # Omitted and null origins resolve to 0; an authored 0 stays 0.
    assert _pass_viewport_box({"viewport": {"w": 16, "h": 16}}, 64, 64, {}, 64, 64) == {
        "x": 0,
        "y": 0,
        "w": 16,
        "h": 16,
    }
    assert _pass_viewport_box({"viewport": {"x": None, "y": None, "w": 16, "h": 16}}, 64, 64, {}, 64, 64) == {
        "x": 0,
        "y": 0,
        "w": 16,
        "h": 16,
    }
    assert _pass_viewport_box({"viewport": {"x": 0, "y": 0, "w": 1, "h": 1}}, 4, 4, {}, 4, 4) == {
        "x": 0,
        "y": 0,
        "w": 1,
        "h": 1,
    }
    # Percentage forms resolve against the render canvas, not the attachment.
    assert _pass_viewport_box({"viewport": {"width": "50%", "height": "25%"}}, 8, 8, {}, 64, 32) == {
        "x": 0,
        "y": 0,
        "w": 32,
        "h": 8,
    }
    # An explicitly null w/h reaches the -cpu textureDimension unchanged and
    # raises there like any other unsupported dimension.
    with pytest.raises(TypeError, match="Unsupported canonical texture dimension null"):
        _pass_viewport_box({"viewport": {"w": None, "h": None}}, 6, 5, {}, 9, 9)


def test_restore_pass_backdrop_clears_declared_passes_and_restores_others():
    """Mirrors noisemaker-for-cpu's restorePassBackdrop unit test."""
    from noisemaker_cpu.renderer import _restore_pass_backdrop

    previous = Surface(2, 2)
    previous.data[:] = 0.5

    # A `clear` pass matches the render-pass colour loadOp: the attachment
    # starts transparent black even when a previous attachment exists.
    cleared = Surface(2, 2)
    cleared.data[:] = 0.25
    _restore_pass_backdrop({"clear": True}, cleared, previous)
    assert np.array_equal(cleared.data, np.zeros(16, dtype=np.float32))

    # Without `clear` the previous contents accumulate across iterations.
    restored = Surface(2, 2)
    _restore_pass_backdrop({}, restored, previous)
    assert np.array_equal(restored.data, previous.data)

    # A previous attachment of a different shape restores as a clear.
    mismatch = Surface(2, 1)
    mismatch.data[:] = 0.75
    _restore_pass_backdrop({}, mismatch, previous)
    assert np.array_equal(mismatch.data, np.zeros(8, dtype=np.float32))


def test_run_pass_scopes_writes_to_the_viewport_box():
    """Mirrors noisemaker-for-cpu's pass-runner viewport rows/columns: authored
    y=0 addresses the bottom row; pixels outside the box keep the backdrop."""

    def frag(ctx, out):
        out[:] = [ctx.frag_coord[0], ctx.frag_coord[1], 0.0, 1.0]

    destination = Surface(4, 4)
    destination.data[:] = 0.25
    surface = run_pass(frag, Ctx(Runtime()), 4, 4, destination=destination, viewport={"x": 1, "y": 0, "w": 2, "h": 2})

    assert surface is destination
    rows = surface.data.reshape(4, 4, 4)
    # Box rows: top-down 2..3; box columns: 1..2. Written pixels carry the
    # kernel's fragCoord (bottom-left space).
    assert np.all(rows[:2] == np.float32(0.25))
    assert np.all(rows[2][0] == np.float32(0.25))
    assert np.all(rows[3][0] == np.float32(0.25))
    assert np.all(rows[2:, 3:] == np.float32(0.25))
    assert rows[2][1][0] == np.float32(1.5)
    assert rows[3][1][0] == np.float32(1.5)
    assert rows[3][1][1] == np.float32(0.5)
    assert rows[3][2][0] == np.float32(2.5)


def test_run_pass_deriv_scopes_writes_to_the_viewport_box():
    """A derivatives kernel in a viewport-scoped pass renders only its box on
    the pre-restored destination, like the -cpu single runPass whose derivative
    quad probing is wrapped inside the kernel binding."""

    source = """
        out vec4 fragColor;
        void main() {
            float d = fwidth(gl_FragCoord.x);
            fragColor = vec4(gl_FragCoord.x, d, 0.0, 1.0);
        }
    """
    normalized = normalize(source, {})
    kernel = load_kernel(emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"]))
    assert getattr(kernel, "uses_derivatives", False)

    destination = Surface(4, 4)
    destination.data[:] = 0.25
    surface = run_pass_deriv(
        kernel, Ctx(Runtime()), 4, 4, destination=destination, viewport={"x": 0, "y": 0, "w": 2, "h": 2}
    )

    assert surface is destination
    rows = surface.data.reshape(4, 4, 4)
    # The box covers the bottom two presented rows, columns 0..1.
    assert np.all(rows[:2] == np.float32(0.25))
    assert np.all(rows[2:, 2:] == np.float32(0.25))
    assert np.all(rows[2:, :2, 0] > 0)
    assert np.all(rows[2:, :2, 3] == np.float32(1))


def test_run_pass_mrt_scopes_writes_to_the_viewport_box():
    """An MRT kernel in a viewport-scoped pass writes every attachment only
    inside the box on the pre-restored destinations, like the -cpu
    runCanonicalMrtPass viewport loop."""

    source = """
        layout(location = 0) out vec4 outA;
        layout(location = 1) out vec4 outB;
        void main() {
            outA = vec4(gl_FragCoord.x, 0.0, 0.0, 1.0);
            outB = vec4(0.0, gl_FragCoord.y, 0.0, 1.0);
        }
    """
    normalized = normalize(source, {})
    kernel = load_kernel(emit_python(parse(normalized["source"]), normalized["outputs"], normalized["varyings"]))
    assert kernel.output_names == ("outA", "outB")

    destinations = [Surface(4, 4), Surface(4, 4)]
    for d in destinations:
        d.data[:] = 0.25
    surfaces = run_pass_mrt(kernel, Ctx(Runtime()), 4, 4, destinations=destinations, viewport={"x": 0, "y": 0, "w": 2, "h": 2})

    assert surfaces[0] is destinations[0]
    assert surfaces[1] is destinations[1]
    rows0 = surfaces[0].data.reshape(4, 4, 4)
    rows1 = surfaces[1].data.reshape(4, 4, 4)
    # The box covers the bottom two presented rows, columns 0..1.
    assert np.all(rows0[:2] == np.float32(0.25))
    assert np.all(rows0[2:, 2:] == np.float32(0.25))
    assert np.all(rows0[2:, :2, 0] > 0)
    assert np.all(rows0[2:, :2, 3] == np.float32(1))
    assert np.all(rows1[:2] == np.float32(0.25))
    assert np.all(rows1[2:, 2:] == np.float32(0.25))
    assert np.all(rows1[2:, :2, 1] > 0)
    assert np.all(rows1[2:, :2, 3] == np.float32(1))
