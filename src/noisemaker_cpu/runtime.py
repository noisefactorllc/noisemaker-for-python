"""CSL/GLSL CPU runtime — the vector-math core that transpiled kernels call.

Faithful port of the semantics in noisemaker-cpu `src/csl/runtime.js` /
`glsl-runtime.js`: scalars are Python floats (float32-rounded), vectors are
1-D ``numpy.float32`` arrays, and every arithmetic result is re-rounded to
float32 to emulate GPU register precision (JS ``Math.fround``).

The emitted kernel accesses this instance as ``ctx.rt``. This module implements
the subset needed by the P0 effects (solid, invert) plus the structural hooks
(``binary``/``unary``/``component_wise``) that later effects extend.
"""

from __future__ import annotations

import itertools
import math
import os
import struct
from pathlib import Path

import numpy as np

from . import uintmath
from .js_trig import js_sin

F32 = np.float32
_U32 = 0xFFFFFFFF


def f32(x) -> float:
    """Round a Python/np scalar to float32 (matches JS Math.fround)."""
    return float(np.float32(x))


_TWO_OVER_PI = 2.0 / math.pi
_HALF_PI = math.pi / 2.0
_TWO_OVER_PI_HI = f32(_TWO_OVER_PI)
_TWO_OVER_PI_LO = f32(_TWO_OVER_PI - _TWO_OVER_PI_HI)
_TWO_OVER_PI_LO2 = f32((_TWO_OVER_PI - _TWO_OVER_PI_HI) - _TWO_OVER_PI_LO)
_UQ0_23_SCALE = 8388608.0
_SIN_PT2_BIAS = 2.0**-26
_SUBNORMAL_F32_MIN = struct.unpack("<f", struct.pack("<I", 1))[0]


def _js_round(value: float) -> float:
    """JavaScript Math.round semantics (ties toward +Infinity) for finite doubles."""
    if -0.5 <= value < 0.0:
        return -0.0
    floor_val = math.floor(value)
    return floor_val + 1.0 if (value - floor_val) >= 0.5 else floor_val


def _fma32(a: float, b: float, c: float) -> float:
    """Exactly rounded float32 fused multiply-add of float32 operands."""
    product = a * b
    total = product + c
    if not math.isfinite(total):
        return f32(total)
    back = total - product
    error = (product - (total - back)) + (c - back)
    rounded = f32(total)
    if error == 0.0 or rounded == total or not math.isfinite(rounded):
        return rounded
    toward_sum = 1 if total > rounded else -1
    if rounded == 0.0:
        neighbor = toward_sum * _SUBNORMAL_F32_MIN
    else:
        bits = struct.unpack("<I", struct.pack("<f", rounded))[0]
        bits += 1 if (rounded > 0.0) == (toward_sum > 0) else -1
        neighbor = struct.unpack("<f", struct.pack("<I", bits))[0]
    if (rounded + neighbor) / 2.0 != total:
        return rounded
    return max(rounded, neighbor) if error > 0.0 else min(rounded, neighbor)


def _metal_sin_pt2_unrounded(y: float) -> float:
    if y == 0.0:
        return 0.0
    yq = math.floor(y * _UQ0_23_SCALE) / _UQ0_23_SCALE
    quotient = _HALF_PI if yq == 0.0 else js_sin(yq * _HALF_PI) / yq
    return y * f32(quotient - _SIN_PT2_BIAS)


def _metal_sin_pt2_product(y: float) -> float:
    return f32(_metal_sin_pt2_unrounded(y))


def _metal_reduce_quarter_turn(value: float) -> tuple[float, float]:
    x = f32(value)
    q = _js_round(x * _TWO_OVER_PI)
    if abs(q) <= _UQ0_23_SCALE:
        t = _fma32(x, _TWO_OVER_PI_LO2, _fma32(x, _TWO_OVER_PI_LO, _fma32(x, _TWO_OVER_PI_HI, -q)))
    else:
        t = f32(x * _TWO_OVER_PI - q)
    return q, t


def _is_neg_or_neg_zero(value: float) -> bool:
    return value < 0.0 or math.copysign(1.0, value) < 0.0


def _metal_quarter_turn_sin(value: float) -> float:
    v = float(value)
    if not math.isfinite(v):
        return math.nan
    if v == 0.0:
        return v
    q, t = _metal_reduce_quarter_turn(v)
    quad = int(q) % 4
    ys = abs(t)
    if quad & 1:
        mag = _metal_sin_pt2_product(f32(1.0 - ys))
        neg = quad == 3
    else:
        mag = _metal_sin_pt2_product(ys)
        neg = (quad == 2) != _is_neg_or_neg_zero(t)
    return -mag if neg else mag


def _metal_cos_product(value: float) -> float:
    v = float(value)
    if not math.isfinite(v):
        return math.nan
    if v == 0.0:
        return 1.0
    q, t = _metal_reduce_quarter_turn(v)
    quad = int(q) % 4
    ys = abs(t)
    if quad & 1:
        mag = _metal_sin_pt2_unrounded(ys)
        neg = (quad == 1) != _is_neg_or_neg_zero(t)
    else:
        mag = _metal_sin_pt2_unrounded(f32(1.0 - ys))
        neg = quad == 2
    return -mag if neg else mag


def _metal_quarter_turn_cos(value: float) -> float:
    return f32(_metal_cos_product(value))


def _dot64(a, b, fma=False) -> float:
    """The sibling's dot.

    Without the fold: products of f32 operands are exact in float64, summed
    left to right (`sum += left[i] * right[i]`) — np.dot may associate the sum
    differently and round differently; the caller rounds once.

    With the fold (``2df5168abbe1``): each accumulated term rounds to f32 as
    it adds (`sum = F32(left[i] * right[i] + sum)`), the GPU's fused-multiply-
    add chain — the f64 product is exact, so the f32 add keeps its single
    per-term rounding. See ``_oracle_dot_fma``.
    """
    total = 0.0
    for x, y in zip(a.tolist(), b.tolist()):
        total = f32(x * y + total) if fma else total + x * y
    return total


def _snap32(v):
    """Snap a float vector to f32 at a storage/consumption boundary — JS keeps
    vectors in Float32Array, so every element read/written is f32. `binary`/`unary`
    defer rounding (stay float64) so compound expressions round only once here.
    Int vectors pass through unchanged (uvec hash seeds keep full precision)."""
    a = np.asarray(v)
    # An already-f32 array needs no rounding, and every caller treats the snap
    # result as read-only, so skip astype's copy. The kind check is the
    # hot-path equivalent of np.issubdtype(a.dtype, np.integer).
    if a.dtype == F32 or a.dtype.kind in "iu":
        return a
    return a.astype(F32)


def _s32(x) -> int:
    """Wrap a Python int to signed 32-bit (GLSL int overflow semantics)."""
    return ((int(x) + 0x80000000) & _U32) - 0x80000000


