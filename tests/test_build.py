import json
import math
import textwrap
from collections import Counter
from pathlib import Path

import pytest

from noisemaker_cpu.runtime import Runtime
from transpiler import build as build_module


def _simple_effect(effect_id="synth/test"):
    namespace, func = effect_id.split("/", 1)
    return {
        "id": effect_id,
        "namespace": namespace,
        "func": func,
        "params": {},
        "textures": {},
        "passes": [
            {
                "name": "main",
                "program": "main",
                "inputs": {},
                "outputs": {"fragColor": "outputTex"},
            }
        ],
        "programs": {"main": "out vec4 fragColor; void main() { fragColor = vec4(1.0); }"},
    }


def _tree_snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_bundled_catalog_preserves_scientific_notation_enum_value():
    metadata = json.loads((Path(build_module.BUNDLE) / "metadata.json").read_text())

    choices = metadata["effects"]["mixer/coalesce"]["params"]["blendMode"]["choices"]

    assert choices["hueAB"] == 1000


def test_bundled_catalog_has_complete_cpu_domain_partition():
    effects = json.loads((Path(build_module.BUNDLE) / "metadata.json").read_text())["effects"]

    assert len(effects) == 203
    assert Counter(definition["domain"] for definition in effects.values()) == {
        "image": 186,
        "loop-begin": 1,
        "loop-end": 1,
        "volume-filter": 2,
        "volume-generator": 8,
        "volume-renderer": 5,
    }


def test_bundled_degauss_kernel_carries_tile_awareness():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__degauss__degauss.py"
    ).read_text()

    # The offset scales by the full-resolution dims (width/height of
    # warped_channel_value), not the tile-local resolution uniform...
    assert "displacement, 2, 'float'), rt.construct_raw(2, width, height), 2, 'float')" in kernel
    assert (
        'rt.construct_raw(2, rt.swizzle(_u_resolution, "x"), rt.swizzle(_u_resolution, "y"))'
        not in kernel
    )
    # ...and the displacement clamp is tile-aware.
    assert (
        'maxAllowedDisplacement = (rt.fdiv(maxOffsetPixels, '
        'rt.component_wise("max", width_f, height_f, width=1), 1) if isTiling else'
    ) in kernel


def test_bundled_degauss_kernel_matches_tiled_oracle_render():
    """Node-free regression pin for the 48d25116 tile-awareness delta, against
    committed oracle bytes. With a 32x32 destination inside a 64x64 full
    resolution (renderScale 2 > 1.01), the pre-48d25116 kernel's tile-local
    offset diverges from the oracle by up to 238 rgba8 levels; the committed
    kernel must reproduce the oracle's rgba8 bytes exactly. Oracle surface
    captured from noisemaker-for-cpu e5744a1054a165200aa50c026b09dcdf5af16520
    by running
    bindCanonicalKernel(canonicalKernelFactories['filter/degauss:degauss'])
    with resolution 32x32, fullResolution 64x64, tileOffset [0,0],
    displacement 0.25, direction 30, speed 1, seed 1, time 0.25 over a
    procedural input texture."""
    import numpy as np

    from noisemaker_cpu.kernel_loader import load_kernel
    from noisemaker_cpu.pass_runner import Ctx, run_pass
    from noisemaker_cpu.runtime import Runtime
    from noisemaker_cpu.surface import Surface

    width = height = 32
    full_resolution = 64
    fixture = Path(__file__).parent / "data" / "degauss-tile-oracle" / "degauss-tile-64.f32"
    oracle = np.fromfile(fixture, dtype=np.float32)
    assert oracle.shape == (width * height * 4,)

    input_tex = Surface(width, height)
    xs = np.arange(width * height) % width
    ys = np.arange(width * height) // width
    input_tex.data[0::4] = (((xs * 3 + ys * 5) % 256) / 255).astype(np.float32)
    input_tex.data[1::4] = (((xs * 11 + ys * 7) % 256) / 255).astype(np.float32)
    input_tex.data[2::4] = (((xs * 17 + ys * 23) % 256) / 255).astype(np.float32)
    input_tex.data[3::4] = 1

    f32 = np.float32
    uniforms = {
        "renderScale": f32(1.0),
        "speed": f32(1),
        "seed": 1,
        "centerLoX": 0,
        "centerLoY": 0,
        "size": np.zeros(4, dtype=f32),
        "motion": np.zeros(4, dtype=f32),
        "displacement": f32(0.25),
        "direction": f32(30),
        "resolution": np.array([width, height], dtype=f32),
        "fullResolution": np.array([full_resolution, full_resolution], dtype=f32),
        "tileOffset": np.zeros(2, dtype=f32),
        "aspectRatio": f32(width / height),
        "aspect": f32(width / height),
        "time": f32(0.25),
        "globalTime": f32(0.25),
        "deltaTime": f32(0.0),
        "frame": 0,
    }
    kernel_path = Path(build_module.BUNDLE) / "kernels" / "python" / "filter__degauss__degauss.py"
    kernel = load_kernel(kernel_path.read_text(encoding="utf-8"))
    ctx = Ctx(
        Runtime(),
        uniforms=uniforms,
        textures={"inputTex": input_tex},
        resolution=np.array([width, height], dtype=f32),
        time=0.25,
        seed=1,
    )
    surface = run_pass(kernel, ctx, width, height)

    oracle_rgba8 = Surface(width, height, oracle).to_rgba8()
    assert surface.to_rgba8() == oracle_rgba8


def test_bundled_octave_warp_kernel_matches_negative_seed_oracle_render():
    """Node-free regression pin for the 058d15dc hash21 sign-handling delta,
    against committed oracle bytes. The whole-catalog parity gate renders
    octaveWarp at seed 1, where the sign-split and abs() seed conversions agree;
    at a negative seed the pre-058d15dc kernel's wrapped negative truncation
    diverges from the oracle by full pixel levels. The committed kernel must
    reproduce the oracle's rgba8 bytes exactly. Oracle surface captured from
    noisemaker-for-cpu 21017a708983 by running
    bindCanonicalKernel(canonicalKernelFactories['filter/octaveWarp:octaveWarp'])
    with resolution 64x48, fullResolution 64x48, tileOffset [0,0], frequency 2,
    octaves 1, displacement 0.25, speed 1, wrap 0, antialias false, seed -2.5,
    time 0.25 over a procedural input texture."""
    import numpy as np

    from noisemaker_cpu.kernel_loader import load_kernel
    from noisemaker_cpu.pass_runner import Ctx, run_pass
    from noisemaker_cpu.runtime import Runtime
    from noisemaker_cpu.surface import Surface

    width, height = 64, 48
    f32 = np.float32
    fixture = Path(__file__).parent / "data" / "octave-warp-sign-oracle" / "octave-warp-negseed-64x48.f32"
    oracle = np.fromfile(fixture, dtype=np.float32)
    assert oracle.shape == (width * height * 4,)

    input_tex = Surface(width, height)
    xs = np.arange(width * height) % width
    ys = np.arange(width * height) // width
    input_tex.data[0::4] = (((xs * 3 + ys * 5) % 256) / 255).astype(np.float32)
    input_tex.data[1::4] = (((xs * 11 + ys * 7) % 256) / 255).astype(np.float32)
    input_tex.data[2::4] = (((xs * 17 + ys * 23) % 256) / 255).astype(np.float32)
    input_tex.data[3::4] = 1

    uniforms = {
        "renderScale": f32(1.0),
        "speed": f32(1),
        "seed": f32(-2.5),
        "centerLoX": 0,
        "centerLoY": 0,
        "size": np.zeros(4, dtype=f32),
        "motion": np.zeros(4, dtype=f32),
        "frequency": f32(2),
        "octaves": f32(1),
        "displacement": f32(0.25),
        "wrap": f32(0),
        "antialias": False,
        "resolution": np.array([width, height], dtype=f32),
        "fullResolution": np.array([width, height], dtype=f32),
        "tileOffset": np.zeros(2, dtype=f32),
        "aspectRatio": f32(width / height),
        "aspect": f32(width / height),
        "time": f32(0.25),
        "globalTime": f32(0.25),
        "deltaTime": f32(0.0),
        "frame": 0,
    }
    kernel_path = Path(build_module.BUNDLE) / "kernels" / "python" / "filter__octaveWarp__octaveWarp.py"
    kernel = load_kernel(kernel_path.read_text(encoding="utf-8"))
    ctx = Ctx(
        Runtime(),
        uniforms=uniforms,
        textures={"inputTex": input_tex},
        resolution=np.array([width, height], dtype=f32),
        time=0.25,
        seed=-2.5,
    )
    surface = run_pass(kernel, ctx, width, height)

    oracle_rgba8 = Surface(width, height, oracle).to_rgba8()
    assert surface.to_rgba8() == oracle_rgba8


def test_bundled_heightgrid_kernel_carries_top_row_negative_z():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "points__heightGrid__agent.py"
    ).read_text()

    # outXYZ[2] maps uv.y to Z as (0.5 - uv.y) * gridDepth, not (uv.y - 0.5).
    assert 'rt.binary("*", rt.binary("-", rt.f(0.5), rt.swizzle(uv, "y"), 1, "float"), gridDepth, 1, "float")' in kernel
    assert 'rt.binary("*", rt.binary("-", rt.swizzle(uv, "y"), rt.f(0.5), 1, "float"), gridDepth, 1, "float")' not in kernel


