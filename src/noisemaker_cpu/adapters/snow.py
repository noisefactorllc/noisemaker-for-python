"""filter/snow:snow adapter — port of noisemaker-cpu src/effects/adapters/snow.js.

The 2.x adapter hashes global pixel coordinates and the bits of the
animated depth with the shared integer noise functions.
"""

from __future__ import annotations

import math

import numpy as np

from .. import legacy_1x as _legacy_1x
from .. import uintmath
from . import register
from .crt import fma32

F32 = np.float32


def _f32(x) -> float:
    return float(F32(x))


_TAU = _f32(6.283185307179586)
_INV_TAU = _f32(1.0 / 6.283185307179586)
_TIME_SEED_OFFSETS = (_f32(97.0), _f32(57.0), _f32(131.0))
_STATIC_SEED = (_f32(37.0), _f32(17.0), _f32(53.0))
_LIMITER_SEED = (_f32(113.0), _f32(71.0), _f32(193.0))


def _add(a, b):
    return _f32(a + b)


def _sub(a, b):
    return _f32(a - b)


def _mul(a, b):
    return _f32(a * b)


def _div(a, b):
    return _f32(a / b)


def _fract(value):
    return _f32(value - math.floor(value))


def _clamp01(value):
    if value <= 0:
        return 0.0
    if value >= 1:
        return 1.0
    return value


def _sine(value):
    turns = _f32(value * _INV_TAU)
    phase = turns - math.floor(turns)
    return _f32(math.sin(phase * _TAU))


def _cosine(value):
    return _f32(math.cos(value))


def _periodic_value(time, value):
    return _mul(_add(_sine(_mul(_sub(time, value), _TAU)), 1.0), 0.5)


def _snow_hash(x, y, z):
    sx = _fract(_mul(x, _f32(0.1031)))
    sy = _fract(_mul(y, _f32(0.1031)))
    sz = _fract(_mul(z, _f32(0.1031)))
    dot = fma32(sz, _add(sx, _f32(33.33)), fma32(sy, _add(sz, _f32(33.33)), _mul(sx, _add(sy, _f32(33.33)))))
    return _clamp01(_fract(_mul(_add(_add(sx, sy), 2 * dot), _add(sz, dot))))


def _pixel_hash(x, y, z):
    def fold(value):
        return int(value) * 2 if value >= 0 else -int(value) * 2 + 1

    lanes = uintmath.pcg3d([fold(x), fold(y), uintmath.float_bits_to_uint(z)])
    return uintmath.hash_to_unorm(lanes[0])


def _snow_noise(x, y, time, speed, seed, noise_hash, cosine):
    angle = _mul(time, _TAU)
    cosine_value = cosine(angle)
    z_base = _mul(cosine_value, speed)
    base_value = noise_hash(_add(x, seed[0]), _add(y, seed[1]), _add(z_base, seed[2]))
    if speed == 0 or time == 0:
        return base_value

    time_seed_x = _add(seed[0], _TIME_SEED_OFFSETS[0])
    time_seed_y = _add(seed[1], _TIME_SEED_OFFSETS[1])
    time_seed_z = _add(seed[2], _TIME_SEED_OFFSETS[2])
    time_value = noise_hash(_add(x, time_seed_x), _add(y, time_seed_y), _add(1.0, time_seed_z))
    scaled_time = _mul(_periodic_value(time, time_value), speed)
    return _clamp01(_periodic_value(scaled_time, base_value))


@register("filter/snow:snow")
def snow_factory(rt, base_kernel):
    def kernel(ctx, out):
        rt.begin_pixel(ctx)
        x = float(ctx.frag_coord[0])
        y = float(ctx.frag_coord[1])
        source = rt.texel_fetch(ctx.textures["inputTex"], [x, y])
        alpha = _clamp01(ctx.uniforms.get("alpha", 0.0))
        if alpha == 0:
            out[0] = float(source[0])
            out[1] = float(source[1])
            out[2] = float(source[2])
            out[3] = float(source[3])
            return

        pause = ctx.uniforms.get("pause", False)
        time = 0.0 if pause > 0.5 else ctx.uniforms.get("time", ctx.time)
        if _legacy_1x.current_edition() is None:
            time = _fract(time)
            offset = ctx.uniforms.get("tileOffset", (0, 0))
            x, y = _add(x, float(offset[0])), _add(y, float(offset[1]))
            noise_hash, cosine = _pixel_hash, rt.metal_cos
        else:
            noise_hash, cosine = _snow_hash, _cosine
        speed = _f32(100.0)
        static_value = _snow_noise(x, y, time, speed, _STATIC_SEED, noise_hash, cosine)
        limiter_value = _snow_noise(x, y, time, speed, _LIMITER_SEED, noise_hash, cosine)
        density = max(_mul(ctx.uniforms.get("density", 0.0), _f32(0.01)), _f32(0.0001))
        exponent = _div(_sub(1.0, density), density)
        limiter_mask = _mul(_f32(math.pow(min(limiter_value, _f32(0.99)), exponent)), alpha)
        inverse_mask = _sub(1.0, limiter_mask)
        out[0] = _f32(float(source[0]) * inverse_mask + static_value * limiter_mask)
        out[1] = _f32(float(source[1]) * inverse_mask + static_value * limiter_mask)
        out[2] = _f32(float(source[2]) * inverse_mask + static_value * limiter_mask)
        out[3] = float(source[3])

    kernel.uses_derivatives = False
    return kernel