_ORACLE_INTEGER_DIVISION: bool | None = None
_ORACLE_SCALAR_INT_DIVISION: bool | None = None
_ORACLE_INT_PARAM_DIVISION: bool | None = None
_ORACLE_ALIASED_DECLARATION_COPY: bool | None = None
_ORACLE_PASS_REPEAT_CLAMP: bool | None = None
_ORACLE_DOT_FMA: bool | None = None
_SIBLING_DEFAULT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "noisemaker-for-cpu"))


def _mounted_oracle_text(relative_path: str) -> str | None:
    """The mounted sibling oracle's file text, or None when unmounted/missing."""
    cpu_dir = os.environ.get("NOISEMAKER_CPU_DIR") or _SIBLING_DEFAULT
    try:
        return (Path(cpu_dir) / relative_path).read_text(encoding="utf-8")
    except OSError:
        return None


def _oracle_aliased_declaration_copy() -> bool:
    """Whether transpiled ``vecN v = u;`` declarations copy their initializer.

    ``noisemaker-for-cpu`` scripts/upstream/compile-glsl.js grew the
    ``copyAliasedVectorDeclarations`` pass in 390071fa078f: aliased float-vector
    declarations become ``instanceof Float32Array`` runtime copies, where
    pre-fix oracles emit a bare alias that a later component write destroys.
    The published runtime carries the CURRENT (post-``390071f``) semantics, so
    this defaults to True — a standalone/deployed render with no mounted oracle
    copies. A mounted sibling oracle's transpiler is probed once per process so
    version-mismatched comparisons still work: pre-fix oracles (the CI oracle
    tarball b61b658399f1 and every pinned gate authority before 390071f) keep
    their published alias semantics via ``Runtime.copy_decl``.
    """
    global _ORACLE_ALIASED_DECLARATION_COPY
    if _ORACLE_ALIASED_DECLARATION_COPY is None:
        text = _mounted_oracle_text(os.path.join("scripts", "upstream", "compile-glsl.js"))
        _ORACLE_ALIASED_DECLARATION_COPY = text is None or "copyAliasedVectorDeclarations" in text
    return _ORACLE_ALIASED_DECLARATION_COPY


def _oracle_pass_repeat_clamp() -> bool:
    """Whether iterated group loops are inert above 0 for repeat-carrying passes.

    ``noisemaker-for-cpu`` src/runtime/renderer.js grew the pass-repeat clamp
    (``Math.min(requested ?? 1, 1)`` when any pass carries a ``repeat``) in
    ea4abf3; pre-fix oracles multiply the pass repeat by the iterationCount.
    The published runtime carries the CURRENT (post-``ea4abf3``) semantics, so
    this defaults to True — a standalone/deployed render with no mounted oracle
    clamps. A mounted sibling oracle's renderer is probed once per process so
    version-mismatched comparisons still work: pre-fix oracles (the CI oracle
    tarball b61b658399f1 and every pinned gate authority before ea4abf3) keep
    their published multiplying behavior.
    """
    global _ORACLE_PASS_REPEAT_CLAMP
    if _ORACLE_PASS_REPEAT_CLAMP is None:
        text = _mounted_oracle_text(os.path.join("src", "runtime", "renderer.js"))
        _ORACLE_PASS_REPEAT_CLAMP = text is None or "Math.min(requested ?? 1, 1)" in text
    return _ORACLE_PASS_REPEAT_CLAMP


def _oracle_integer_division_trunc() -> bool:
    """Whether component-indexed int divisions truncate toward zero.

    ``noisemaker-for-cpu`` scripts/upstream/compile-glsl.js grew the
    ``restoreIntegerDivision`` lowering in a146f22839dc; kernels it rewrites
    truncate there where pre-fix oracles emit a fractional float64 division.
    The published runtime carries the CURRENT (post-``a146f22839dc``)
    semantics, so this defaults to True — a standalone/deployed render with
    no mounted oracle truncates. A mounted sibling oracle's transpiler is
    probed once per process so version-mismatched comparisons still work:
    pre-fix oracles (the CI oracle tarball b61b658399f1 and the pinned gate
    authority d2965d0b7880) keep their published fractional behavior.
    """
    global _ORACLE_INTEGER_DIVISION
    if _ORACLE_INTEGER_DIVISION is None:
        cpu_dir = os.environ.get("NOISEMAKER_CPU_DIR") or _SIBLING_DEFAULT
        transpiler = Path(cpu_dir) / "scripts" / "upstream" / "compile-glsl.js"
        try:
            text = transpiler.read_text(encoding="utf-8")
        except OSError:
            _ORACLE_INTEGER_DIVISION = True
        else:
            _ORACLE_INTEGER_DIVISION = "restoreIntegerDivision" in text
    return _ORACLE_INTEGER_DIVISION


def _oracle_dot_fma() -> bool:
    """Whether the sibling's dot folds into a fused-multiply-add chain.

    ``noisemaker-for-cpu`` src/csl/glsl-runtime.js rounds each accumulated dot
    term to f32 in 2df5168abbe1: GPU backends (ANGLE on Metal) fold a GLSL dot
    product into a fused-multiply-add chain with one rounding per accumulated
    term, and the JS runtime emulates that provenance (`sum = F32(left[i] *
    right[i] + sum)`). Pre-fix oracles accumulate the sum in float64 with a
    single final rounding. The published runtime carries the CURRENT
    (post-``2df5168``) semantics, so this defaults to True — a
    standalone/deployed render with no mounted oracle folds. A mounted sibling
    oracle's runtime is probed once per process so version-mismatched
    comparisons still work: pre-fix oracles (the CI oracle tarball b61b658399f1
    and every pinned gate authority before 2df5168) keep their published
    single-rounding behavior.
    """
    global _ORACLE_DOT_FMA
    if _ORACLE_DOT_FMA is None:
        text = _mounted_oracle_text(os.path.join("src", "csl", "glsl-runtime.js"))
        _ORACLE_DOT_FMA = text is None or "left[index] * right[index] + sum" in text
    return _ORACLE_DOT_FMA


def _trunc_value(x):
    if _is_scalar(x):
        return float(np.trunc(np.float64(x)))
    return np.trunc(np.asarray(x, dtype=np.float64))


def _oracle_scalar_int_division_trunc() -> bool:
    """Whether scalar/scalar int-division declarations truncate toward zero.

    ``noisemaker-for-cpu`` scripts/upstream/compile-glsl.js grew the
    statement-level scalar/scalar ``restoreIntegerDivision`` rewrite (both
    operands provably int-typed GLSL identifiers, e.g. ``int z = yAtlas /
    volumeSize;``) in ddf8b1931b3, guarded by the ``effectId !==
    'filter/spookyTicker'`` exemption. Pre-fix oracles (the CI oracle tarball
    b61b658399f1 and every pinned gate authority before ddf8b19, including
    390071fa078f) keep their published fractional float64 division for this
    form. The published runtime carries the CURRENT (post-``ddf8b19``)
    semantics, so this defaults to True — a standalone/deployed render with no
    mounted oracle truncates. A mounted sibling oracle's transpiler is probed
    once per process so version-mismatched comparisons still work.
    """
    global _ORACLE_SCALAR_INT_DIVISION
    if _ORACLE_SCALAR_INT_DIVISION is None:
        text = _mounted_oracle_text(os.path.join("scripts", "upstream", "compile-glsl.js"))
        _ORACLE_SCALAR_INT_DIVISION = text is None or "Math.trunc(${dividend} / ${divisor})" in text
    return _ORACLE_SCALAR_INT_DIVISION


