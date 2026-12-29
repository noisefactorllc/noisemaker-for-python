"""Texture samplers — nearest, bottom-left-flipped nearest, and bilinear.

Faithful port of noisemaker-cpu `src/runtime/sampler.js`. Every sampler
clamps to the edge texel for out-of-range `u`/`v` (no wraparound).

GLSL samplers address rows from the bottom, but `Surface` storage stays
top-down (for fast Canvas/ImageData and PNG handoff). `sample_nearest`
addresses storage rows directly (no flip). `sample_nearest_bottom_left` and
`sample_bilinear` flip the *integer texel row* (`y = height - 1 - shader_y`)
rather than the normalized coordinate (`1 - v`) — `1 - v` is wrong exactly on
texel boundaries. The flip is only observable on a non-uniform texture (a solid
input renders identically either way), which is why it must match the GL
bottom-left convention that texelFetch uses.

`sample_bilinear` mirrors the JS precision behavior: the four taps are read
at full (float64) precision and blended, and only the final per-channel
result is rounded to float32 (`Math.fround` <-> `numpy.float32`), matching
JS's implicit float64 widening of Float32Array reads.
"""

from __future__ import annotations

import math

import numpy as np

_F32 = np.float32


def _clamp(value, lo, hi):
    # JS `clamp` is a ternary, not a min/max pair: a NaN compares false on
    # both sides and passes through unchanged (Math.min/max would too).
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


def _floor(value):
    """JS ``Math.floor`` over a float: NaN/Infinity stay floats (Python's
    ``math.floor`` raises on them). The caller clamps afterwards, so +/-
    Infinity land on the edge texel exactly like the oracle's sampler, while
    a NaN coordinate stays NaN and reads the undefined texel (NaN channels)."""
    return float(np.floor(value))


def _undefined_texel() -> np.ndarray:
    """A NaN uv reads `data[NaN]` in the oracle: every channel is `undefined`,
    which a Float32Array assignment coerces to NaN."""
    return np.array([np.nan, np.nan, np.nan, np.nan], dtype=_F32)


def sample_nearest(surface, u: float, v: float) -> np.ndarray:
    """Nearest-neighbor sample, addressing storage rows top-down (no flip)."""
    width = surface.width
    height = surface.height
    # Widen to float64 first: JS reads the uv out of a Float32Array and
    # multiplies in double, so `u * width` must not be a float32 product
    # (numpy keeps np.float32 scalars at float32, which rounds 5/6 * 6 up to
    # exactly 5 and lands one texel to the right).
    u = float(u)
    v = float(v)
    x = _clamp(_floor(u * width), 0, width - 1)
    y = _clamp(_floor(v * height), 0, height - 1)
    if not (math.isfinite(x) and math.isfinite(y)):
        return _undefined_texel()
    source = (int(y) * width + int(x)) * 4
    return surface.data[source : source + 4].astype(np.float32)


def sample_nearest_bottom_left(surface, u: float, v: float) -> np.ndarray:
    """Nearest-neighbor sample with GLSL bottom-left row addressing.

    Flips the integer texel row (`height - 1 - shader_y`), not the
    normalized `v` coordinate, so results stay correct exactly on texel
    boundaries.
    """
    width = surface.width
    height = surface.height
    # See sample_nearest: the scaled product must be float64 like JS.
    u = float(u)
    v = float(v)
    x = _clamp(_floor(u * width), 0, width - 1)
    shader_y = _clamp(_floor(v * height), 0, height - 1)
    if not (math.isfinite(x) and math.isfinite(shader_y)):
        return _undefined_texel()
    y = height - 1 - int(shader_y)
    source = (y * width + int(x)) * 4
    return surface.data[source : source + 4].astype(np.float32)


def sample_nearest_texel_bottom_left(surface, u: float, v: float) -> np.ndarray:
    def texel(coordinate, size):
        # Literal `Math.fround(u * size)` on a double-widened read. (For a
        # float32 coordinate this matches the float32 product exactly, since
        # c * size is exact in float64 — so this widens for clarity, not
        # because the texel changes. Unlike sample_nearest, no texel moves
        # here; fround simply rounds 4.99999988 up to 5.0 for 5/6 * 6.)
        scaled = float(_F32(float(coordinate) * size))
        return size - 1 if math.isnan(scaled) else int(_clamp(_floor(scaled), 0, size - 1))

    x = texel(u, surface.width)
    y = surface.height - 1 - texel(v, surface.height)
    source = (y * surface.width + x) * 4
    return surface.data[source : source + 4].astype(np.float32)


def sample_bilinear(surface, u: float, v: float) -> np.ndarray:
    """Bilinear sample, half-texel-centered, clamped to edge, GL bottom-left row
    addressing (flips the integer texel row, like sample_nearest_bottom_left)."""
    width = surface.width
    height = surface.height
    data = surface.data

    # Widen to float64 first, exactly like the nearest samplers: the oracle
    # computes `u * width - 0.5` in double (a Float32Array read widens), so a
    # float32 uv must not produce a float32 product/subtract. For width 3 and
    # u = float32(5/6) the float32 path gives px = 2.0 (a different tap pair)
    # where the oracle gives 1.9999999403953552, and for u = float32(5/12) it
    # gives 0.75 where the oracle gives 0.7499999701976776 (different weights).
    u = float(u)
    v = float(v)

    px = _clamp(u * width - 0.5, 0, width - 1)
    py = _clamp(v * height - 0.5, 0, height - 1)
    if not (math.isfinite(px) and math.isfinite(py)):
        # A NaN uv reads undefined taps on both engines (the clamp above
        # passes NaN through; +/-Infinity clamps to the edge before this).
        return _undefined_texel()
    x0 = int(_floor(px))
    y0 = int(_floor(py))
    x1 = min(x0 + 1, width - 1)
    y1 = min(y0 + 1, height - 1)
    tx = px - x0
    ty = py - y0

    row0 = (height - 1 - y0) * width * 4
    row1 = (height - 1 - y1) * width * 4
    p00 = row0 + x0 * 4
    p10 = row0 + x1 * 4
    p01 = row1 + x0 * 4
    p11 = row1 + x1 * 4

    # Widen to float64 first, matching JS's implicit widening of
    # Float32Array reads to double before arithmetic.
    c00 = data[p00 : p00 + 4].astype(np.float64)
    c10 = data[p10 : p10 + 4].astype(np.float64)
    c01 = data[p01 : p01 + 4].astype(np.float64)
    c11 = data[p11 : p11 + 4].astype(np.float64)

    top = c00 + (c10 - c00) * tx
    bottom = c01 + (c11 - c01) * tx
    # Math.fround happens once, at the very end, in the JS source.
    return (top + (bottom - top) * ty).astype(np.float32)
