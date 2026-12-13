"""Pure right-handed camera matrix math matching noisemaker-for-cpu src/runtime/camera-math.js."""

from __future__ import annotations

import math

import numpy as np

_F32 = np.float32


def _f32(value) -> float:
    return float(_F32(value))


def deg_to_rad(deg: float) -> float:
    return float(deg) * math.pi / 180.0


def mat4_create() -> np.ndarray:
    return np.array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], dtype=_F32)


def mat4_identity(out: np.ndarray) -> np.ndarray:
    for i in range(16):
        out[i] = 1.0 if i % 5 == 0 else 0.0
    return out


def mat4_multiply(out: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    scratch = [0.0] * 16
    af = [float(v) for v in a]
    bf = [float(v) for v in b]
    for col in range(4):
        c4 = col * 4
        b0, b1, b2, b3 = bf[c4], bf[c4 + 1], bf[c4 + 2], bf[c4 + 3]
        for row in range(4):
            scratch[c4 + row] = (
                af[row] * b0
                + af[4 + row] * b1
                + af[8 + row] * b2
                + af[12 + row] * b3
            )
    for i in range(16):
        out[i] = _F32(scratch[i])
    return out


def mat4_invert(out: np.ndarray, a: np.ndarray) -> np.ndarray | None:
    m = [0.0] * 32
    af = [float(v) for v in a]
    for row in range(4):
        for col in range(8):
            m[row * 8 + col] = af[col * 4 + row] if col < 4 else (1.0 if col - 4 == row else 0.0)
    for col in range(4):
        pivot = col
        for row in range(col + 1, 4):
            if abs(m[row * 8 + col]) > abs(m[pivot * 8 + col]):
                pivot = row
        if not m[pivot * 8 + col]:
            return None
        if pivot != col:
            for j in range(8):
                m[pivot * 8 + j], m[col * 8 + j] = m[col * 8 + j], m[pivot * 8 + j]
        factor = m[col * 8 + col]
        for j in range(8):
            m[col * 8 + j] /= factor
        for row in range(4):
            if row == col:
                continue
            scale = m[row * 8 + col]
            for j in range(8):
                m[row * 8 + j] -= scale * m[col * 8 + j]
    for row in range(4):
        for col in range(4):
            out[col * 4 + row] = _F32(m[row * 8 + col + 4])
    return out


def mat4_perspective(out: np.ndarray, fovy: float, aspect: float, near: float, far: float | None) -> np.ndarray:
    f = 1.0 / math.tan(fovy / 2.0)
    out.fill(0.0)
    out[0] = _F32(f / aspect)
    out[5] = _F32(f)
    out[11] = _F32(-1.0)
    if far is not None and not math.isinf(far):
        inv = 1.0 / (near - far)
        out[10] = _F32((far + near) * inv)
        out[14] = _F32(2.0 * far * near * inv)
    else:
        out[10] = _F32(-1.0)
        out[14] = _F32(-2.0 * near)
    return out


def mat4_frustum(
    out: np.ndarray, left: float, right: float, bottom: float, top: float, near: float, far: float
) -> np.ndarray:
    rl = 1.0 / (right - left)
    tb = 1.0 / (top - bottom)
    nf = 1.0 / (near - far)
    out.fill(0.0)
    out[0] = _F32(2.0 * near * rl)
    out[5] = _F32(2.0 * near * tb)
    out[8] = _F32((right + left) * rl)
    out[9] = _F32((top + bottom) * tb)
    out[10] = _F32((far + near) * nf)
    out[11] = _F32(-1.0)
    out[14] = _F32(2.0 * far * near * nf)
    return out


def mat4_look_at(out: np.ndarray, eye, center, up) -> np.ndarray:
    ex, ey, ez = float(eye[0]), float(eye[1]), float(eye[2])
    cx, cy, cz = float(center[0]), float(center[1]), float(center[2])
    ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
    zx = ex - cx
    zy = ey - cy
    zz = ez - cz
    if abs(zx) < 1e-6 and abs(zy) < 1e-6 and abs(zz) < 1e-6:
        return mat4_identity(out)
    n = 1.0 / math.sqrt(zx * zx + zy * zy + zz * zz)
    zx *= n
    zy *= n
    zz *= n
    xx = uy * zz - uz * zy
    xy = uz * zx - ux * zz
    xz = ux * zy - uy * zx
    n = math.sqrt(xx * xx + xy * xy + xz * xz)
    n = (1.0 / n) if n else 0.0
    xx *= n
    xy *= n
    xz *= n
    yx = zy * xz - zz * xy
    yy = zz * xx - zx * xz
    yz = zx * xy - zy * xx
    n = math.sqrt(yx * yx + yy * yy + yz * yz)
    n = (1.0 / n) if n else 0.0
    yx *= n
    yy *= n
    yz *= n
    out[0] = _F32(xx)
    out[1] = _F32(yx)
    out[2] = _F32(zx)
    out[3] = _F32(0.0)
    out[4] = _F32(xy)
    out[5] = _F32(yy)
    out[6] = _F32(zy)
    out[7] = _F32(0.0)
    out[8] = _F32(xz)
    out[9] = _F32(yz)
    out[10] = _F32(zz)
    out[11] = _F32(0.0)
    out[12] = _F32(-(xx * ex + xy * ey + xz * ez))
    out[13] = _F32(-(yx * ex + yy * ey + yz * ez))
    out[14] = _F32(-(zx * ex + zy * ey + zz * ez))
    out[15] = _F32(1.0)
    return out


def view_up(out, eye, center, up):
    fx = _f32(center[0]) - _f32(eye[0])
    fy = _f32(center[1]) - _f32(eye[1])
    fz = _f32(center[2]) - _f32(eye[2])
    ux = _f32(up[0])
    uy = _f32(up[1])
    uz = _f32(up[2])
    given = ux != 0.0 or uy != 0.0 or uz != 0.0
    if not given:
        uy = 1.0
    cx = fy * uz - fz * uy
    cy = fz * ux - fx * uz
    cz = fx * uy - fy * ux
    along_up = cx == 0.0 and cy == 0.0 and cz == 0.0 and (fx != 0.0 or fy != 0.0 or fz != 0.0)
    if not along_up:
        out[0] = _F32(up[0]) if given else _F32(0.0)
        out[1] = _F32(up[1]) if given else _F32(1.0)
        out[2] = _F32(up[2]) if given else _F32(0.0)
        return out
    along_z = ux == 0.0 and uy == 0.0
    out[0] = _F32(0.0)
    out[1] = _F32(1.0 if along_z else 0.0)
    out[2] = _F32(0.0 if along_z else (-1.0 if (fx * ux + fy * uy + fz * uz) < 0.0 else 1.0))
    return out


def look_at_matrix(out: np.ndarray, eye, center, up) -> np.ndarray:
    look_eye = np.array([eye[0], eye[1], eye[2]], dtype=_F32)
    look_center = np.array([center[0], center[1], center[2]], dtype=_F32)
    look_up = np.array([up[0], up[1], up[2]], dtype=_F32)
    view_up(look_up, look_eye, look_center, look_up)
    return mat4_look_at(out, look_eye, look_center, look_up)


def perspective_matrix(out: np.ndarray, fov_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    return mat4_perspective(out, deg_to_rad(fov_deg), aspect, near, far)


def tile_frustum_matrix(out: np.ndarray, fov_deg: float, near: float, far: float, tile: dict) -> np.ndarray:
    top = near * math.tan(deg_to_rad(fov_deg) * 0.5)
    right = top * (tile["fullWidth"] / tile["fullHeight"])
    left = -right + 2.0 * right * (tile["x"] / tile["fullWidth"])
    tile_right = -right + 2.0 * right * ((tile["x"] + tile["width"]) / tile["fullWidth"])
    bottom = -top + 2.0 * top * (tile["y"] / tile["fullHeight"])
    tile_top = -top + 2.0 * top * ((tile["y"] + tile["height"]) / tile["fullHeight"])
    return mat4_frustum(out, left, tile_right, bottom, tile_top, near, far)


def orthographic_matrix(out: np.ndarray, height: float, aspect: float, near: float, far: float) -> np.ndarray:
    top = height / 2.0
    right = top * aspect
    out.fill(0.0)
    out[0] = _F32(1.0 / right)
    out[5] = _F32(1.0 / top)
    out[10] = _F32(-2.0 / (far - near))
    out[14] = _F32(-(far + near) / (far - near))
    out[15] = _F32(1.0)
    return out


def tile_orthographic_matrix(out: np.ndarray, height: float, near: float, far: float, tile: dict) -> np.ndarray:
    top = height / 2.0
    right = top * (tile["fullWidth"] / tile["fullHeight"])
    left = -right + 2.0 * right * (tile["x"] / tile["fullWidth"])
    tile_right = -right + 2.0 * right * ((tile["x"] + tile["width"]) / tile["fullWidth"])
    bottom = -top + 2.0 * top * (tile["y"] / tile["fullHeight"])
    tile_top = -top + 2.0 * top * ((tile["y"] + tile["height"]) / tile["fullHeight"])
    out.fill(0.0)
    out[0] = _F32(2.0 / (tile_right - left))
    out[5] = _F32(2.0 / (tile_top - bottom))
    out[10] = _F32(-2.0 / (far - near))
    out[12] = _F32(-(tile_right + left) / (tile_right - left))
    out[13] = _F32(-(tile_top + bottom) / (tile_top - bottom))
    out[14] = _F32(-(far + near) / (far - near))
    out[15] = _F32(1.0)
    return out