def trunc64(x):
    """JS ``Math.trunc`` over the unrounded float64 division result.

    Applied only at the declaration sites the oracle's
    ``restoreIntegerDivision`` lowering rewrites; pass-through only when a
    mounted oracle is pre-fix, so version-mismatched comparisons keep the
    pre-fix oracle's published fractional semantics (see
    ``_oracle_integer_division_trunc``: the default, including
    standalone/deployed renders with no mounted oracle, truncates).
    """
    if not _oracle_integer_division_trunc():
        return x
    return _trunc_value(x)


def trunc_scalar_div(x):
    """JS ``Math.trunc`` over the unrounded scalar/scalar int-division result.

    Applied only at the declaration sites the oracle's ``restoreIntegerDivision``
    scalar/scalar form (ddf8b19-era, both operands int-typed identifiers) rewrites
    — see ``_oracle_scalar_int_division_trunc``: pass-through when a mounted oracle
    predates that rewrite, so version-mismatched comparisons keep the pre-fix
    oracle's published fractional semantics; the default, including
    standalone/deployed renders with no mounted oracle, truncates.
    """
    if not _oracle_scalar_int_division_trunc():
        return x
    return _trunc_value(x)


def _oracle_int_param_division_trunc() -> bool:
    """Whether int-typed GLSL function parameters count as int identifiers.

    ``noisemaker-for-cpu`` scripts/upstream/compile-glsl.js grew the intNames
    parameter rule (collecting ``int X,`` / ``int X)`` parameter lists) in
    b68fdb8d1013: filter/osd's ``int gx = localX / iScale;`` truncates there
    where pre-rule oracles emit a fractional float64 division that indexes the
    glyph table as undefined. The published runtime carries the CURRENT
    (post-``b68fdb8d1013``) semantics, so this defaults to True — a
    standalone/deployed render with no mounted oracle truncates. A mounted
    sibling oracle's transpiler is probed once per process so
    version-mismatched comparisons still work: pre-rule oracles keep their
    published fractional behavior at parameter-operand sites.
    """
    global _ORACLE_INT_PARAM_DIVISION
    if _ORACLE_INT_PARAM_DIVISION is None:
        text = _mounted_oracle_text(os.path.join("scripts", "upstream", "compile-glsl.js"))
        # The parameter rule's distinctive terminator alternation — the
        # b68fdb8d1013 line that adds `int X,` / `int X)` matches to intNames.
        _ORACLE_INT_PARAM_DIVISION = text is None or "(?:,|\\))" in text
    return _ORACLE_INT_PARAM_DIVISION


def trunc_param64(x):
    """``trunc64`` for the sites only the b68fdb8d1013 intNames parameter rule
    recognizes: pass-through when a mounted oracle predates the rule, so
    version-mismatched comparisons keep the pre-rule fractional semantics."""
    if not _oracle_int_param_division_trunc():
        return x
    return _trunc_value(x)


def trunc_param_div(x):
    """``trunc_scalar_div`` for the scalar/scalar sites only the
    b68fdb8d1013 intNames parameter rule recognizes; see
    ``_oracle_int_param_division_trunc``."""
    if not _oracle_int_param_division_trunc():
        return x
    return _trunc_value(x)


def _js_scalar_binary(op, a, b):
    """Raw-JS scalar semantics for int/uint expressions a kernel's pinned oracle
    keeps unlowered (normalizeUnsigned strips the uint types; only the scalar
    ``uint X * <int literal>`` sites become wrapping umul, and the component-form
    restore passes never touch scalar chains): float64 ``+ - * /``, JS remainder
    for ``%`` (sign of the dividend), ToInt32 coercion at every bitwise/shift
    operator with an arithmetic ``>>``, and JS array-indexing semantics for
    ``None`` (undefined) operands — ToInt32(undefined) is 0."""
    if op in ("+", "-", "*", "/"):
        av = float(a)
        bv = float(b)
        if op == "+":
            return av + bv
        if op == "-":
            return av - bv
        if op == "*":
            return av * bv
        if bv == 0.0:
            return float("nan") if av == 0.0 else float("inf") * (1 if av > 0 else -1)
        return av / bv
    if op == "%":
        av = float(a)
        bv = float(b)
        if bv == 0.0:
            return float("nan")
        return math.fmod(av, bv)
    av = 0 if a is None else _s32(int(float(a)))
    if op in ("&", "|", "^"):
        bv = 0 if b is None else _s32(int(float(b)))
        if op == "&":
            return _s32(av & bv)
        if op == "|":
            return _s32(av | bv)
        return _s32(av ^ bv)
    shift = 0 if b is None else (int(float(b)) & 31)
    if op == "<<":
        return _s32(av << shift)
    if op == ">>":
        return av >> shift
    raise ValueError(f"unsupported js scalar op {op!r}")


def array_read(arr, idx):
    """JS array indexing with a numeric index: a fractional, negative, or
    out-of-range index yields undefined (returned as None)."""
    try:
        f = float(idx)
    except (TypeError, ValueError):
        return None
    if f != int(f):
        return None
    i = int(f)
    if i < 0 or i >= len(arr):
        return None
    return arr[i]


_SWIZZLE = {"x": 0, "y": 1, "z": 2, "w": 3, "r": 0, "g": 1, "b": 2, "a": 3, "s": 0, "t": 1, "p": 2, "q": 3}
# Every legal swizzle name (2-4 components) resolved once: kernels re-read the
# same swizzle strings millions of times per render, and per-call list builds
# over the name's characters show up in the profile.
# A list (not tuple) per entry: an ndarray index must be a sequence, since a
# 2+-element tuple would be multi-axis indexing, not a fancy index.
_SWIZZLE_INDEX = {
    "".join(name): [_SWIZZLE[c] for c in name]
    for length in (1, 2, 3, 4)
    for name in itertools.product(_SWIZZLE, repeat=length)
}


def _is_scalar(v) -> bool:
    return isinstance(v, (int, float, np.floating, np.integer, bool))


class _UIntVector(list):
    """Unsigned-vector lanes as stored by the JavaScript CPU runtime.

    Its uvec pool uses plain Arrays, so arithmetic assignments retain Number
    values until a bitwise op or explicit uvec constructor coerces to uint32.
    """