def test_transpiler_mirrors_the_heightgrid_frame_proportion_depth():
    # Upstream Noisemaker 75027859 keeps the height grid's depth in the
    # frame's proportions: gridDepth = gridScale * aspectInv scales the Z
    # coordinate by the frame's aspect reciprocal, so a non-square frame's
    # grid cells stay square in world space. The locked CDN build in
    # bundle-lock.json predates that revision, so the transpiler applies
    # the same statements here.
    source = (
        "uniform float gridScale;\n"
        "uniform float heightScale;\n"
        "uniform float heightOffset;\n"
        "\n"
        "void main() {\n"
        "    float elevation = dot(heightColor, vec3(0.2126, 0.7152, 0.0722));\n"
        "    outXYZ = vec4((uv.x - 0.5) * gridScale,\n"
        "        elevation * heightScale + heightOffset,\n"
        "        (0.5 - uv.y) * gridScale, 1.0);\n"
        "}\n"
    )
    adapted = build_module._adapt_source("points/heightGrid", "agent", source)
    assert "uniform float aspectInv;" in adapted
    assert "float gridDepth = gridScale * aspectInv;" in adapted
    assert "(0.5 - uv.y) * gridDepth, 1.0);" in adapted
    assert "(0.5 - uv.y) * gridScale" not in adapted
    # Guards: a changed canonical source raises instead of skipping.
    import pytest

    with pytest.raises(ValueError, match="heightGrid aspect source changed"):
        build_module._adapt_source(
            "points/heightGrid",
            "agent",
            source.replace("uniform float heightOffset;\n", "uniform float heightScale2;\n"),
        )
    # Other programs keep the raw form.
    assert build_module._adapt_source("points/heightGrid", "passthrough", source) == source


def test_bundled_heightgrid_kernel_keeps_the_frame_proportion_depth():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "points__heightGrid__agent.py"
    ).read_text()

    # Upstream 75027859: the Z coordinate scales by gridDepth, the frame
    # aspect reciprocal product, not by gridScale alone.
    assert '_u_aspectInv = U.get("aspectInv", rt.f(0.0))' in kernel
    assert 'gridDepth = rt.binary("*", _u_gridScale, _u_aspectInv, 1, "float")' in kernel
    assert 'rt.binary("*", rt.binary("-", rt.f(0.5), rt.swizzle(uv, "y"), 1, "float"), _u_gridScale, 1, "float")' not in kernel


def test_transpiler_mirrors_the_heightmap3d_terrain_frame_proportions():
    # Upstream Noisemaker 478f94ea keeps the terrain in the frame's
    # proportions: terrainSpan maps the volume's column lattice onto the
    # image's aspect box, terrainColumn re-centers the sampled column in
    # that box, imageTexel samples over the span, and columns outside the
    # box render empty (columnHeight returns 0 before sampling). The locked
    # CDN build in bundle-lock.json predates that revision, so the
    # transpiler applies the same statements here.
    source = (
        "uniform int volumeSize;\n"
        "uniform float heightScale;\n"
        "uniform float baseHeight;\n"
        "\n"
        "ivec2 imageTexel(ivec2 column, ivec2 size) {\n"
        "    ivec2 image = ivec2(column.x, volumeSize - 1 - column.y);\n"
        "    return clamp(((image * 2 + 1) * size) / (volumeSize * 2), ivec2(0), size - 1);\n"
        "}\n"
        "\n"
        "float columnHeight(ivec2 column) {\n"
        "    vec3 rgb = texelFetch(heightTex, imageTexel(column, textureSize(heightTex, 0)), 0).rgb;\n"
        "}\n"
    )
    adapted = build_module._adapt_source("synth3d/heightmap3d", "precompute", source)
    assert "uniform float aspect;\n" in adapted
    assert "uniform float aspectInv;\n" in adapted
    assert "aspect < 1.0 ? max(2, 2 * int(floor(halfSize * aspect + 0.5))) : volumeSize" in adapted
    assert "aspectInv < 1.0 ? max(2, 2 * int(floor(halfSize * aspectInv + 0.5))) : volumeSize" in adapted
    assert "return ivec2(column.x, volumeSize - 1 - column.y) - (volumeSize - terrainSpan()) / 2;" in adapted
    assert "return all(greaterThanEqual(image, ivec2(0))) && all(lessThan(image, terrainSpan()));" in adapted
    assert "return clamp(((terrainColumn(column) * 2 + 1) * size) / (terrainSpan() * 2), ivec2(0), size - 1);" in adapted
    assert "if (!inTerrain(column)) return 0.0;" in adapted
    # Guards: a changed canonical source raises instead of skipping.
    import pytest

    with pytest.raises(ValueError, match="heightmap3d terrain aspect source changed"):
        build_module._adapt_source(
            "synth3d/heightmap3d",
            "precompute",
            source.replace("uniform float baseHeight;\n", "uniform float baseHeight2;\n"),
        )
    # Other programs keep the raw form.
    assert build_module._adapt_source("synth3d/heightmap3d", "render", source) == source


def test_bundled_heightmap3d_kernel_carries_the_terrain_frame_proportions():
    kernel = (
        Path(build_module.BUNDLE)
        / "kernels"
        / "python"
        / "synth3d__heightmap3d__precompute.py"
    ).read_text()

    # Upstream 478f94ea: the terrain span reads the frame's aspect pair, the
    # sampled column is re-centered in the span, and columns outside the
    # terrain are empty before any heightTex fetch.
    assert '_u_aspect = U.get("aspect", rt.f(0.0))' in kernel
    assert '_u_aspectInv = U.get("aspectInv", rt.f(0.0))' in kernel
    assert "def terrainSpan" in kernel
    assert "def terrainColumn" in kernel
    assert "def inTerrain" in kernel
    assert 'rt.component_wise("floor", rt.binary("+", rt.binary("*", halfSize, _u_aspect, 1, "float"), rt.f(0.5), 1, "float"), width=1)' in kernel
    assert 'rt.binary("-", _u_volumeSize, terrainSpan__void(), 2, "int")' in kernel
    assert "if (not (inTerrain__ivec2(column))):" in kernel
    # The pre-span imageTexel body is gone.
    assert 'rt.binary("*", _u_volumeSize, rt.i(2), 1, "int")' not in kernel


def test_bundled_flipmirror_kernel_keeps_named_vertical_half():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__flipMirror__flipMirror.py"
    ).read_text()

    # Mode 13 (mirror up to down) mirrors the bottom half onto the top: the
    # condition is warpedUV.y < 0.5, not > 0.5.
    mode13 = kernel[kernel.index('rt.i(13)'):]
    assert 'rt.binary("<", rt.swizzle(warpedUV, "y"), rt.f(0.5))' in mode13[:mode13.index('rt.i(14)')]
    # Mode 14 (mirror down to up) mirrors the top half onto the bottom.
    mode14 = kernel[mode13.index('rt.i(14)'):]
    assert 'rt.binary(">", rt.swizzle(warpedUV, "y"), rt.f(0.5))' in mode14[:mode14.index('rt.i(15)')]


def test_bundled_polygon_kernel_keeps_the_hard_edge_strictly_inside_radius():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "synth__polygon__shape.py"
    ).read_text()

    # Upstream babf6b2d: zero smoothing is a hard edge whose foreground test
    # is d < radius, so a pixel exactly on the radius boundary renders
    # background; the degenerate branch keys on smoothing > 0.0.
    assert 'rt.binary("<", d, _u_radius)' in kernel
    assert 'rt.binary("<=", d, _u_radius)' not in kernel
    assert 'rt.binary(">", _u_smoothing, rt.f(0.0))' in kernel
    assert 'rt.binary("==", _u_smoothing, rt.f(0.0))' not in kernel


def test_bundled_polygon_kernel_renders_zero_smoothing_boundary_pixel_as_background():
    """A pixel whose d lands exactly on radius renders background at smoothing 0.

    Upstream babf6b2d: the zero-smoothing hard edge picks foreground by
    d < radius, so the boundary pixel itself is background. The test computes
    the boundary radius with the same runtime ops the bundled kernel runs
    (the shape.glsl d expression), renders the pass, and checks the boundary
    pixel against the background composite and a nearer pixel against the
    foreground composite.
    """
    import numpy as np

    from noisemaker_cpu.kernel_loader import load_kernel
    from noisemaker_cpu.pass_runner import Ctx, run_pass
    from noisemaker_cpu.runtime import Runtime

    rt = Runtime()
    width = height = 8
    f32 = np.float32
    full_res = np.array([width, height], dtype=f32)
    tile_offset = np.zeros(2, dtype=f32)
    aspect = f32(1.0)
    sides = 4
    fx, fy = 5.5, 3.5

    # Mirror of the shape.glsl d expression for this pixel, through the same
    # runtime ops in the same order the generated kernel runs them.
    frag = np.array([fx, fy, 0.0, 1.0], dtype=f32)
    global_coord = rt.construct(2, rt.binary("+", rt.swizzle(frag, "xy"), tile_offset, 2, "float"))
    st = rt.construct(2, rt.fdiv(global_coord, full_res, 2))
    st[0] = rt.binary("*", rt.binary("-", rt.swizzle(st, "x"), rt.f(0.5), 1, "float"), rt.f(2.0), 1, "float")
    st[1] = rt.binary("*", rt.binary("-", rt.swizzle(st, "y"), rt.f(0.5), 1, "float"), rt.f(2.0), 1, "float")
    st = rt.assign_swizzle(st, "x", rt.binary("*", rt.swizzle(st, "x"), aspect, 1, "float"))
    sidesF = rt.construct(1, rt.component_wise("max", sides, rt.i(3), width=1))
    st = rt.copy(st, "float")
    a = rt.binary("+", rt.component_wise("atan", rt.swizzle(st, "y"), rt.swizzle(st, "x"), width=1), rt.f(3.14159265), 1, "float")
    r = rt.binary("/", rt.f(6.2831853), sidesF, 1, "float")
    poly = rt.binary(
        "*",
        rt.component_wise(
            "cos",
            rt.binary(
                "-",
                rt.binary("*", rt.component_wise("floor", rt.binary("+", rt.f(0.5), rt.binary("/", a, r, 1, "float"), 1, "float"), width=1), r, 1, "float"),
                a,
                1,
                "float",
            ),
            width=1,
        ),
        rt.length(st),
        1,
        "float",
    )
    d = rt.fdiv(poly, rt.component_wise("cos", rt.fdiv(rt.f(3.14159265359), sidesF, 1), width=1), 1)

    kernel_path = Path(build_module.BUNDLE) / "kernels" / "python" / "synth__polygon__shape.py"
    kernel = load_kernel(kernel_path.read_text(encoding="utf-8"))
    uniforms = {
        "sides": sides,
        "radius": d,
        "smoothing": f32(0.0),
        "rotation": f32(0.0),
        "fgColor": np.array([1.0, 1.0, 1.0], dtype=f32),
        "fgAlpha": f32(1.0),
        "bgColor": np.array([0.0, 0.0, 0.0], dtype=f32),
        "bgAlpha": f32(1.0),
        "resolution": np.array([width, height], dtype=f32),
        "fullResolution": full_res,
        "tileOffset": tile_offset,
        "aspect": aspect,
    }
    ctx = Ctx(Runtime(), uniforms=uniforms, resolution=np.array([width, height], dtype=f32), time=0.25, seed=1)
    surface = run_pass(kernel, ctx, width, height)

    def pixel(fx_, fy_):
        row = int(round(height - fy_ - 0.5))
        col = int(round(fx_ - 0.5))
        i = (row * width + col) * 4
        return surface.data[i : i + 4].tolist()

    # run_pass feeds bottom-left frag coords: fy = height - topDownRow - 0.5.
    assert pixel(fx, fy) == [0.0, 0.0, 0.0, 1.0], "boundary pixel must render background"
    assert pixel(4.5, 4.5) == [1.0, 1.0, 1.0, 1.0], "an interior pixel must render foreground"


