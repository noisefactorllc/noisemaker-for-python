"""GPU-accurate uint32 and half-float integer primitives.

Faithful, bit-exact port of the integer/bitwise helpers in noisemaker-cpu
`src/csl/glsl-runtime.js`: `uint32`, `pcg3d`, `hashUint32`, `floatBitsToUint`,
`packHalf2x16`/`unpackHalf2x16`, and `glslMod`, plus the uint32 bitwise and
arithmetic primitives (`+`, `-`, `*`, `<<`, `>>>`, `&`, `|`, `^`) that back
GLSL `uint` operators in transpiled kernels. This module is self-contained:
stdlib + numpy only, no dependency on the rest of the package.

Python `int` is arbitrary-precision, so every uint32 result here is masked
with `& 0xFFFFFFFF` to emulate JS `>>> 0` / GLSL `uint` wraparound.

`Math.imul` (a 32-bit wrapping *signed* multiply) is reproduced in `umul`
as a plain unsigned-masked multiply. This is exact, not an approximation:
for any integers a, b, `(a * b) mod 2**32` is identical whether a and b are
first reduced to their signed (`ToInt32`) or unsigned (`ToUint32`) residues,
because multiplication mod a fixed power of two is invariant to which
representative of a residue class you pick. So
`((a & 0xFFFFFFFF) * (b & 0xFFFFFFFF)) & 0xFFFFFFFF` reproduces
`Math.imul(a, b) >>> 0` exactly — confirmed against
`umul(0xffffffff, 374761393) == 3920205903`, the golden vector in
`tests/test_uintmath.py` (no signedness adjustment was needed).

Float32 bit-reinterpretation (`float_bits_to_uint`/`uint_bits_to_float`) and
the float16 codec (`pack_half_2x16`/`unpack_half_2x16`) use `numpy.float32`/
`numpy.uint32` views to get exact IEEE-754 rounding and bit layout, matching
JS's shared-`ArrayBuffer` `Float32Array`/`Uint32Array` reinterpretation
(`this.bitsFloat` / `this.bitsUint` in `GlslCpuRuntime`).
"""

from __future__ import annotations

import math
import numbers

import numpy as np

_MASK32 = 0xFFFFFFFF


def _int_operand(x) -> int:
    """Coerce a Python/numpy scalar to a plain int for bitwise work.

    Floats truncate toward zero, matching JS `ToInt32`/`ToUint32` (which
    truncate, not round); NaN/Infinity coerce to 0, also matching JS
    (`Number.NaN >>> 0 === 0`, `Infinity >>> 0 === 0`).
    """
    if isinstance(x, (float, np.floating)):
        xf = float(x)
        if not math.isfinite(xf):
            return 0
        return math.trunc(xf)
    return int(x)


def _is_integer(x) -> bool:
    """True for a Python/numpy integer scalar (bools included, like JS ToNumber).

    `numpy` integer scalars are `numbers.Integral`, so this covers `np.int64`/
    `np.uint64` operands without an explicit numpy import.
    """
    return isinstance(x, numbers.Integral)


def _fits_double(x) -> bool:
    """True when the integer has an *exact* float64 representation.

    This is not the same test as `|x| <= 2**53`. Above 2**53 consecutive
    integers start to collide, but plenty of wide integers (2**54, 2**53 + 2,
    2**64 + 8, 10**20) still land on a double exactly, and JS can write and
    sum them; those must take the double path or they diverge from JS. Only
    integers with more significant bits than a double carries (2**53 + 1,
    10**30) have no double value at all. So test representability directly
    instead of bounding the magnitude; a magnitude that overflows float64
    (`10**400`) cannot be a double either, hence the OverflowError answer.
    """
    value = int(x)
    if -(2**53) <= value <= 2**53:
        return True
    try:
        return float(value) == value
    except OverflowError:
        return False


def u32(x) -> int:
    """JS `value >>> 0` — coerce to an unsigned 32-bit integer with wraparound."""
    return _int_operand(x) & _MASK32


def umul(a, b) -> int:
    """JS `Math.imul(a, b) >>> 0` — 32-bit wrapping multiply, unsigned result."""
    return (u32(a) * u32(b)) & _MASK32