class Runtime:
    def __init__(self, *, js_uvec_numbers=False):
        self._ctx = None
        self._deriv_mode = None  # None | "record" | "replay"
        self._deriv_log = []  # record: list of (op, value)
        self._deriv_diffs = None  # replay: precomputed diff per call index
        self._deriv_i = 0
        self.js_uvec_numbers = js_uvec_numbers
        # Per-render stdlib overrides (CPU adapters replace e.g. `sin` with a
        # range-reduced variant): name -> fn(*args) returning the final value.
        self.stdlib_override = {}

    def begin_pixel(self, ctx=None):
        self._ctx = ctx

    # ---- screen-space derivatives (2x2-quad record/replay) ----
    def deriv_reset(self, mode, diffs=None):
        self._deriv_mode = mode
        self._deriv_i = 0
        self._deriv_log = []
        self._deriv_diffs = diffs

    def _deriv(self, op, v):
        if self._deriv_mode == "record":
            self._deriv_log.append((op, float(v) if _is_scalar(v) else np.array(v, dtype=F32)))
            self._deriv_i += 1
            return 0.0 if _is_scalar(v) else np.zeros(np.asarray(v).shape[0], dtype=F32)
        if self._deriv_mode == "replay":
            if self._deriv_i < len(self._deriv_diffs):
                d = self._deriv_diffs[self._deriv_i][op]
            else:
                d = 0.0 if _is_scalar(v) else np.zeros(np.asarray(v).shape[0], dtype=F32)
            self._deriv_i += 1
            return d
        return 0.0 if _is_scalar(v) else np.zeros(np.asarray(v).shape[0], dtype=F32)

    def dFdx(self, v):
        return self._deriv("dFdx", v)

    def dFdy(self, v):
        return self._deriv("dFdy", v)

    def fwidth(self, v):
        return self._deriv("fwidth", v)

    def deriv_fine(self, lanes, x_parity, y_parity):
        """Per-pixel FINE screen-space derivatives, matching the reference engine's
        wrapDerivatives: dFdx uses the pixel's own row (chosen by y-parity), dFdy
        its own column (x-parity). ``lanes`` are the 4 recorded quad-corner logs in
        [LL, LR, UL, UR] order (lower/upper × left/right, bottom-left space)."""
        left, right = lanes[y_parity * 2], lanes[y_parity * 2 + 1]
        bottom, top = lanes[x_parity], lanes[x_parity + 2]
        n = max(len(left), len(right), len(bottom), len(top))
        diffs = []
        for i in range(n):
            lv = left[i][1] if i < len(left) else 0.0
            rv = right[i][1] if i < len(right) else lv
            bv = bottom[i][1] if i < len(bottom) else 0.0
            tv = top[i][1] if i < len(top) else bv
            if _is_scalar(lv) and _is_scalar(rv) and _is_scalar(bv) and _is_scalar(tv):
                xd = f32(float(rv) - float(lv))
                yd = f32(float(tv) - float(bv))
                wd = f32(abs(xd) + abs(yd))
            else:
                xd = np.asarray(np.asarray(rv, dtype=np.float64) - np.asarray(lv, dtype=np.float64), dtype=F32)
                yd = np.asarray(np.asarray(tv, dtype=np.float64) - np.asarray(bv, dtype=np.float64), dtype=F32)
                wd = np.asarray(np.abs(xd.astype(np.float64)) + np.abs(yd.astype(np.float64)), dtype=F32)
            diffs.append({"dFdx": xd, "dFdy": yd, "fwidth": wd})
        return diffs

    @staticmethod
    def f32(x) -> float:
        return f32(x)

    # ---- literals ----
    @staticmethod
    def f(x) -> float:  # float literal
        return f32(x)

    @staticmethod
    def i(x) -> int:  # int literal
        return int(x)

    def trunc64(self, x):
        """JS ``Math.trunc`` over the unrounded float64 division result."""
        return trunc64(x)

    def trunc_scalar_div(self, x):
        """JS ``Math.trunc`` over the scalar/scalar int-division result."""
        return trunc_scalar_div(x)

    def trunc_param64(self, x):
        """``trunc64`` at the sites only the b68fdb8d1013 intNames parameter
        rule recognizes (see runtime)."""
        return trunc_param64(x)

    def trunc_param_div(self, x):
        """``trunc_scalar_div`` at the sites only the b68fdb8d1013 intNames
        parameter rule recognizes (see runtime)."""
        return trunc_param_div(x)

    def js_scalar_binary(self, op, a, b):
        """Raw-JS scalar semantics for int/uint expressions (see
        ``_js_scalar_binary``)."""
        return _js_scalar_binary(op, a, b)

    def array_read(self, arr, idx):
        """JS array indexing with a numeric index (see ``array_read``)."""
        return array_read(arr, idx)

    # ---- construction ----
    def construct(self, width: int, *comps, base="float"):
        """Build a vecN (width>1) or scalar (width==1) from scalars/vectors.

        One scalar arg splats. Otherwise components are flattened in order and
        truncated/consumed to exactly `width` components. `base` int/uint builds
        an integer array (values kept exact, not float32-rounded).
        """
        supplied = [c for c in comps if c is not None]
        if base in ("int", "uint"):
            if len(supplied) == 1 and _is_scalar(supplied[0]) and width > 1:
                iv = uintmath._int_operand(supplied[0])
                iv = (iv & _U32) if base == "uint" else _s32(iv)
                if base == "uint" and self.js_uvec_numbers:
                    return _UIntVector([iv] * width)
                return np.full(width, iv, dtype=np.int64)
            ivals = []
            for c in supplied:
                if _is_scalar(c):
                    ivals.append(uintmath._int_operand(c))
                else:
                    arr = np.asarray(c)
                    if arr.dtype.kind == "f":
                        # The oracle materializes a float vector argument as a
                        # pooled Float32Array before an integer cast
                        # (canonical-kernels.js: `new PooledFloat32Array([...])
                        # ` feeds cpu_ivecN), so each component rounds to f32
                        # first and the cast truncates the f32 value. A scalar
                        # argument reaches cpu_ivecN directly as a plain float
                        # and truncates unrounded — keep scalars exact.
                        arr = arr.astype(F32)
                    ivals.extend(uintmath._int_operand(x) for x in arr.ravel())
            ivals = [(v & _U32) if base == "uint" else _s32(v) for v in ivals]
            # A short argument list zero-fills to the declared width: the
            # oracle fills its pooled integer result in place and any
            # component past the supplied ones reads `?? 0`
            # (glsl-runtime.js #integerVector).
            if len(ivals) < width:
                ivals = ivals + [0] * (width - len(ivals))
            if width == 1:
                return ivals[0]
            if base == "uint" and self.js_uvec_numbers:
                return _UIntVector(ivals[:width])
            return np.array(ivals[:width], dtype=np.int64)
        if width == 1:
            c = supplied[0]
            return f32(c if _is_scalar(c) else np.asarray(c, dtype=F32).ravel()[0])
        if len(supplied) == 1 and _is_scalar(supplied[0]):
            return np.full(width, F32(supplied[0]), dtype=F32)
        if len(supplied) == 1 and not _is_scalar(supplied[0]):
            # Single vector argument of the declared width: round + copy it
            # directly instead of the flatten-to-Python-lists round trip.
            arr = np.asarray(supplied[0], dtype=F32).ravel()
            if arr.shape[0] == width:
                return arr.copy()
        vals: list = []
        for c in supplied:
            if _is_scalar(c):
                vals.append(F32(c))
            else:
                vals.extend(np.asarray(c, dtype=F32).ravel().tolist())
        arr = np.array(vals[:width], dtype=F32)
        if arr.shape[0] < width:  # pad by repeating last (defensive; valid GLSL won't hit this)
            arr = np.concatenate([arr, np.full(width - arr.shape[0], arr[-1], dtype=F32)])
        return arr

    def construct_raw(self, width: int, *comps, base="float"):
        """A float vecN constructor whose components stay RAW (float64).

        Emulates the oracle's fused inline arithmetic: `vec3(a, b, c)` as an
        operand of a component-wise binary is substituted per component
        (`vec3(a, b, c) / eps` is `[(a) / eps, ...]`), so its float components
        must not round at construction — the fused result rounds once at its
        store. Int/uint components are NOT raw here (the oracle's cpu_float
        conversion rounds them), so callers pass those through `construct`.
        """
        if base in ("int", "uint"):
            return self.construct(width, *comps, base=base)
        supplied = [c for c in comps if c is not None]
        if len(supplied) == 1 and _is_scalar(supplied[0]):
            return np.full(width, np.float64(supplied[0]), dtype=np.float64)
        vals: list = []
        for c in supplied:
            if _is_scalar(c):
                vals.append(np.float64(c))
            else:
                vals.extend(np.asarray(c, dtype=np.float64).ravel().tolist())
        if not vals:
            raise ValueError(f"construct_raw({width}) with no components")
        if len(vals) < width:  # GLSL pads by repeating the last component
            vals.extend([vals[-1]] * (width - len(vals)))
        return np.array(vals[:width], dtype=np.float64)

    def copy(self, vec, base=None):
        # Pass-by-value copy of a function argument, coerced to the *declared*
        # parameter's element type. Float params force float32 (GLSL implicit
        # conversion at the call boundary); int/uint params stay int64 so a uvecN
        # hash seed keeps full precision instead of being truncated to float32.
        if _is_scalar(vec):
            return f32(vec)
        if base == "uint":
            return _UIntVector(vec) if self.js_uvec_numbers else np.array(vec, dtype=np.int64)
        if base == "int":
            return np.array(vec, dtype=np.int64)
        return np.array(vec, dtype=F32)

    def copy_decl(self, vec, base=None):
        # The copyAliasedVectorDeclarations lowering's declaration copy
        # (`vecN v = u;` — see codegen). Post-fix semantics copy; a pre-390071f
        # mounted oracle keeps its published live-alias semantics, so the
        # declaration binds the initializer object itself (exactly what the old
        # `var v = u;` lowering emitted).
        if not _oracle_aliased_declaration_copy():
            return vec
        return self.copy(vec, base)

    # ---- swizzles ----
    def swizzle(self, vec, sw: str):
        idx = _SWIZZLE_INDEX[sw]
        if isinstance(vec, _UIntVector):
            return vec[idx[0]] if len(idx) == 1 else _UIntVector(vec[index] for index in idx)
        if type(vec) is np.ndarray and vec.dtype == F32:
            # Hot path: a stored f32 vector. The generic path below would
            # asarray (no-op), issubdtype (no-op) and astype(F32) (a value-
            # identical copy); fancy indexing / the element read copy anyway.
            return float(vec[idx[0]]) if len(idx) == 1 else vec[idx]
        v = np.asarray(vec)  # preserve dtype (int vectors must stay integer)
        if np.issubdtype(v.dtype, np.integer):
            return int(v[idx[0]]) if len(idx) == 1 else v[idx]
        v = v.astype(F32)  # JS reads a stored f32 element (binary defers the round)
        return float(v[idx[0]]) if len(idx) == 1 else v[idx]

    def assign_swizzle(self, vec, sw: str, value):
        # Copy-on-write: preserve dtype (int vectors stay integer) and give GLSL
        # value semantics (`vec a = b; a.x = 1` must not mutate b). The emitted
        # `obj = rt.assign_swizzle(obj, ...)` rebinds obj to this fresh copy.
        # A stored vector is f32 in JS; snap the base and the assigned value so the
        # write happens at f32 (binary defers rounding). Int vectors stay integer.
        if isinstance(vec, _UIntVector):
            result = _UIntVector(vec)
            idx = [_SWIZZLE[c] for c in sw]
            values = [value] if _is_scalar(value) else list(value)
            for offset, index in enumerate(idx):
                result[index] = values[offset]
            return result
        base = np.asarray(vec)
        if base.dtype.kind in "iu":
            v = np.array(base)
        else:
            v = np.array(base, dtype=F32)  # one conversion+copy (was astype + copy)
        idx = _SWIZZLE_INDEX[sw]
        if _is_scalar(value):
            for j in idx:
                v[j] = value
        else:
            val = np.asarray(_snap32(value)).ravel()
            for k, j in enumerate(idx):
                v[j] = val[k]
        return v

    # ---- operators ----
    def fdiv(self, a, b, width=1):
        from .metal_division import metal_divide

        if _is_scalar(a) and _is_scalar(b):
            return metal_divide(a, b)
        left, right = np.broadcast_arrays(np.asarray(a), np.asarray(b))
        return np.array([metal_divide(x, y) for x, y in zip(left.flat, right.flat, strict=True)], dtype=np.float64)[
            :width
        ]

    def binary(self, op, a, b, width=None, base="float"):
        if op in ("==", "!=", "<", ">", "<=", ">=", "&&", "||"):
            return self._logical(op, a, b)
        if base in ("int", "uint") or op in ("&", "|", "^", "<<", ">>"):
            return self._int_binary(op, a, b, "uint" if base == "uint" else "int")
        # Compute in float64 and DEFER the float32 rounding, matching the JS
        # oracle's canonical GLSL kernels (csl/glsl-runtime.js): scalar temps
        # are plain JS float64 and every vector result is stored into a pooled
        # Float32Array, so f32 rounding happens at the consumption boundaries
        # below (swizzle, dot, component_wise, construct, assign_swizzle,
        # output), not per operator. Rounding per-op double-rounds and diverges
        # by one f32 ULP (verified against the noise generator's simplex).
        # The one deviation from deferral is the width truncation below: JS
        # `binary` allocates the result at the DECLARED type width, so a vec4
        # uniform multiplied into a vec3 expression yields 3 components
        # (csl/runtime.js binary is the transpiled-kernel reference for that
        # storage shape; the canonical path expresses the same op
        # component-wise). Without it, synth/solid's vec4 `color` param leaks
        # its fourth channel and solid alpha diverges from the oracle.
        a_scalar = _is_scalar(a)
        b_scalar = _is_scalar(b)
        # JS scalars are plain float64 numbers: an element read from a stored
        # Float32Array is f32-EXACT but participates in later arithmetic at
        # float64 precision. NumPy scalar operands (np.float32 element reads)
        # would instead promote the whole op to float32 and round every
        # intermediate — a rounding JS never does (grade's srgbToLinear chain,
        # where f32((x+0.055)) then f32(/1.055) fed pow a different argument
        # than the oracle). Convert numpy scalars to Python floats; real f32
        # storage still rounds at the vector consumption boundaries.
        av = float(a) if a_scalar else np.asarray(a, dtype=np.float64)
        bv = float(b) if b_scalar else np.asarray(b, dtype=np.float64)
        if op == "+":
            r = np.add(av, bv)
        elif op == "-":
            r = np.subtract(av, bv)
        elif op == "*":
            r = np.multiply(av, bv)
        elif op == "/":
            r = np.divide(av, bv)
        elif op == "%":
            r = np.fmod(av, bv)
        else:
            raise ValueError(f"unsupported binary op {op!r}")
        if a_scalar and b_scalar:
            return float(r)
        result = np.asarray(r, dtype=np.float64)
        if width is not None and result.ndim > 0 and result.shape[0] > width:
            # JS $rt.binary truncates the component-wise result to the declared
            # type width (csl/runtime.js binary): a vec4 uniform multiplied into
            # a vec3 expression yields 3 components, never 4.
            result = result[:width]
        return result

    def _int_binary(self, op, a, b, base):
        # The JavaScript CPU transpiler emits `/` directly, even when both GLSL
        # operands are integers. Preserve that fractional JS result; explicit
        # int/ivec construction remains the coercion boundary.
        if op == "/":
            av = np.asarray(a, dtype=np.float64)
            bv = np.asarray(b, dtype=np.float64)
            with np.errstate(divide="ignore", invalid="ignore"):
                result = np.divide(av, bv)
            if _is_scalar(a) and _is_scalar(b):
                return float(result)
            return np.asarray(result, dtype=np.float64)
        if base == "uint" and self.js_uvec_numbers:
            return _js_uint_binary(op, a, b)
        if _is_scalar(a) and _is_scalar(b):
            return _int_scalar(op, int(a), int(b), base)
        # element-wise: uint uses uint64 (mul wraps mod 2^64 -> mask mod 2^32)
        dt = np.uint64 if base == "uint" else np.int64
        av = (np.asarray(a).astype(np.int64) & _U32).astype(dt) if base == "uint" else np.asarray(a).astype(np.int64)
        bv = (np.asarray(b).astype(np.int64) & _U32).astype(dt) if base == "uint" else np.asarray(b).astype(np.int64)
        r = _int_vec(op, av, bv, base)
        return np.asarray(r, dtype=np.int64)

    @staticmethod
    def _logical(op, a, b):
        av = float(a) if _is_scalar(a) else np.asarray(a)
        bv = float(b) if _is_scalar(b) else np.asarray(b)
        if op == "==":
            return bool(np.all(av == bv))
        if op == "!=":
            return bool(np.any(av != bv))
        if op == "<":
            return bool(av < bv)
        if op == ">":
            return bool(av > bv)
        if op == "<=":
            return bool(av <= bv)
        if op == ">=":
            return bool(av >= bv)
        if op == "&&":
            return bool(av) and bool(bv)
        if op == "||":
            return bool(av) or bool(bv)
        raise ValueError(op)

    def unary(self, op, a, width=None):
        if op == "-":
            # Defer f32 rounding for vectors (negation is exact anyway); scalars stay float64.
            return (-a) if _is_scalar(a) else np.asarray(-np.asarray(a, dtype=np.float64), dtype=np.float64)
        if op == "!":
            return not bool(a)
        if op == "+":
            return a
        raise ValueError(f"unsupported unary op {op!r}")

    # ---- component-wise builtins ----
    def component_wise(self, name, *args, width=None):
        ov = self.stdlib_override.get(name)
        if ov is not None:
            return ov(*args)
        if name == "atan" and len(args) == 2:  # atan(y, x) -> atan2
            r = np.arctan2(np.asarray(args[0], dtype=np.float64), np.asarray(args[1], dtype=np.float64))
            return f32(float(r)) if all(_is_scalar(a) for a in args) else np.asarray(r, dtype=F32)
        if name in _RELATIONAL:  # lessThan/equal/... -> bvec
            return _RELATIONAL[name](np.asarray(args[0], dtype=F32), np.asarray(args[1], dtype=F32))
        if name == "any":
            return bool(np.any(np.asarray(args[0])))
        if name == "all":
            return bool(np.all(np.asarray(args[0])))
        if name == "not":
            return np.logical_not(np.asarray(args[0]))
        if name == "isnan":
            result = np.isnan(np.asarray(args[0]))
            return bool(result) if _is_scalar(args[0]) else result
        # Compute in float64 (like JS Math.*), then round to float32 (fround) —
        # matches the reference engine's transcendentals; a float32 sin/pow path
        # diverges enough to blow the +/-2 tolerance in noise chains.
        # Snap vector args to f32 first (JS applies these to stored Float32Array
        # values), then compute in float64 and round the result to f32.
        # Scalar args become Python floats: numpy scalars (np.float32 element
        # reads) would promote the whole ufunc to float32 and round before the
        # float64 computation the JS Math.* helpers perform.
        arrs = [float(a) if _is_scalar(a) else np.asarray(_snap32(a), dtype=np.float64) for a in args]
        fn = _COMPONENT.get(name)
        if fn is None:
            raise ValueError(f"unsupported builtin {name!r}")
        r = fn(*arrs)
        if all(_is_scalar(a) for a in args):
            return f32(r)
        return np.asarray(r, dtype=F32)

    # ---- texture ----
    def _transparent_black(self):
        # A sampler binding that the pass lists no input for reads transparent
        # black, as upstream's backends bind their default texture for a declared
        # sampler outside pass.inputs (upstream be8ed4cd). A non-Surface binding
        # that does exist stays an error.
        return np.zeros(4, dtype=F32)

    def texture(self, sampler, uv):
        from .sampler import sample_bilinear, sample_nearest_texel_bottom_left

        if sampler is None:
            return self._transparent_black()
        if getattr(sampler, "data", None) is None:
            raise TypeError("GLSL texture sampler must be a Surface")

        # Sample at f32 coords — JS reads the uv from a stored Float32Array (binary
        # defers the round). float64 coords would floor/interpolate a hair differently.
        u = f32(float(uv[0]))
        v = f32(float(uv[1]))
        if getattr(sampler, "filter", "nearest") == "linear":
            return sample_bilinear(sampler, u, v)
        return sample_nearest_texel_bottom_left(sampler, u, v)

    def texture_size(self, sampler):
        return np.array([sampler.width, sampler.height], dtype=F32)

    def texel_fetch(self, sampler, coord, lod=0):
        if sampler is None:
            return self._transparent_black()
        if getattr(sampler, "data", None) is None:
            raise TypeError("GLSL texelFetch sampler must be a Surface")
        w, h = sampler.width, sampler.height
        x = min(max(int(coord[0]), 0), w - 1)
        # GL bottom-left origin -> top-down storage row flip (integer texel).
        ty = min(max(h - 1 - int(coord[1]), 0), h - 1)
        i = (ty * w + x) * 4
        d = sampler.data
        return np.array([d[i], d[i + 1], d[i + 2], d[i + 3]], dtype=F32)

    # ---- uint32 / half-float primitives (delegate to bit-exact uintmath) ----
    def pcg3d(self, v):
        arr = np.asarray(v).astype(np.int64)
        r = uintmath.pcg3d([int(arr[0]) & _U32, int(arr[1]) & _U32, int(arr[2]) & _U32])
        return _UIntVector(r) if self.js_uvec_numbers else np.asarray(r, dtype=np.int64)

    def hash_uint(self, x):
        return uintmath.hash_uint32(int(x) & _U32)

    def hash_uint_lcg(self, x):
        return uintmath.hash_uint_lcg(int(x) & _U32)

    def float_bits_to_uint(self, f):
        return uintmath.float_bits_to_uint(float(f))

    def uint_bits_to_float(self, u):
        return f32(uintmath.uint_bits_to_float(int(u) & _U32))

    def pack_half_2x16(self, v):
        return uintmath.pack_half_2x16([float(v[0]), float(v[1])])

    def unpack_half_2x16(self, u):
        return np.asarray(uintmath.unpack_half_2x16(int(u) & _U32), dtype=F32)

    def to_int(self, x):
        # JS lowering is `(value ?? 0) | 0` per component: truncate toward
        # zero, wrap to signed 32-bit, and coerce NaN/Infinity to 0
        # (uintmath._int_operand), matching src/csl/glsl-runtime.js
        # #integerVector.
        if _is_scalar(x):
            return _s32(uintmath._int_operand(x))
        arr = np.asarray(x)
        if arr.dtype.kind in "iu":
            return arr.astype(np.int64, copy=False)
        return np.array([_s32(uintmath._int_operand(v)) for v in arr.ravel()], dtype=np.int64)

    def to_uint(self, x):
        if _is_scalar(x):
            return uintmath._int_operand(x) & _U32
        arr = np.asarray(x)
        if arr.dtype.kind in "iu":
            return arr.astype(np.int64, copy=False) & _U32
        return np.array([uintmath._int_operand(v) & _U32 for v in arr.ravel()], dtype=np.int64)

    # ---- vector geometry (snap args to f32; dot folds each accumulated term
    # when the oracle carries the fma chain, else accumulates float64 and
    # rounds once) ----
    def dot(self, a, b, width=None):
        return f32(
            _dot64(
                np.asarray(_snap32(a), dtype=np.float64),
                np.asarray(_snap32(b), dtype=np.float64),
                fma=_oracle_dot_fma(),
            )
        )

    def length(self, a, width=None):
        # JS length is F32(sqrt(dot)), and dot is itself f32 — per-term folded
        # when the oracle carries the fma chain — so the squared magnitude is
        # dot's f32 value before the sqrt. Match that.
        v = np.asarray(_snap32(a), dtype=np.float64)
        return f32(float(np.sqrt(f32(_dot64(v, v, fma=_oracle_dot_fma())))))

    def distance(self, a, b, width=None):
        # JS distance is length(subtract(a, b)): the difference is stored f32 per
        # component, then its dot is F32-rounded before the sqrt.
        d = (np.asarray(_snap32(a), dtype=np.float64) - np.asarray(_snap32(b), dtype=np.float64)).astype(F32)
        d = d.astype(np.float64)
        return f32(float(np.sqrt(f32(_dot64(d, d, fma=_oracle_dot_fma())))))

    def normalize(self, a, width=None):
        v = np.asarray(_snap32(a), dtype=np.float64)
        # JS normalize divides by length(), which is f32-rounded (float(Math.sqrt)).
        # Dividing by the full-precision float64 magnitude instead diverges ~1 ULP —
        # invisible in most chains but decisive where it feeds a branch (parallax's
        # ray-march break snaps a nearest-sampled height to a different texel).
        # Its length() rounds the dot to f32 before the sqrt, as length() does.
        mag = float(F32(np.sqrt(f32(_dot64(v, v, fma=_oracle_dot_fma())))))
        if mag == 0.0:
            return np.zeros(v.shape[0], dtype=F32)
        return (v / mag).astype(F32)

    def cross(self, a, b):
        return np.cross(np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)).astype(F32)

    def reflect(self, i, n):
        iv = np.asarray(i, dtype=np.float64)
        nv = np.asarray(n, dtype=np.float64)
        return (iv - 2.0 * _dot64(nv, iv, fma=_oracle_dot_fma()) * nv).astype(F32)

    def refract(self, i, n, eta):
        iv = np.asarray(i, dtype=np.float64)
        nv = np.asarray(n, dtype=np.float64)
        e = float(eta)
        d = _dot64(nv, iv, fma=_oracle_dot_fma())
        k = 1.0 - e * e * (1.0 - d * d)
        if k < 0.0:
            return np.zeros(iv.shape[0], dtype=F32)
        return (e * iv - (e * d + np.sqrt(k)) * nv).astype(F32)

    # ---- matrices (flat, column-major: element [col*N + row]) ----
    def matrix_mult(self, a, b, dim):
        n = int(dim)
        av = np.asarray(a, dtype=np.float64)
        bv = np.asarray(b, dtype=np.float64)
        a_mat = av.size == n * n
        b_mat = bv.size == n * n
        if a_mat and b_mat:  # GLSL A*B, both column-major -> (Bcm @ Acm)
            r = (bv.reshape(n, n) @ av.reshape(n, n)).ravel()
        elif a_mat:  # mat * vec
            r = bv @ av.reshape(n, n)
        else:  # vec * mat
            r = bv.reshape(n, n) @ av
        return np.asarray(r, dtype=F32)

    def mat_col(self, mat, i, dim):
        n = int(dim)
        c = int(i)
        return np.asarray(mat, dtype=F32)[c * n : (c + 1) * n].astype(F32)

    # ---- Metal-matching trig and fused 2x2 rotation (mirrors glsl-runtime.js) ----
    fma32 = staticmethod(_fma32)

    @staticmethod
    def metal_sin(value) -> float:
        return _metal_quarter_turn_sin(value)

    @staticmethod
    def metal_cos(value) -> float:
        return _metal_quarter_turn_cos(value)

    @staticmethod
    def metal_rotate_mat2_vec2(matrix, uv):
        """Column-major 2x2 rotation multiply matching Metal's FMA schedule."""
        vx = f32(float(uv[0]))
        vy = f32(float(uv[1]))
        x = _fma32(f32(float(matrix[0])), vx, f32(f32(float(matrix[2])) * vy))
        y = _fma32(f32(float(matrix[3])), vy, f32(f32(float(matrix[1])) * vx))
        if isinstance(uv, np.ndarray) and uv.dtype == F32:
            uv[0] = x
            uv[1] = y
            return uv
        return np.array([x, y], dtype=F32)

    # ---- arrays (GLSL fixed-size arrays -> Python lists) ----
    @staticmethod
    def new_array(n, width=1):
        n = int(n)
        if width <= 1:
            return [0.0] * n
        return [np.zeros(int(width), dtype=F32) for _ in range(n)]

    @staticmethod
    def array(elems):
        return list(elems)

    def bit_not(self, x):
        if _is_scalar(x):
            return _s32(~int(x))
        return ~np.asarray(x).astype(np.int64)