def test_bundled_glyphmap_kernel_mirrors_glyph_rows():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__glyphMap__glyphMap.py"
    ).read_text()

    # gy = 6 - clamp(int(floor(localPos.y * 7.0)), 0, 6), with the separate
    # gy clamp gone.
    assert 'rt.binary("-", rt.i(6), rt.component_wise("clamp", rt.construct(1, rt.component_wise("floor", rt.binary("*", rt.swizzle(localPos, "y"), rt.f(7.0), 1, "float"), width=1), base="int"), rt.i(0), rt.i(6), width=1), 1, "int")' in kernel
    assert 'gy = rt.component_wise("clamp", gy, rt.i(0), rt.i(6), width=1)' not in kernel


def test_bundled_render3d_kernel_carries_right_handed_camera():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "render__render3d__render3d.py"
    ).read_text()

    # The light comes from world -X at both shade sites.
    assert 'g.MARCHER_LIGHT_X = rt.unary("-", rt.f(1.0))' in kernel
    assert 'rt.normalize(rt.construct(3, g.MARCHER_LIGHT_X, rt.f(1.0), rt.unary("-", rt.f(1.0))))' in kernel
    assert 'rt.normalize(rt.construct(3, rt.f(1.0), rt.f(1.0), rt.unary("-", rt.f(1.0))))' not in kernel
    # The orbit angle is negated and the basis is right-handed.
    assert 'rt.binary("*", rt.binary("*", rt.unary("-", _u_time), g.TAU, 1, "float"), rt.construct(1, _u_orbitSpeed), 1, "float")' in kernel
    assert 'rt.normalize(rt.cross(rt.construct(3, rt.f(0.0), rt.f(1.0), rt.f(0.0)), forward))' not in kernel
    assert 'rt.normalize(rt.cross(forward, rt.construct(3, rt.f(0.0), rt.f(1.0), rt.f(0.0))))' in kernel
    assert "up = rt.cross(right, forward)" in kernel
    assert "up = rt.cross(forward, right)" not in kernel


def test_hash_returns_take_the_sibling_float_casts_including_scatter():
    # The sibling's adaptCanonicalSource rounds the add and the multiply of
    # these hash returns in every effect, including filter/scatter. Without it,
    # points/dla's anchor grid lands one half-float step off at 64x64.
    source = "float hash21(vec2 p) {\n    return fract((p3.x + p3.y) * p3.z);\n}\nvec2 hash22(vec2 p) {\n    return fract((p3.xx + p3.yz) * p3.zy);\n}\n"

    adapted = build_module._adapt_source("points/dla", "initGrid", source)

    assert "return fract(float(float(p3.x + p3.y) * p3.z));" in adapted
    assert "return fract(vec2(float(float(p3.x + p3.y) * p3.z), float(float(p3.x + p3.z) * p3.y)));" in adapted
    assert build_module._adapt_source("filter/scatter", "scatter", source) == adapted


def test_bundled_scatter_kernel_hashes_the_jitter_in_integers():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__scatter__scatterJitter.py"
    ).read_text()

    # Upstream 7aa54b54: the jitter offset comes from a PCG3D hash of the
    # integer pixel coordinate and seed, in 1/256 px integer steps, and the
    # pass reads nearest texels with texelFetch. The locked build's float
    # hash22 path is gone.
    assert "def pcg3d__uvec3(" in kernel
    assert "hash22" not in kernel
    assert 'rt.texel_fetch(_u_inputTex, texel, rt.i(0))' in kernel
    assert 'rt.texture_size(_u_inputTex)' in kernel
    assert 'rt.binary(">>", rt.swizzle(h, "xy"), rt.construct(2, rt.i(16), base="uint"), 2, "uint")' in kernel


def test_bundled_craquelure_kernel_hashes_in_integers():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__craquelure__craquelure.py"
    ).read_text()

    # Upstream 1faed961: craquelure's Voronoi jitter and value-noise lattice
    # values come from a PCG3D hash of the integer cell/lattice coordinate,
    # so the locked build's float hash12/hash22 pair is gone.
    assert "def pcg3d__uvec3(" in kernel
    assert "def hash12__ivec2(" in kernel
    assert "def hash22__ivec2_int(" in kernel
    assert "def hash12__vec2(" not in kernel
    assert "def hash22__vec2(" not in kernel


def test_bundled_stipple_kernel_hashes_in_integers():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__stipple__stipple.py"
    ).read_text()

    # Upstream 1faed961: every stipple hash, noise, distance and blend runs
    # in unsigned integer fixed point, with texelFetch reads and an integer
    # square root. The locked build's float hash/vnoise/fbm path is gone.
    assert "def hash16__uvec2_uint(" in kernel
    assert "def lum16__vec3(" in kernel
    assert "def vnoise__uvec2_uvec2_uint(" in kernel
    assert "def fbm__uvec2_uint_uint(" in kernel
    assert "def isqrt__uint(" in kernel
    assert "def inkStep__uint_uint_int(" in kernel
    assert "def hash12__vec2(" not in kernel
    assert "def voronoiCell__" not in kernel
    assert "def tonemap2__" not in kernel
    assert "def rotate2D__" not in kernel


def test_bundled_feedback_kernel_takes_hue_shift_steps_in_exact_rounded_division():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__feedback__feedback.py"
    ).read_text()

    # Upstream 1faed961: the hue shift is computed on its own, in the same
    # correctly rounded division steps as the WGSL shader, and applied with
    # a plain fract instead of mod(). The locked build's map()-into-mod()
    # form is gone.
    assert "def divRound__float_float(" in kernel
    assert "def pin__float(" in kernel
    assert 'divRound__float_float(pin__float' in kernel
    assert 'rt.binary("+", hsv[int(rt.i(0))], hueShift' in kernel
    assert (
        'return pin__float(rt.binary("+", q, pin__float(rt.binary("/", r, b, 1, "float")), 1, "float"))'
        in kernel
    )
    assert 'return rt.binary("+", q, pin__float(rt.binary("/", r, b, 1, "float")), 1, "float")' not in kernel
    assert "map(" not in kernel


def test_bundled_kernels_wrap_the_hue_through_hsv2rgb_last_sector():
    # Upstream 8395d1da (filter/feedback) and 6f98d26a (the same wrap in the
    # remaining pinned effects) made hsv2rgb's last sector the chain's else
    # branch: fract() returns 1.0 for a
    # hue just below a whole number, and a compiler that folds the callee's
    # fract() into the caller's must render raw h = 1.0 as the colour of
    # h = 0.0 instead of black. The locked CDN build predates both revisions,
    # so the bundled kernels must not carry the guarded arm or the fallback.
    last_sector_guard = (
        'bool(rt.binary("<=", rt.f(0.8333333333333334), h)) and bool(rt.binary("<", h, rt.f(1.0)))'
    )
    black_fallback = (
        "(rgb.__setitem__(0, rt.f(0.0)), rgb.__setitem__(1, rt.f(0.0)),"
        " rgb.__setitem__(2, rt.f(0.0)), rgb)[-1]"
    )
    bundled_keys = sorted(
        key
        for key in (
            build_module._HSV2RGB_LAST_SECTOR_WRAP_KEYS
            | {
                "filter/cellRefract:cellRefract",
                "filter/kaleido:kaleido",
                "mixer/coalesce:coalesce",
                "mixer/composite:composite",
            }
        )
        if (Path(build_module.BUNDLE) / "kernels" / "python" / build_module._file(key)).is_file()
    )
    assert bundled_keys
    for key in bundled_keys:
        kernel = (
            Path(build_module.BUNDLE) / "kernels" / "python" / build_module._file(key)
        ).read_text()
        assert last_sector_guard not in kernel, f"{key} still guards its last sector"
        assert black_fallback not in kernel, f"{key} still carries the black fallback sector"
    # filter/adjust's chain is written unguarded natively; upstream did not
    # change it, and its kernel keeps the last sector it already has.
    adjust = (Path(build_module.BUNDLE) / "kernels" / "python" / "filter__adjust__adjust.py").read_text()
    assert 'rt.binary("<", h, rt.f(0.8333333333333334))' in adjust