def _js_addsub(a, b, sign=1) -> int:
    """JS `(a + b) >>> 0` (and, with `sign=-1`, `(a - b) >>> 0`).

    JS forms the double sum of the two *numbers* and only then applies `>>> 0`
    (ToUint32); it does not reduce the operands to uint32 first. The two orders
    disagree when the double sum is inexact:

      * `4294967296 + -3.9` sums to 4294967292.1, truncated to 4294967292,
        whereas reducing first gives `(0 + 4294967293) & 0xffffffff`.
      * `-1e20 + 33` rounds to -1e20 (33 vanishes in the double), whereas
        exact integer arithmetic keeps the +33 in the low bits.

    A non-finite sum (NaN from `Infinity + -Infinity`, or +/-Infinity from an
    operand) converts to 0, matching `(NaN + 1) >>> 0 === 0` and
    `(Infinity + 1) >>> 0 === 0`.

    A pair of integer operands only takes the exact-integer path when at
    least one of them has *no* float64 representation at all (2**53 + 1,
    10**30); such a value is one JS cannot write, so `float()` would only
    invent a different operand. The sum is then taken exactly, the same
    policy `u32`/`umul`/`uand` already apply, which keeps the identity
    `uadd(a, 0) == u32(a)` intact for them (2**53 + 1 reduces to 1 via `u32`,
    but a double rounds it to 2**53 and would give 0).

    Integers that *do* land exactly on a double take the double path even when
    they are wide, because JS can write them and sums them as doubles: that is
    what keeps `uadd(1, 2**53) == 0` and `uadd(2**53 + 2, 1) == 4` (the sum
    rounds up to 2**53 + 4) faithful. Bounding by magnitude instead would send
    2**54 or 2**53 + 2 down the exact path and return 1 where JS returns 0.
    """
    # Hot path. Two plain ints already inside [0, 2**32) have an exact integer
    # sum/difference below 2**33, which a float64 holds without rounding, so
    # `(a +/- b) & 0xffffffff` is bit-identical to the double route — this is
    # the shape every runtime kernel passes and it skips all float work.
    if type(a) is int and type(b) is int and 0 <= a <= _MASK32 and 0 <= b <= _MASK32:
        return (a + sign * b) & _MASK32
    if _is_integer(a) and _is_integer(b) and not (_fits_double(a) and _fits_double(b)):
        return (int(a) + sign * int(b)) & _MASK32
    try:
        total = float(a) + sign * float(b)
    except OverflowError:
        return 0
    if not math.isfinite(total):
        return 0
    return math.trunc(total) & _MASK32


def uadd(a, b) -> int:
    """JS `(a + b) >>> 0` — 32-bit wrapping unsigned add."""
    return _js_addsub(a, b)


def usub(a, b) -> int:
    """JS `(a - b) >>> 0` — 32-bit wrapping unsigned subtract."""
    return _js_addsub(a, b, -1)


def ushl(a, b) -> int:
    """JS `(a << b) >>> 0` — left shift; shift count masked to 0-31 (JS `& 0x1F`)."""
    return (u32(a) << (u32(b) & 0x1F)) & _MASK32


def ushr(a, b) -> int:
    """JS `a >>> b` — logical (zero-fill) right shift for uint; shift count masked to 0-31."""
    return (u32(a) >> (u32(b) & 0x1F)) & _MASK32


def uand(a, b) -> int:
    """JS `(a & b) >>> 0`."""
    return u32(a) & u32(b)


def uor(a, b) -> int:
    """JS `(a | b) >>> 0`."""
    return u32(a) | u32(b)


def uxor(a, b) -> int:
    """JS `(a ^ b) >>> 0`."""
    return u32(a) ^ u32(b)