def _s32arr(x):
    return (((x.astype(np.int64) + 0x80000000) & _U32) - 0x80000000).astype(np.int64)


def _js_uint_binary(op, a, b):
    """Apply the operators emitted for uvec expressions by the JS backend."""

    scalar = _is_scalar(a) and _is_scalar(b)
    av, bv = np.broadcast_arrays(np.asarray(a, dtype=object), np.asarray(b, dtype=object))

    def calculate(left, right):
        if op == "+":
            return float(left) + float(right)
        if op == "-":
            return float(left) - float(right)
        if op == "*":
            return float(left) * float(right)
        if op == "%":
            return float(np.fmod(float(left), float(right))) if right else float("nan")
        left_i = _s32(uintmath.u32(left))
        shift = uintmath.u32(right) & 31
        if op == "&":
            return _s32(left_i & _s32(uintmath.u32(right)))
        if op == "|":
            return _s32(left_i | _s32(uintmath.u32(right)))
        if op == "^":
            return _s32(left_i ^ _s32(uintmath.u32(right)))
        if op == "<<":
            return _s32(left_i << shift)
        if op == ">>":
            return _s32(left_i >> shift)
        raise ValueError(f"unsupported uint op {op!r}")

    values = [calculate(left, right) for left, right in zip(av.flat, bv.flat, strict=True)]
    return values[0] if scalar else _UIntVector(values)