def test_transpiler_wraps_the_hsv2rgb_last_sector_only_in_the_pinned_effects():
    # The patch fires on the locked build's guarded chain, rejects a source
    # that no longer carries it, and leaves programs outside the pinned set
    # (filter/adjust among them) untouched.
    guarded = (
        "    } else if (5.0/6.0 <= h && h < 1.0) {\n"
        "        rgb = vec3(c, 0.0, x);\n"
        "    } else {\n"
        "        rgb = vec3(0.0, 0.0, 0.0);\n"
        "    }"
    )
    wrapped = build_module._adapt_source("classicNoisedeck/coalesce", "coalesce", guarded)
    assert wrapped == (
        "    } else {\n"
        "        rgb = vec3(c, 0.0, x);\n"
        "    }"
    )
    assert build_module._adapt_source("filter/adjust", "adjust", guarded) == guarded
    with pytest.raises(ValueError):
        build_module._adapt_source("classicNoisedeck/coalesce", "coalesce", "vec3 rgb;")


def test_bundled_feedback_hsv2rgb_takes_raw_h_at_the_last_sector():
    # Mirrors the sibling's feedback-hue-wrap test: upstream 8395d1da made
    # hsv2rgb's last sector the chain's else branch, so a compiler that folds
    # the callee's fract() into the caller's renders raw h = 1.0 as the colour
    # of h = 0.0 instead of black. The bundled kernel's own hsv2rgb is
    # evaluated twice: once through the port runtime's fract, once through an
    # identity fract that reproduces the folded-compiler case.
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__feedback__feedback.py"
    ).read_text()
    start = kernel.index("    def hsv2rgb__vec3(hsv):")
    end = kernel.index("\n    def ", start + 1)
    source = textwrap.dedent(kernel[start:end])

    rt = Runtime()

    class _FoldedRt:
        # The folded case: hsv2rgb's own fract() compiles away, as Mesa did
        # before the fix, so the raw h reaches the sector chain unchanged.
        def __getattr__(self, name):
            return getattr(rt, name)

        def component_wise(self, name, *args, **kwargs):
            if name == "fract":
                return args[0]
            return rt.component_wise(name, *args, **kwargs)

    plain_ns = {"rt": rt}
    exec(source, plain_ns)
    hsv2rgb = plain_ns["hsv2rgb__vec3"]
    folded_ns = {"rt": _FoldedRt()}
    exec(source, folded_ns)
    hsv2rgb_folded = folded_ns["hsv2rgb__vec3"]
    vec = lambda *comps: rt.construct(3, *comps)

    # With the fold reproduced, raw h = 1.0 reaches the last sector (the else
    # branch). There x is 0, so the colour is that of h = 0.0, not black.
    assert hsv2rgb_folded(vec(1.0, 1.0, 1.0)).tolist() == [1.0, 0.0, 0.0]
    assert hsv2rgb_folded(vec(1.0, 1.0, 1.0)).tolist() == hsv2rgb_folded(vec(0.0, 1.0, 1.0)).tolist()
    assert hsv2rgb(vec(1.0, 1.0, 1.0)).tolist() == hsv2rgb(vec(0.0, 1.0, 1.0)).tolist()
    assert hsv2rgb(vec(1.25, 1.0, 1.0)).tolist() == hsv2rgb(vec(0.25, 1.0, 1.0)).tolist()
    # Steps of 1/256 are exact in float32 and their fract() wrap is exact too,
    # so the wrapped and unwrapped calls must agree bit for bit.
    for step in range(-256, 512):
        h = step / 256
        assert hsv2rgb(vec(h, 0.75, 1.0)).tolist() == hsv2rgb(vec(h - math.floor(h), 0.75, 1.0)).tolist(), f"h = {h}"


def test_transpiler_applies_the_upstream_8bit_output_quantization():
    # Upstream a1a3fa2a quantizes canonical effect output to 8-bit color in
    # classicNoisedeck/glitch (before scanlines/snow) and filter/crt (before
    # the base_color blend). The locked CDN build in bundle-lock.json predates
    # that revision, so the transpiler injects the same statements.
    glitch = build_module._adapt_source("classicNoisedeck/glitch", "glitch", "color = glitch(uv);")
    assert glitch == (
        "color = glitch(uv);\n"
        "    color.rgb = floor(clamp(color.rgb, 0.0, 1.0) * 255.0 + 0.5) / 255.0;"
    )
    crt = build_module._adapt_source("filter/crt", "crt", "color = mix(base_color, color, alphaVal);")
    assert crt == (
        "vec3 effectColor8 = floor(clamp(color, 0.0, 1.0) * 255.0 + 0.5) / 255.0;\n"
        "    color = mix(base_color, effectColor8, alphaVal);"
    )
    # Other effects and programs are untouched.
    assert build_module._adapt_source("classicNoisedeck/glitch", "scanlines", "color = glitch(uv);") == "color = glitch(uv);"
    assert build_module._adapt_source("filter/crt", "depthKeys", "color = mix(base_color, color, alphaVal);") == "color = mix(base_color, color, alphaVal);"


def test_transpiler_mirrors_the_upstream_prng_boolean_mix():
    # Upstream Noisemaker d0ed94ae selects the prng() sign fold with a boolean
    # mix instead of three float ternaries, so software rasterizers build the
    # shared prelude promptly. The locked CDN build in bundle-lock.json predates
    # that revision, so the transpiler substitutes the d0ed94ae text verbatim in
    # every effect whose prelude carries prng().
    source = (
        "vec3 prng(vec3 p) {\n"
        "    p.x = p.x >= 0.0 ? p.x * 2.0 : -p.x * 2.0 + 1.0;\n"
        "    p.y = p.y >= 0.0 ? p.y * 2.0 : -p.y * 2.0 + 1.0;\n"
        "    p.z = p.z >= 0.0 ? p.z * 2.0 : -p.z * 2.0 + 1.0;\n"
        "    return vec3(pcg(uvec3(p))) / float(0xffffffffu);\n"
        "}\n"
    )
    adapted = build_module._adapt_source("synth/gabor", "gabor", source)
    assert "p = mix(-p * 2.0 + 1.0, p * 2.0, greaterThanEqual(p, vec3(0.0)));" in adapted
    assert "p.x >= 0.0" not in adapted and "p.y >= 0.0" not in adapted and "p.z >= 0.0" not in adapted
    # Any other source passes through without the substitution.
    assert build_module._adapt_source("synth/solid", "solid", "fragColor = color;") == "fragColor = color;"


def test_transpiler_mirrors_the_sibling_testPattern_digit_division_fix():
    # Mirror of the sibling's compile-glsl.js restoreIntegerDivision addition:
    # testPattern's numbered checkerboard divides its int digit accumulator in
    # place. Raw JS `/=` leaves a fractional digit and drops glyph-table
    # lookups; the lowered form truncates. Same exact source guards as the
    # sibling's pass — a changed canonical source must hard-fail, not silently
    # skip the rewrite.
    source = "int temp = number;\n        digits[i] = temp % 10;\n        temp /= 10;\n"
    adapted = build_module._adapt_source("synth/testPattern", "testPattern", source)
    assert "temp = int(temp / 10.0);" in adapted
    assert "temp /= 10;" not in adapted

    # Guards: a changed canonical source raises instead of skipping.
    import pytest
    with pytest.raises(ValueError):
        build_module._adapt_source("synth/testPattern", "testPattern", "int temp = number;\ntemp = temp - 10;")
    # Other effects keep the raw form.
    assert build_module._adapt_source("synth/pattern", "pattern", source) == source


def test_transpiler_mirrors_the_sibling_tile_aware_effect_stack():
    # Upstream Noisemaker 6cb1a3c3 makes classicNoisedeck/effects tile-aware:
    # block grids anchor to fullResolution, convolution steps measure one
    # full-image texel, input taps map through the tile mapping, and the
    # radial zoom clamps its tap under tiling. The locked CDN build predates
    # that revision, so the transpiler applies the same statements here.
    source = (
        "    float dx = size * (1.0 / resolution.x);\n"
        "    float dy = size * (1.0 / resolution.y);\n"
        "    return texture(inputTex, coord).rgb;\n"
        "    vec2 steps = 1.0 / resolution;\n"
        "    float amount = resolution.x / size;\n"
        "\tvec4 base = texture( inputTex, vec2( sx, sy ) );\n"
        "    if( mod( gl_FragCoord.x, dSize ) > size ) {\n"
        "        if( mod( gl_FragCoord.y, dSize ) > size ) {\n"
        "        if( mod( gl_FragCoord.y, dSize ) > size ) {\n"
        "    st *= resolution;\n"
        "    vec3 orig = texture(inputTex, st).rgb;\n"
        "    sum += texture(inputTex, st + vec2(j, i) * 0.004).rgb * strength;\n"
        "        vec4 tex = texture(inputTex, st + tapB);\n"
        "    vec2 imageSize = resolution;\n"
        "    } else if (5.0/6.0 <= h && h < 1.0) {\n"
        "        rgb = vec3(c, 0.0, x);\n"
        "    } else {\n"
        "        rgb = vec3(0.0, 0.0, 0.0);\n"
        "    }\n"
    )
    adapted = build_module._adapt_source("classicNoisedeck/effects", "effects", source)
    assert "float dx = size * (1.0 / fullResolution.x);" in adapted
    assert "float dy = size * (1.0 / fullResolution.y);" in adapted
    assert (
        "return texture(inputTex, (coord * fullResolution - tileOffset)"
        " / vec2(textureSize(inputTex, 0))).rgb;" in adapted
    )
    assert "vec2 steps = 1.0 / fullResolution;" in adapted
    assert "float amount = fullResolution.x / size;" in adapted
    assert (
        "vec4 base = texture( inputTex, (vec2( sx, sy ) * fullResolution"
        " - tileOffset) / vec2(textureSize(inputTex, 0)) );" in adapted
    )
    assert "mod( gl_FragCoord.x + tileOffset.x, dSize )" in adapted
    assert adapted.count("mod( gl_FragCoord.y + tileOffset.y, dSize )") == 2
    assert "st *= fullResolution;" in adapted
    assert (
        "vec3 orig = texture(inputTex, (st * fullResolution - tileOffset)"
        " / vec2(textureSize(inputTex, 0))).rgb;" in adapted
    )
    assert (
        "sum += texture(inputTex, ((st + vec2(j, i) * 0.004) * fullResolution"
        " - tileOffset) / vec2(textureSize(inputTex, 0))).rgb * strength;" in adapted
    )
    assert (
        "if (tileOffset.x != 0.0 || tileOffset.y != 0.0) {\n"
        "            vec2 tapBudget = vec2(256.0) * invFullResolution;\n"
        "            tapB = min(max(tapB, -tapBudget), tapBudget);\n"
        "        }" in adapted
    )
    assert (
        "vec4 tex = texture(inputTex, ((st + tapB) * fullResolution"
        " - tileOffset) / vec2(textureSize(inputTex, 0)));" in adapted
    )
    assert "vec2 imageSize = fullResolution;" in adapted
    # Guards: a changed canonical source raises instead of skipping.
    import pytest
    with pytest.raises(ValueError):
        build_module._adapt_source("classicNoisedeck/effects", "effects", "st *= resolution;")
    # Other effects keep the raw form.
    assert build_module._adapt_source("synth/pattern", "pattern", source) == source