def glsl_mod(x, y):
    """Floored modulo — GLSL/JS `x - y * floor(x / y)` (NOT Python's `%`).

    Uses `numpy.floor`/`numpy.divide` (rather than `math.floor`/`/`) so a
    non-finite or zero-divisor quotient propagates Infinity/NaN like JS
    instead of raising. Python's `x / y` raises `ZeroDivisionError` for
    scalars and a plain `if y == 0:` test raises `ValueError` ("truth value of
    an array ... is ambiguous") for array divisors; `np.divide` under
    `np.errstate` handles both, returning NaN for `mod(x, 0)` exactly as
    JS/GLSL do, elementwise for arrays.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        return x - y * np.floor(np.divide(x, y))


def pcg3d(v3):
    """3-lane PCG hash (uvec3 -> uvec3). Faithful port of `pcg3d` in
    glsl-runtime.js — including its sequential, in-place lane updates: in
    the two mixing blocks below, later lanes read the *already-updated*
    value of earlier lanes (e.g. `y`'s update uses the new `x`), exactly
    matching the JS `out[1] = ... out[0] ...` statement order. Computing
    all three lanes from pre-block values (a naive "parallel" translation)
    gives the wrong answer.
    """
    x = u32(v3[0])
    y = u32(v3[1])
    z = u32(v3[2])

    x = uadd(umul(x, 1664525), 1013904223)
    y = uadd(umul(y, 1664525), 1013904223)
    z = uadd(umul(z, 1664525), 1013904223)

    x = uadd(x, umul(y, z))
    y = uadd(y, umul(z, x))
    z = uadd(z, umul(x, y))

    x = uxor(x, ushr(x, 16))
    y = uxor(y, ushr(y, 16))
    z = uxor(z, ushr(z, 16))

    x = uadd(x, umul(y, z))
    y = uadd(y, umul(z, x))
    z = uadd(z, umul(x, y))

    return [x, y, z]


def hash_uint32(x) -> int:
    """Murmur-style uint32 finalizer. Faithful port of `hashUint32` in
    glsl-runtime.js.
    """
    result = u32(x)
    result = uxor(result, ushr(result, 16))
    result = umul(result, 0x7FEB352D)
    result = uxor(result, ushr(result, 15))
    result = umul(result, 0x846CA68B)
    result = uxor(result, ushr(result, 16))
    return result


def hash_uint_lcg(x) -> int:
    """LCG-seeded xor-shift-multiply mix. Faithful port of `hashUintLcg` in
    glsl-runtime.js: the `uint hash_uint(uint seed)` body of the pinned
    authority's agent GLSL (render/pointsEmit init, the points/* agents,
    filter3d/flow3d), which shares its name with the murmur-style finalizer
    above.
    """
    state = uadd(umul(x, 747796405), 2891336453)
    word = umul(uxor(ushr(state, uadd(ushr(state, 28), 4)), state), 277803737)
    return uxor(ushr(word, 22), word)


# `stdlib.hashUint` in glsl-runtime.js is a bare alias for `hashUint32`
# (`hashUint: hashUint32`) — kept here under both names for parity.
hash_uint = hash_uint32


def hash_to_unorm(value: int) -> float:
    """Upper bits as an exact float32 fraction, matching nm_hash_to_unorm."""
    return (u32(value) >> 8) / 16777216.0


def float_bits_to_uint(f) -> int:
    """Reinterpret a float32's bits as a uint32 (GLSL `floatBitsToUint`).

    `f` is first rounded to float32 (matching JS's `Float32Array[0] = f`,
    an implicit double -> single rounding), then its 4 bytes are
    reinterpreted as a uint32.
    """
    return int(np.float32(f).view(np.uint32))


def uint_bits_to_float(u) -> float:
    """Reinterpret a uint32's bits as a float32 — the inverse of
    `float_bits_to_uint` (GLSL `uintBitsToFloat`).

    Not a separately named export in glsl-runtime.js (the JS runtime only
    reaches this direction implicitly, via its internal shared
    `ArrayBuffer`); included here for API completeness/symmetry.
    """
    return float(np.uint32(u32(u)).view(np.float32))


def _half_to_float(bits) -> float:
    """Decode one IEEE-754 binary16 value to a Python float. Faithful port
    of `halfToFloat` in glsl-runtime.js.
    """
    bits &= 0xFFFF
    sign = -1 if (bits & 0x8000) else 1
    exponent = (bits >> 10) & 0x1F
    fraction = bits & 0x3FF
    if exponent == 0:
        return sign * math.pow(2, -14) * (fraction / 1024)
    if exponent == 0x1F:
        return math.nan if fraction else sign * math.inf
    return sign * math.pow(2, exponent - 15) * (1 + fraction / 1024)


def _float_to_half(value) -> int:
    """Encode a Python float to one IEEE-754 binary16 value (round-to-nearest,
    denormals handled, overflow saturated to +-Infinity). Faithful port of
    `floatToHalf` in glsl-runtime.js.
    """
    if math.isnan(value):
        return 0x7E00
    if value == math.inf:
        return 0x7C00
    if value == -math.inf:
        return 0xFC00
    bits = int(np.float32(value).view(np.uint32))
    sign = (bits >> 16) & 0x8000
    exponent = ((bits >> 23) & 0xFF) - 127 + 15
    fraction = bits & 0x7FFFFF
    if exponent <= 0:
        if exponent < -10:
            return sign
        fraction = (fraction | 0x800000) >> (1 - exponent)
        return sign | ((fraction + 0x1000) >> 13)
    if exponent >= 31:
        return sign | 0x7C00
    fraction += 0x1000
    if fraction & 0x800000:
        fraction = 0
        exponent += 1
        if exponent >= 31:
            return sign | 0x7C00
    return sign | (exponent << 10) | (fraction >> 13)


def pack_half_2x16(v2) -> int:
    """Pack two floats into a uint32 as two binary16 halves (GLSL
    `packHalf2x16`): `v2[0]` occupies the low 16 bits, `v2[1]` the high 16.
    """
    lo = _float_to_half(v2[0])
    hi = _float_to_half(v2[1])
    return u32(lo | (hi << 16))


def unpack_half_2x16(u):
    """Unpack a uint32 into two floats from two binary16 halves (GLSL
    `unpackHalf2x16`) — the inverse of `pack_half_2x16`.
    """
    uu = u32(u)
    return [_half_to_float(uu & 0xFFFF), _half_to_float((uu >> 16) & 0xFFFF)]