def _int_scalar(op, a, b, base):
    if base == "uint":
        a &= _U32
        b &= _U32
        table = {
            "+": uintmath.uadd,
            "-": uintmath.usub,
            "*": uintmath.umul,
            "&": uintmath.uand,
            "|": uintmath.uor,
            "^": uintmath.uxor,
            "<<": uintmath.ushl,
            ">>": uintmath.ushr,
            "%": lambda x, y: (x % y) if y else 0,
        }
        return table[op](a, b)
    if op == "+":
        return _s32(a + b)
    if op == "-":
        return _s32(a - b)
    if op == "*":
        return _s32(a * b)
    if op == "&":
        return _s32(a & b)
    if op == "|":
        return _s32(a | b)
    if op == "^":
        return _s32(a ^ b)
    if op == "<<":
        return _s32(a << (b & 31))
    if op == ">>":
        return a >> (b & 31)
    if op == "%":
        return _s32(a - b * int(a / b)) if b else 0
    raise ValueError(f"unsupported int op {op!r}")


def _int_vec(op, av, bv, base):
    if base == "uint":
        m = np.uint64(_U32)
        if op == "+":
            return (av + bv) & m
        if op == "-":
            return (av - bv) & m
        if op == "*":
            return (av * bv) & m
        if op == "&":
            return av & bv
        if op == "|":
            return av | bv
        if op == "^":
            return av ^ bv
        if op == "<<":
            return (av << (bv & np.uint64(31))) & m
        if op == ">>":
            return av >> (bv & np.uint64(31))
        if op == "%":
            return np.where(bv == 0, 0, av % np.maximum(bv, np.uint64(1)))
        raise ValueError(f"unsupported uint op {op!r}")
    if op == "+":
        return _s32arr(av + bv)
    if op == "-":
        return _s32arr(av - bv)
    if op == "*":
        return _s32arr(av * bv)
    if op == "&":
        return av & bv
    if op == "|":
        return av | bv
    if op == "^":
        return av ^ bv
    if op == "<<":
        return _s32arr(av << (bv & 31))
    if op == ">>":
        return av >> (bv & 31)
    if op == "%":
        safe = np.where(bv == 0, 1, bv)
        q = np.trunc(av / safe).astype(np.int64)
        return np.where(bv == 0, 0, av - bv * q)
    raise ValueError(f"unsupported int op {op!r}")