def test_transpiler_mirrors_the_sibling_glyphmap_tiling_detection():
    # Upstream Noisemaker 6cb1a3c3 detects glyphMap tiling from the
    # full-image size differing from the local render size instead of from
    # tileOffset: the origin tile's offset is (0, 0), the same value the
    # runtime writes when not tiling.
    source = "bool isTileRendering = length(tileOffset) > 0.0;\n"
    adapted = build_module._adapt_source("filter/glyphMap", "glyphMap", source)
    assert adapted == (
        "bool isTileRendering = any(notEqual(fullResolution, resolution));\n"
    )
    # Guards: a changed canonical source raises instead of skipping.
    import pytest
    with pytest.raises(ValueError):
        build_module._adapt_source("filter/glyphMap", "glyphMap", "bool isTileRendering = false;")
    # Other effects keep the raw form.
    assert build_module._adapt_source("filter/glyphMap", "preview", source) == source


def test_bundled_effects_kernel_carries_the_tile_mapping():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python"
        / "classicNoisedeck__effects__effects.py"
    ).read_text()
    # Every input tap maps through the tile mapping and the block grids
    # anchor to fullResolution; the radial zoom clamps its tap under tiling.
    assert (
        "rt.binary(\"-\", rt.binary(\"*\", st, _u_fullResolution, 2, 'float'),"
        " _u_tileOffset, 2, 'float')" in kernel
    )
    assert (
        "tapBudget = rt.construct(2, rt.binary(\"*\","
        " rt.construct_raw(2, rt.f(256.0)), _u_invFullResolution, 2, 'float'))" in kernel
    )
    assert "rt.swizzle(_u_fullResolution, \"x\"), size, 1, \"float\")" in kernel
    # The untiled identity is exact: the old resolution-based form is gone.
    assert "rt.binary(\"*\", st, _u_resolution, 2, \"float\")" not in kernel


def test_bundled_glyphmap_kernel_detects_tiling_from_the_full_resolution():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "filter__glyphMap__glyphMap.py"
    ).read_text()
    # Tiling is detected from the full-image size differing from the local
    # render size; the origin tile's tileOffset is (0, 0), the same value the
    # runtime writes when not tiling.
    assert (
        "rt.component_wise(\"any\", rt.component_wise(\"notEqual\","
        " _u_fullResolution, resolution, width=2), width=2)" in kernel
    )
    assert "rt.length(_u_tileOffset)" not in kernel


def test_transpiler_mirrors_the_landscape_exposed_face_tie_break():
    # Upstream Noisemaker 7f3721e9 breaks the landscape voxel ray's edge ties
    # by exposure: a DDA step that crosses two boundaries at one distance
    # enters the cell beyond the edge, and the face the neighboring voxels
    # leave exposed wins over the fixed y/x/z priority, in the billboard pass
    # (toward = the ray's stepDir) and the fixed-light pass (toward =
    # ivec3(-1)). The locked CDN build in bundle-lock.json predates that
    # revision, so the transpiler applies the same statements here.
    source = (
        "    return fallback;\n"
        "}\n"
        "\n"
        "#if VIEW_MODE == 2\n"
        "    }\n"
        "    for (int step = 0; step < volumeSize * 3; step++) {\n"
        "        if (any(lessThan(cell, ivec3(0))) || any(greaterThanEqual(cell, ivec3(volumeSize))) || distance >= leave) break;\n"
        "        if (density > 0.0 && density >= threshold) {\n"
        "            vec3 worldNormal = forwardRotation(normal);\n"
        "            fragColor = vec4(lighting(texelFetch(volumeCache, atlas, 0).rgb, worldNormal, viewDirection), 1.0);\n"
        "        distance = min(min(nextT.x, nextT.y), nextT.z);\n"
        "        bvec3 crossed = lessThanEqual(nextT, vec3(distance));\n"
        "        normal = vec3(0.0);\n"
        "    // A ray crosses at most 3*N cells, including tied boundaries.\n"
        "    for (int step = 0; step < volumeSize * 3; step++) {\n"
        "        if (any(lessThan(cell, ivec3(0))) || distance >= leave) break;\n"
        "        if (density > 0.0 && density >= threshold) {\n"
        "            vec3 color = texelFetch(volumeCache, atlas, 0).rgb;\n"
        "        // Advance every tied axis so edge-only contacts cannot create stray voxels.\n"
        "        bvec3 crossed = lessThanEqual(nextT, vec3(distance));\n"
    )
    adapted = build_module._adapt_source("render/renderLandscape3d", "landscape", source)
    assert "bool voxelOccupied(ivec3 cell) {" in adapted
    assert "vec3 exposedFace(ivec3 cell, bvec3 crossed, ivec3 toward, vec3 normal) {" in adapted
    assert "vec3 worldNormal = forwardRotation(exposedFace(cell, crossed, stepDir, normal));" in adapted
    assert "normal = exposedFace(cell, crossed, ivec3(-1), normal);" in adapted
    # crossed lives across the loop so the hit branch sees the previous
    # step's crossing flags; both loops reassign it in place.
    assert adapted.count("bvec3 crossed = bvec3(false);") == 2
    assert adapted.count("crossed = lessThanEqual(nextT, vec3(distance));") == 2
    assert "bvec3 crossed = lessThanEqual(nextT, vec3(distance));" not in adapted
    # Guards: a changed canonical source raises instead of skipping.
    import pytest

    with pytest.raises(ValueError, match="renderLandscape3d exposed-face source changed"):
        build_module._adapt_source(
            "render/renderLandscape3d", "landscape", "    return fallback;\n}\n\n#if VIEW_MODE == 2\n"
        )
    # Other effects keep the raw form.
    assert build_module._adapt_source("render/renderLit3d", "renderLit3d", source) == source


def test_bundled_landscape_kernel_breaks_edge_ties_by_exposure():
    kernel = (
        Path(build_module.BUNDLE) / "kernels" / "python" / "render__renderLandscape3d__landscape.py"
    ).read_text()

    # Upstream 7f3721e9 (unified into the 2.x camera raymarch): a voxel edge
    # tie shows the exposed face, not the fixed y/x/z priority.
    assert "def voxelOccupied__ivec3(" in kernel
    assert "def exposedFace__ivec3_bvec3_ivec3_vec3(" in kernel
    assert (
        "worldNormal = forwardRotation__vec3(exposedFace__ivec3_bvec3_ivec3_vec3(cell, crossed, stepDir, normal))"
        in kernel
    )
    # crossed lives across the loop so the hit branch sees the previous
    # step's crossing flags, and the loop updates it in place.
    assert kernel.count("crossed = rt.construct(3, False)") >= 1
    assert kernel.count('crossed[:] = rt.component_wise("lessThanEqual", nextT') >= 1


def test_bundled_artifact_sets_match():
    bundle_dir = Path(build_module.BUNDLE)
    metadata = json.loads((bundle_dir / "metadata.json").read_text())
    lock = json.loads((bundle_dir / "bundle-lock.json").read_text())
    pass_keys = {
        render_pass["key"]
        for definition in metadata["effects"].values()
        for render_pass in definition["passes"]
        if render_pass["key"] is not None
    }
    kernel_files = {path.name for path in (bundle_dir / "kernels" / "python").iterdir()}

    assert set(lock["hashes"]) == pass_keys
    assert kernel_files == {build_module._file(key) for key in pass_keys}


def test_build_preserves_iterated_effect_and_pass_execution_metadata(tmp_path, monkeypatch):
    effect = {
        "id": "render/pointsRender",
        "namespace": "render",
        "func": "pointsRender",
        "params": {
            "iterationCount": {"type": "int", "default": 60, "cpuOnly": True},
            "iterations": {"type": "int", "default": 3, "uniform": "iterations"},
        },
        "textures": {"trail": {"width": "50%", "height": "50%", "format": "rgba32f"}},
        "passes": [
            {
                "name": "deposit",
                "program": "deposit",
                "inputs": {"trailTex": "trail"},
                "outputs": {"fragColor": "trail"},
                "uniforms": {"count": "iterations"},
                "repeat": "iterations",
                "blend": ["ONE", "ONE_MINUS_SRC_ALPHA"],
                "clear": False,
                "drawMode": "points",
                "count": "input",
                "countUniform": "iterations",
                "drawBuffers": 1,
                "conditions": {"runIf": [{"uniform": "iterations", "equals": 3}]},
            }
        ],
        "programs": {"deposit": "out vec4 fragColor; void main() { fragColor = vec4(1.0); }"},
    }
    monkeypatch.setattr(build_module, "fetch_effect", lambda _effect_id: effect)

    build_module.build([effect["id"]], out_dir=tmp_path)

    metadata = json.loads((tmp_path / "metadata.json").read_text())
    built = metadata["effects"][effect["id"]]
    assert built["kind"] == "filter"
    assert built["iterated"] is True
    assert built["textures"] == effect["textures"]
    assert built["passes"][0] == {
        **effect["passes"][0],
        "key": "render/pointsRender:deposit",
    }


