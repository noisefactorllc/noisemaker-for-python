"""Apple M4 Metal quarter-turn trig lowering — bit-exact port of the
`metalQuarterTurnSin` / `metalQuarterTurnCos` / `metalRotateMat2Vec2` helpers in
noisemaker-cpu `src/csl/glsl-runtime.js` (the sibling's authority lowering for
`filter/rotate`'s rotate2D, matching Apple M4 ANGLE Metal fast-math codegen).

Mirrors the JS pipeline exactly:
  * a multi-term float32 FMA quarter-turn reduction `x * (2 / pi) - q`
    (`fma32` is the exactly rounded float32 fused multiply-add of float32
    operands, via a 2Sum-style error term and a next-float32 neighbor probe),
  * the hardware `sin_pt_2` product `y * P(y)` with UQ0.23 input truncation
    and accumulator bias,
  * and the column-major 2x2 rotation-matrix multiply on Metal's FMA schedule
    `fma(c, vx, f32(s * vy))` / `fma(c, vy, f32((-s) * vx))`.
"""

from __future__ import annotations

import math
import struct

import numpy as np


def _f32(x) -> float:
    """JS Math.fround."""
    return float(np.float32(x))


def _f32_bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


def _bits_to_f32(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits & 0xFFFFFFFF))[0]


TWO_OVER_PI = 2 / math.pi
TWO_OVER_PI_HI = _f32(TWO_OVER_PI)
TWO_OVER_PI_LO = _f32(TWO_OVER_PI - TWO_OVER_PI_HI)
TWO_OVER_PI_LO2 = _f32((TWO_OVER_PI - TWO_OVER_PI_HI) - TWO_OVER_PI_LO)
UQ0_23_SCALE = 8388608
SIN_PT2_BIAS = 2.0**-26
HALF_PI = math.pi / 2


def fma32(a, b, c) -> float:
    """Exactly rounded float32 fused multiply-add of float32 operands."""
    a = float(a)
    b = float(b)
    c = float(c)
    product = a * b
    total = product + c
    back = total - product
    error = (product - (total - back)) + (c - back)
    rounded = _f32(total)
    if error == 0 or rounded == total:
        return rounded
    toward_sum = 1 if total > rounded else -1
    if rounded == 0:
        neighbor = toward_sum * _bits_to_f32(1)
    else:
        bits = _f32_bits(rounded)
        bits += 1 if (rounded > 0) == (toward_sum > 0) else -1
        neighbor = _bits_to_f32(bits)
    if (rounded + neighbor) / 2 != total:
        return rounded
    return max(rounded, neighbor) if error > 0 else min(rounded, neighbor)


def _js_round(value: float) -> int:
    """JS Math.round: floor(x + 0.5) toward +infinity on ties."""
    return math.floor(value + 0.5)


def _js_quad(value: float) -> int:
    """JS `((q % 4) + 4) % 4` — truncated remainder, then non-negative wrap."""
    remainder = math.fmod(value, 4.0)
    if remainder < 0:
        remainder += 4.0
    return int(remainder)


def _is_negative_zero(value: float) -> bool:
    return value == 0 and math.copysign(1.0, value) < 0


def _metal_sin_pt_2_product(y: float) -> float:
    if y == 0:
        return 0.0
    yq = math.floor(y * UQ0_23_SCALE) / UQ0_23_SCALE
    quotient = HALF_PI if yq == 0 else math.sin(yq * HALF_PI) / yq
    return _f32(y * _f32(quotient - SIN_PT2_BIAS))


def _metal_reduce_quarter_turn(value: float):
    x = _f32(value)
    q = _js_round(x * TWO_OVER_PI)
    if abs(q) <= UQ0_23_SCALE:
        t = fma32(x, TWO_OVER_PI_LO2, fma32(x, TWO_OVER_PI_LO, fma32(x, TWO_OVER_PI_HI, float(-q))))
    else:
        t = _f32(x * TWO_OVER_PI - q)
    return q, t


def metal_quarter_turn_sin(value) -> float:
    value = float(value)
    if not math.isfinite(value):
        return math.nan
    if value == 0:
        return value
    q, t = _metal_reduce_quarter_turn(value)
    quad = _js_quad(q)
    ys = abs(t)
    if quad & 1:
        mag = _metal_sin_pt_2_product(_f32(1 - ys))
        neg = quad == 3
    else:
        mag = _metal_sin_pt_2_product(ys)
        neg = (quad == 2) != (t < 0 or _is_negative_zero(t))
    return -mag if neg else mag


def metal_quarter_turn_cos(value) -> float:
    value = float(value)
    if not math.isfinite(value):
        return math.nan
    if value == 0:
        return 1.0
    q, t = _metal_reduce_quarter_turn(value)
    quad = _js_quad(q)
    ys = abs(t)
    if quad & 1:
        mag = _metal_sin_pt_2_product(ys)
        neg = (quad == 1) != (t < 0 or _is_negative_zero(t))
    else:
        mag = _metal_sin_pt_2_product(_f32(1 - ys))
        neg = quad == 2
    return -mag if neg else mag


def metal_rotate_mat2vec2(matrix, uv):
    """Column-major 2x2 rotation matrix * vec2 on Metal's FMA schedule.

    Reads both uv components before writing (JS `map` reads `v[j]` while the
    reduce writes back only after the pass completes). Mutates and returns uv.
    """
    vx = _f32(uv[0])
    vy = _f32(uv[1])
    uv[0] = fma32(_f32(matrix[0]), vx, _f32(_f32(matrix[2]) * vy))
    uv[1] = fma32(_f32(matrix[3]), vy, _f32(_f32(matrix[1]) * vx))
    return uv