def _clamp(x, lo, hi):
    return np.minimum(np.maximum(x, lo), hi)


def _mix(a, b, t):
    return a * (1.0 - t) + b * t


def _smoothstep(e0, e1, x):
    # np.divide (not Python /) so e0==e1 yields IEEE nan/inf like JS rather than
    # raising ZeroDivisionError; clip then resolves it to 0/1. Common at defaults
    # (e.g. smoothstep with a zero-width band collapses to a step).
    t = np.clip(np.divide(x - e0, e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


_PI = 3.141592653589793

_RELATIONAL = {
    "lessThan": np.less,
    "lessThanEqual": np.less_equal,
    "greaterThan": np.greater,
    "greaterThanEqual": np.greater_equal,
    "equal": np.equal,
    "notEqual": np.not_equal,
}

_COMPONENT = {
    "abs": np.abs,
    "floor": np.floor,
    "ceil": np.ceil,
    "fract": lambda x: x - np.floor(x),
    "sign": np.sign,
    "sqrt": np.sqrt,
    "inversesqrt": lambda x: 1.0 / np.sqrt(x),
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "asin": np.arcsin,
    "acos": np.arccos,
    "atan": np.arctan,
    "sinh": np.sinh,
    "cosh": np.cosh,
    "tanh": np.tanh,
    "exp": np.exp,
    "log": np.log,
    "exp2": np.exp2,
    "log2": np.log2,
    "radians": lambda x: x * (_PI / 180.0),
    "degrees": lambda x: x * (180.0 / _PI),
    "min": np.minimum,
    "max": np.maximum,
    "pow": np.power,
    "clamp": _clamp,
    "mix": _mix,
    "step": lambda edge, x: np.where(x < edge, 0.0, 1.0),
    "smoothstep": _smoothstep,
    "mod": lambda x, y: x - y * np.floor(np.divide(x, y)),
    "trunc": np.trunc,
    "round": lambda x: np.floor(x + 0.5),
}