def test_build_preserves_typed_effect_outputs_and_viewport(tmp_path, monkeypatch):
    effect = {
        "id": "synth3d/testVolume",
        "namespace": "synth3d",
        "func": "testVolume",
        "params": {"volumeSize": {"type": "int", "default": 4, "uniform": "volumeSize"}},
        "textures": {
            "volumeCache": {
                "width": {"param": "volumeSize", "default": 4},
                "height": {"param": "volumeSize", "power": 2, "default": 16},
            },
            "geoBuffer": {
                "width": {"param": "volumeSize", "default": 4},
                "height": {"param": "volumeSize", "power": 2, "default": 16},
            },
        },
        "passes": [
            {
                "name": "precompute",
                "program": "precompute",
                "inputs": {},
                "outputs": {"color": "volumeCache", "geoOut": "geoBuffer"},
                "drawBuffers": 2,
                "viewport": {
                    "width": {"param": "volumeSize", "default": 4},
                    "height": {"param": "volumeSize", "power": 2, "default": 16},
                },
            }
        ],
        "outputTex3d": "volumeCache",
        "outputGeo": "geoBuffer",
        "programs": {
            "precompute": (
                "layout(location = 0) out vec4 fragColor; "
                "layout(location = 1) out vec4 geoOut; "
                "void main() { fragColor = vec4(1.0); geoOut = vec4(0.0); }"
            )
        },
    }
    monkeypatch.setattr(build_module, "fetch_effect", lambda _effect_id: effect)

    build_module.build([effect["id"]], out_dir=tmp_path)

    built = json.loads((tmp_path / "metadata.json").read_text())["effects"][effect["id"]]
    assert built["kind"] == "generator"
    assert built["domain"] == "volume-generator"
    assert built["outputTex3d"] == "volumeCache"
    assert built["outputGeo"] == "geoBuffer"
    assert built["passes"][0]["viewport"] == effect["passes"][0]["viewport"]
    assert built["passes"][0]["outputs"] == {"fragColor": "volumeCache", "geoOut": "geoBuffer"}


def test_build_enables_javascript_vector_storage_for_noise3d(tmp_path, monkeypatch):
    effect = {
        "id": "synth3d/noise3d",
        "namespace": "synth3d",
        "func": "noise3d",
        "params": {},
        "textures": {},
        "passes": [
            {
                "name": "precompute",
                "program": "precompute",
                "inputs": {},
                "outputs": {"fragColor": "outputTex"},
            }
        ],
        "programs": {"precompute": "out vec4 fragColor; void main() { fragColor = vec4(1.0); }"},
    }
    calls = []
    emit_python = build_module.emit_python

    def capture_emit(*args, **kwargs):
        calls.append(kwargs)
        return emit_python(*args, **kwargs)

    monkeypatch.setattr(build_module, "fetch_effect", lambda _effect_id: effect)
    monkeypatch.setattr(build_module, "emit_python", capture_emit)
    monkeypatch.setattr(build_module, "_adapt_source", lambda _eid, _program, source: source)

    build_module.build([effect["id"]], out_dir=tmp_path)

    assert calls == [
        {
            "js_vector_storage": True,
            "atomic_compound": False,
            "effect_id": "synth3d/noise3d",
            "constant_divisors": {},
        }
    ]


def test_build_failure_preserves_existing_bundle(tmp_path, monkeypatch):
    out_dir = tmp_path / "bundle"
    kernel_dir = out_dir / "kernels" / "python"
    kernel_dir.mkdir(parents=True)
    (out_dir / "metadata.json").write_text("original metadata")
    (out_dir / "bundle-lock.json").write_text(json.dumps({"hashes": {"original:key": "original hash"}}))
    (kernel_dir / "original.py").write_text("original kernel")
    before = _tree_snapshot(out_dir)

    def fetch_effect(effect_id):
        if effect_id == "synth/fetchFailure":
            raise OSError("fetch failed")
        return _simple_effect(effect_id)

    monkeypatch.setattr(build_module, "fetch_effect", fetch_effect)
    monkeypatch.setattr(
        build_module, "emit_python", lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad kernel"))
    )

    with pytest.raises(RuntimeError) as exc_info:
        build_module.build(["synth/fetchFailure", "synth/kernelFailure"], out_dir=out_dir)

    assert "synth/fetchFailure" in str(exc_info.value)
    assert "synth/kernelFailure:main" in str(exc_info.value)
    assert _tree_snapshot(out_dir) == before


def test_build_replaces_stale_bundle_artifacts(tmp_path, monkeypatch):
    out_dir = tmp_path / "bundle"
    kernel_dir = out_dir / "kernels" / "python"
    kernel_dir.mkdir(parents=True)
    (out_dir / "metadata.json").write_text("{}")
    (out_dir / "bundle-lock.json").write_text(
        json.dumps({"source": "old", "version": "old", "hashes": {"synth/stale:old": "old hash"}})
    )
    (kernel_dir / "synth__stale__old.py").write_text("stale kernel")
    effect = _simple_effect()
    monkeypatch.setattr(build_module, "fetch_effect", lambda _effect_id: effect)

    build_module.build([effect["id"]], out_dir=out_dir)

    metadata = json.loads((out_dir / "metadata.json").read_text())
    lock = json.loads((out_dir / "bundle-lock.json").read_text())
    pass_keys = {
        render_pass["key"]
        for definition in metadata["effects"].values()
        for render_pass in definition["passes"]
        if render_pass["key"] is not None
    }
    assert pass_keys == {"synth/test:main"}
    assert set(lock["hashes"]) == pass_keys
    assert {path.name for path in (out_dir / "kernels" / "python").iterdir()} == {"synth__test__main.py"}


def test_export_kit_config_is_valid_and_matches_catalog():
    root = Path(__file__).resolve().parent.parent
    config_path = root / "export-kit" / "kit.config.json"
    assert config_path.is_file(), "missing export-kit/kit.config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    assert config.get("id") == "python"
    assert config.get("compat", {}).get("mode") == "list"

    for subtree in config.get("subtrees", []):
        assert (root / subtree["from"]).exists(), f"missing subtree source {subtree['from']}"
    for license_entry in config.get("licenses", []):
        assert (root / license_entry["from"]).is_file(), f"missing license source {license_entry['from']}"

    metadata_rel = config.get("compat", {}).get("fromBundleMetadata")
    assert metadata_rel is not None, "compat.fromBundleMetadata missing"
    metadata_path = root / metadata_rel
    assert metadata_path.is_file(), f"missing {metadata_rel}"

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    effects = metadata.get("effects", {})
    assert len(effects) == 203, "expected 203 catalog effects"
    for effect_id, effect in effects.items():
        assert effect.get("func"), f"effect {effect_id} should declare non-empty func"
        assert effect.get("domain"), f"effect {effect_id} should declare non-empty domain"

    pass_keys = {
        render_pass["key"]
        for effect in effects.values()
        for render_pass in effect.get("passes", [])
        if render_pass.get("key") is not None
    }

    lock_path = metadata_path.parent / "bundle-lock.json"
    assert lock_path.is_file(), "missing bundle-lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    assert len(lock.get("hashes", {})) == 294, "expected 294 locked program hashes"
    assert set(lock.get("hashes", {}).keys()) == pass_keys


def test_package_data_config_covers_runtime_bundle(tmp_path):
    """Regression guard: wheels and sdists must ship the runtime
    bundle. ``renderer.bundle_dir()`` loads metadata.json, bundle-lock.json and
    bundle/kernels/python/*.py from the installed package directory, so the
    [tool.setuptools.package-data] globs must match those paths."""
    import tomllib

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    patterns = data["tool"]["setuptools"]["package-data"]["noisemaker_cpu"]

    from noisemaker_cpu.renderer import bundle_dir

    bundle = Path(bundle_dir())
    runtime_files = [bundle / "metadata.json", bundle / "bundle-lock.json"]
    runtime_files += sorted((bundle / "kernels" / "python").glob("*.py"))

    assert runtime_files, "bundle runtime files missing from source tree"

    def fnmatch(python_path, pattern):
        import fnmatch as _fnmatch

        posix = python_path.relative_to(bundle.parent.parent).as_posix()
        return _fnmatch.fnmatch(posix, f"noisemaker_cpu/{pattern}")

    for runtime_file in runtime_files:
        assert any(fnmatch(runtime_file, pattern) for pattern in patterns), (
            f"{runtime_file.name} is not covered by package-data patterns {patterns}; "
            "built distributions would omit a runtime-required file"
        )


def test_transpiler_substitutes_the_locked_build_program_sources():
    # The bundle is built from the locked CDN build, whose program sources
    # predate behavior upstream Noisemaker b71a896a ships natively. The
    # transpiler substitutes the newer program source verbatim for exactly
    # the locked build's text, so the shipped kernels keep the behavior the
    # CPU authority's canonical kernels encode while the lock keeps the
    # published fetch pin.
    for (effect_id, program), entry in build_module._LOCKED_BUILD_PROGRAM_SOURCES.items():
        adapted = build_module._adapt_source(effect_id, program, entry["locked"])
        if (effect_id, program) == ("synth/media", "mediaInput"):
            assert "uniform vec2 tileOffset;" in adapted
            assert "gl_FragCoord.xy + tileOffset" in adapted
        if (effect_id, program) == ("synth3d/cellularAutomata3d", "simulate"):
            assert "uniform int colorMode;" in adapted
            assert "vec4 packState(float alive, float age)" in adapted
        assert adapted != entry["locked"]


def test_transpiler_mirrors_cellular_automata3d_age_state():
    source = (
        "uniform float weight;\nuniform bool resetState;\n"
        "out vec4 fragColor;\n"
        "float hash3(vec3 p) {\n"
        "    p = p + float(seed) * 0.1;\n"
        "    p = fract(p * vec3(0.1031, 0.1030, 0.0973));\n"
        "    p += dot(p, p.yxz + 33.33);\n"
        "    return fract((p.x + p.y) * p.z);\n}\n"
        "int countMooreNeighbors(ivec3 voxel, int volSize) { return 0; }\nvoid main() {\n"
        "fragColor = vec4(alive, alive, alive, 1.0);\n"
        "fragColor = vec4(finalAlive, finalAlive, finalAlive, 1.0);\n}\n"
    )
    adapted = build_module._adapt_source("synth3d/cellularAutomata3d", "simulate", source)
    assert "uniform int colorMode;" in adapted
    assert "if (colorMode == 1) return vec4(alive, age, 0.0, 1.0);" in adapted
    assert "fragColor = packState(alive, age);" in adapted
    assert "fragColor = packState(finalAlive, finalAge);" in adapted
    assert build_module._adapt_source("synth3d/cellularAutomata3d", "precompute", source) == source
    import pytest
    with pytest.raises(ValueError, match="cellularAutomata3d state source changed"):
        changed = source.replace("fragColor = vec4(alive, alive, alive, 1.0);", "fragColor = vec4(1.0);")
        build_module._adapt_source("synth3d/cellularAutomata3d", "simulate", changed)


def test_bundled_points_agent_kernels_carry_behavior_local_texture_inputs():
    """The c4f7cdd7 behavior-local particle texture inputs: every points agent
    kernel colors particles from diffuseTex through the gated selectedDiffuse
    helper, and the field-mapped behaviors read fieldTex/heightTex gated on
    fieldActive instead of plain inputTex."""
    kernel_dir = Path(build_module.BUNDLE) / "kernels" / "python"
    agents = [
        "points__attractor__agent.py",
        "points__buddhabrot__agent.py",
        "points__dla__agent.py",
        "points__flock__agent.py",
        "points__flow__agent.py",
        "points__hydraulic__agent.py",
        "points__lenia__agentField.py",
        "points__life__agent.py",
        "points__physarum__agent.py",
        "points__physical__agent.py",
    ]
    for name in agents:
        kernel = (kernel_dir / name).read_text()
        assert '_u_diffuseTex = T["diffuseTex"]' in kernel, name
        assert 'U.get("diffuseActive", rt.f(0.0))' in kernel, name
    for name in ("points__dla__agent.py", "points__flow__agent.py", "points__physarum__agent.py"):
        kernel = (kernel_dir / name).read_text()
        assert 'U.get("fieldActive", rt.f(0.0))' in kernel, name
    hydraulic = (kernel_dir / "points__hydraulic__agent.py").read_text()
    assert '_u_heightTex = T["heightTex"]' in hydraulic
    assert 'U.get("fieldActive", rt.f(0.0))' in hydraulic
    life = (kernel_dir / "points__life__agent.py").read_text()
    # The diffuse branch precedes the type-color fallback the locked source had.
    assert life.index('if rt.binary(">", _u_diffuseActive') < life.index("if _u_useTypeColor:")


def test_bundled_points_agent_kernels_carry_base_color_memory():
    """The 12751c78 per-behavior base-color memory: every base-color agent
    kernel reads baseColorTex, writes outBaseColor through keptBaseColor, and
    the dla/flow/physarum field sampler answers to the upstream heightTex
    name."""
    kernel_dir = Path(build_module.BUNDLE) / "kernels" / "python"
    for name in (
        "points__attractor__agent.py",
        "points__buddhabrot__agent.py",
        "points__dla__agent.py",
        "points__flock__agent.py",
        "points__flow__agent.py",
        "points__hydraulic__agent.py",
        "points__lenia__agentField.py",
        "points__physarum__agent.py",
        "points__physical__agent.py",
    ):
        kernel = (kernel_dir / name).read_text()
        assert '_u_baseColorTex = T["baseColorTex"]' in kernel, name
        assert "keptBaseColor__" in kernel and "baseColor__" in kernel, name
    for name in ("points__dla__agent.py", "points__flow__agent.py", "points__physarum__agent.py"):
        kernel = (kernel_dir / name).read_text()
        assert "_u_fieldTex" not in kernel and '_u_heightTex = T["heightTex"]' in kernel, name
    lenia = (kernel_dir / "points__lenia__agentField.py").read_text()
    assert '_u_fieldTex = T["fieldTex"]' in lenia
    life = (kernel_dir / "points__life__agent.py").read_text()
    assert '_u_baseColorTex = T["baseColorTex"]' in life


def test_bundled_points_catalog_carries_base_color_memory_contract():
    """The 2.x per-behavior base-color memory contract: each base-color
    behavior declares its global_<behavior>_base_color memory (sized by
    stateSize, rgba8), binds it through baseColorTex/outBaseColor, and the
    agent pass draws to four buffers."""
    effects = json.loads((Path(build_module.BUNDLE) / "metadata.json").read_text())["effects"]
    for eid in (
        "points/attractor",
        "points/buddhabrot",
        "points/dla",
        "points/flock",
        "points/flow",
        "points/hydraulic",
        "points/lenia",
        "points/physarum",
        "points/physical",
    ):
        behavior = eid.split("/")[1]
        memory = f"global_{behavior}_base_color"
        effect = effects[eid]
        assert effect["textures"][memory] == {
            "width": {"param": "stateSize", "default": 256},
            "height": {"param": "stateSize", "default": 256},
            "format": "rgba8",
        }, eid
        agent = next(p for p in effect["passes"] if p["program"].startswith("agent"))
        assert agent["inputs"]["baseColorTex"] == memory, eid
        assert agent["outputs"]["outBaseColor"] == memory, eid
        assert agent["drawBuffers"] == 4, eid
    life_eff = effects["points/life"]
    assert life_eff["textures"]["global_life_base_color"] == {
        "width": {"param": "stateSize", "default": 256},
        "height": {"param": "stateSize", "default": 256},
        "format": "rgba8",
    }
    life = next(p for p in life_eff["passes"] if p["program"] == "agent")
    assert life["drawBuffers"] == 4 and life["inputs"]["baseColorTex"] == "global_life_base_color"


def test_bundled_points_catalog_carries_published_texture_param_contract():
    """The published 2.x parameter contract: the points behaviors expose their
    diffuse/field surface params with the colorModeUniform fallback, the
    field/height maps default to none (the kernel gates on fieldActive), and
    pointsEmit declares heightTex and diffuseTex for particle pipeline
    forwarding."""
    effects = json.loads((Path(build_module.BUNDLE) / "metadata.json").read_text())["effects"]
    for eid in (
        "points/attractor",
        "points/buddhabrot",
        "points/dla",
        "points/flock",
        "points/flow",
        "points/hydraulic",
        "points/lenia",
        "points/physarum",
        "points/physical",
    ):
        spec = effects[eid]["params"]["diffuseTex"]
        assert spec["type"] == "surface" and spec["default"] == "none", eid
        assert spec["colorModeUniform"] == "diffuseActive", eid
    for eid in ("points/dla", "points/flow", "points/physarum"):
        spec = effects[eid]["params"]["heightTex"]
        assert spec["default"] == "none" and spec["colorModeUniform"] == "fieldActive", eid
        assert effects[eid]["paramAliases"] == {"fieldTex": "heightTex"}, eid
    spec = effects["points/hydraulic"]["params"]["heightTex"]
    assert spec["default"] == "none" and spec["colorModeUniform"] == "fieldActive"
    spec = effects["points/life"]["params"]["diffuseTex"]
    assert spec["default"] == "none" and spec["colorModeUniform"] == "diffuseActive"
    emit = effects["render/pointsEmit"]
    assert emit["params"]["diffuseTex"]["type"] == "surface"
    assert emit["params"]["heightTex"]["type"] == "surface"
    init = next(p for p in emit["passes"] if p["program"] == "init")
    assert init["inputs"]["inputTex"] == "inputTex"


def test_adapt_source_is_idempotent_on_2x_upstream_shader_shapes_and_fails_closed():
    """Already-landed 2.x upstream shader forms pass _adapt_source without
    duplication, while unrecognized drift still raises ValueError."""
    import pytest

    hsv_wrapped = (
        "    } else {\n"
        "        // wrapped last sector\n"
        "        rgb = vec3(c, 0.0, x);\n"
        "    }"
    )
    assert build_module._adapt_source("filter/feedback", "feedback", hsv_wrapped) == hsv_wrapped
    assert build_module._adapt_source("classicNoisedeck/bitEffects", "bitEffects", hsv_wrapped) == hsv_wrapped

    ns_2x = "uint s = nm_seed_u32(seed);\nfloat r = nm_rand_f32(s, 0u);"
    assert build_module._adapt_source("synth/navierStokes", "nsSplat", ns_2x) == ns_2x
    with pytest.raises(ValueError, match="navierStokes hash11 source changed"):
        build_module._adapt_source("synth/navierStokes", "nsSplat", "float r = 0.0;")

    glitch_2x = (
        "color = glitch(uv);\n"
        "    color.rgb = floor(clamp(color.rgb, 0.0, 1.0) * 255.0 + 0.5) / 255.0;"
    )
    assert build_module._adapt_source("classicNoisedeck/glitch", "glitch", glitch_2x) == glitch_2x

    crt_2x = (
        "vec3 effectColor8 = floor(clamp(color, 0.0, 1.0) * 255.0 + 0.5) / 255.0;\n"
        "    color = mix(base_color, effectColor8, alphaVal);"
    )
    assert build_module._adapt_source("filter/crt", "crt", crt_2x) == crt_2x
    with pytest.raises(ValueError, match="crt canonical mix pattern changed"):
        build_module._adapt_source("filter/crt", "crt", "color = base_color;")

    glyph_2x = "bool isTileRendering = any(notEqual(fullResolution, resolution));"
    assert build_module._adapt_source("filter/glyphMap", "glyphMap", glyph_2x) == glyph_2x

    poly_2x = "float m = smoothing > 0.0 ? smoothstep(radius, radius - smoothing, d) : float(d < radius);"
    assert build_module._adapt_source("synth/polygon", "shape", poly_2x) == poly_2x
    with pytest.raises(ValueError, match="polygon degenerate smoothing source changed"):
        build_module._adapt_source("synth/polygon", "shape", "float m = 0.0;")

    landscape_2x = (
        "bool voxelOccupied(ivec3 cell) { return false; }\n"
        "vec3 exposedFace(ivec3 cell, bvec3 crossed, ivec3 toward, vec3 normal) { return normal; }\n"
        "bvec3 crossed = bvec3(false);\n"
        "vec3 worldNormal = forwardRotation(exposedFace(cell, crossed, stepDir, normal));\n"
    )
    assert build_module._adapt_source("render/renderLandscape3d", "landscape", landscape_2x) == landscape_2x

    hg_2x = (
        "uniform float heightOffset;\nuniform float aspectInv;\n"
        "float gridDepth = gridScale * aspectInv;\n"
        "        (0.5 - uv.y) * gridDepth, 1.0);"
    )
    assert build_module._adapt_source("points/heightGrid", "agent", hg_2x) == hg_2x

    hm_2x = (
        "uniform float baseHeight;\nuniform float aspect;\nuniform float aspectInv;\n"
        "ivec2 terrainSpan() { return ivec2(1); }\n"
        "ivec2 terrainColumn(ivec2 column) { return column; }\n"
        "bool inTerrain(ivec2 column) { return true; }\n"
        "float columnHeight(ivec2 column) {\n"
        "    if (!inTerrain(column)) return 0.0;\n"
        "}\n"
    )
    assert build_module._adapt_source("synth3d/heightmap3d", "precompute", hm_2x) == hm_2x


def test_adapt_source_rewrites_chrome_blur_reciprocal_and_bundled_kernels_match():
    src_h = "vec2 dirPx = vec2(1.0, 0.0);\nfloat radius = mix(1.0, 16.0, smoothness / 100.0);"
    src_v = "vec2 dirPx = vec2(0.0, 1.0);\nfloat radius = mix(1.0, 16.0, smoothness / 100.0);"
    expected_rhs = "mix(1.0, 16.0, float(float(smoothness) * float(1.0 / 100.0)))"

    for prog, src in (("chBlurH", src_h), ("chBlurV", src_v)):
        adapted = build_module._adapt_source("filter/chrome", prog, src)
        assert expected_rhs in adapted
        assert "smoothness / 100.0" not in adapted
        assert build_module._adapt_source("filter/chrome", prog, adapted) == adapted

    with pytest.raises(ValueError, match="filter/chrome blur radius source changed"):
        build_module._adapt_source("filter/chrome", "chBlurH", "vec2 dirPx = vec2(1.0, 0.0);\nfloat radius = 1.0;")

    # Non-blur chrome pass and unrelated effects remain untouched.
    map_src = "float radius = mix(1.0, 16.0, smoothness / 100.0);"
    assert build_module._adapt_source("filter/chrome", "chMap", map_src) == map_src
    assert build_module._adapt_source("filter/blur", "blur", src_h) == src_h

    # Bundled kernels carry the float32 reciprocal multiplication, not `/ 100.0`.
    expected_py = (
        'rt.construct(1, rt.binary("*", rt.construct(1, _u_smoothness), '
        'rt.construct(1, rt.f(0.01)), 1, "float"))'
    )
    for name in ("filter__chrome__chBlurH.py", "filter__chrome__chBlurV.py"):
        kernel = (Path(build_module.BUNDLE) / "kernels" / "python" / name).read_text()
        assert expected_py in kernel, name
        assert 'rt.binary("/", _u_smoothness, rt.f(100.0), 1, "float")' not in kernel, name


def test_adapt_source_and_lowering_for_rotate_and_halftone_and_bundled_kernels():
    rotate_src = (
        "mat2 rotate2D(float angle) {\n"
        "    float c = cos(angle);\n"
        "    float s = sin(angle);\n"
        "    return mat2(c, -s, s, c);\n"
        "}\n"
        "void main() {\n"
        "    uv = rotate2D(-angle * TAU / 360.0) * uv;\n"
        "}\n"
    )
    adapted_rotate = build_module._adapt_source("filter/rotate", "rot", rotate_src)
    assert "rotate2D(float(-angle * float(TAU * float(1.0 / 360.0))))" in adapted_rotate
    assert "rotate2D(-angle * TAU / 360.0)" not in adapted_rotate
    assert build_module._adapt_source("filter/rotate", "rot", adapted_rotate) == adapted_rotate

    with pytest.raises(ValueError, match="filter/rotate angle expression changed"):
        build_module._adapt_source("filter/rotate", "rot", "void main() { uv = uv; }\n")

    # Unrelated effects and programs stay untouched by the filter/rotate source rule.
    assert build_module._adapt_source("filter/blur", "rot", rotate_src) == rotate_src
    assert build_module._adapt_source("filter/rotate", "other", rotate_src) == rotate_src

    rotate_py = (
        '    def rotate2D__float(angle):\n'
        '        c = rt.component_wise("cos", angle, width=1)\n'
        '        s = rt.component_wise("sin", angle, width=1)\n'
        '        return rt.construct(4, c, rt.unary("-", s), s, c)\n'
        '    def main__void():\n'
        '        ((_vector_write_0_0 := rt.swizzle(rt.matrix_mult(rotate2D__float(expr), uv, 2), "x")), '
        '(_vector_write_0_1 := rt.swizzle(rt.matrix_mult(rotate2D__float(expr), uv, 2), "y")), '
        'uv.__setitem__(0, _vector_write_0_0), uv.__setitem__(1, _vector_write_0_1), uv)[-1]\n'
    )
    lowered_rotate = build_module._adapt_emitted_python("filter/rotate", "rot", rotate_py)
    assert "c = rt.metal_cos(angle)" in lowered_rotate
    assert "s = rt.metal_sin(angle)" in lowered_rotate
    assert "rt.metal_rotate_mat2_vec2(rotate2D__float(expr), uv)" in lowered_rotate
    assert "rt.matrix_mult" not in lowered_rotate
    assert build_module._adapt_emitted_python("filter/rotate", "rot", lowered_rotate) == lowered_rotate

    with pytest.raises(ValueError, match="filter/rotate rotate2D lowering target changed"):
        build_module._adapt_emitted_python("filter/rotate", "rot", "def main__void():\n    pass\n")

    halftone_py = (
        '    def rotate2D__vec2_float(v, angleDeg):\n'
        '        v = rt.copy(v, "float")\n'
        '        return rt.construct(2, rt.matrix_mult(rt.construct(4, co, rt.unary("-", si), si, co), v, 2))\n'
    )
    lowered_halftone = build_module._adapt_emitted_python("filter/halftone", "halftone", halftone_py)
    assert 'return rt.metal_rotate_mat2_vec2((co, rt.unary("-", si), si, co), v)' in lowered_halftone
    assert "rt.matrix_mult" not in lowered_halftone
    assert build_module._adapt_emitted_python("filter/halftone", "halftone", lowered_halftone) == lowered_halftone

    with pytest.raises(ValueError, match="filter/halftone rotate2D lowering target changed"):
        build_module._adapt_emitted_python("filter/halftone", "halftone", "def main__void():\n    pass\n")

    # Bundled kernels carry the Metal trig and fused 2x2 rotation lowerings.
    rotate_kernel = (Path(build_module.BUNDLE) / "kernels" / "python" / "filter__rotate__rot.py").read_text()
    assert "c = rt.metal_cos(angle)" in rotate_kernel
    assert "s = rt.metal_sin(angle)" in rotate_kernel
    assert "rt.metal_rotate_mat2_vec2(rotate2D__float(" in rotate_kernel
    assert "rt.f(0.002777777777777778)" in rotate_kernel
    assert "rt.matrix_mult" not in rotate_kernel

    halftone_kernel = (Path(build_module.BUNDLE) / "kernels" / "python" / "filter__halftone__halftone.py").read_text()
    assert 'return rt.metal_rotate_mat2_vec2((co, rt.unary("-", si), si, co), v)' in halftone_kernel
    assert "rt.matrix_mult" not in halftone_kernel



def test_integer_perlin_lowers_metal_angle_and_interpolation():
    source = (Path(__file__).parent / "data/perlin-boundary-source.glsl").read_text(encoding="utf-8")
    defines = {"DIMENSIONS": "int"}
    norm = build_module.normalize(source, defines)
    raw = build_module.emit_python(
        build_module.parse(norm["source"]),
        norm["outputs"],
        norm["varyings"],
        effect_id="synth/perlin",
        constant_divisors=defines,
    )
    lower = build_module._adapt_emitted_python
    emitted = lower("synth/perlin", "perlin", raw)
    assert "rt.metal_cos(angle), rt.metal_sin(angle)" in emitted
    assert "rt.fma32(quintic__float(x), rt.f32(b - a), a)" in emitted
    assert "rt.f32(rt.f32(_u_time * _u_speed) * g.TAU)" in emitted
    assert emitted == (Path(build_module.BUNDLE) / "kernels/python/synth__perlin__perlin.py").read_text()
    assert lower("synth/perlin", "perlin", emitted) == emitted
    assert lower("synth/other", "perlin", raw) == raw
    with pytest.raises(ValueError, match="synth/perlin"):
        lower("synth/perlin", "perlin", raw.replace("timeAngle =", "renamed ="))
