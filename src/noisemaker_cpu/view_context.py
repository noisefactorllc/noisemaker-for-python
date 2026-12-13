"""Shared camera view context matching noisemaker-for-cpu src/runtime/view-context.js."""

from __future__ import annotations

import math

import numpy as np

from .automation import resolve_automation_uniform
from .camera_contract import CAMERA_FIELDS, ProgramCamera, to_webgpu_clip, validate_program_camera
from .camera_math import (
    deg_to_rad,
    look_at_matrix,
    mat4_create,
    mat4_invert,
    mat4_multiply,
    orthographic_matrix,
    perspective_matrix,
    tile_frustum_matrix,
    tile_orthographic_matrix,
)

_F32 = np.float32
_BACKENDS = ("webgl2", "webgpu")
_PROJECTIONS = ("perspective", "orthographic")

VIEW_GLOBALS = {
    "viewMatrix": "mat4",
    "projectionMatrix": "mat4",
    "inverseViewProjection": "mat4",
    "viewPosition": "vec3",
    "viewNear": "float",
    "viewFar": "float",
    "viewTanHalfFov": "float",
    "viewOrthoHeight": "float",
}


def resolve_tile(region: dict | None, width: int, height: int) -> dict | None:
    if not isinstance(region, dict):
        return None
    offset = region.get("offset")
    full_resolution = region.get("fullResolution")
    if not isinstance(offset, (list, tuple, np.ndarray)) or len(offset) != 2:
        return None
    if not isinstance(full_resolution, (list, tuple, np.ndarray)) or len(full_resolution) != 2:
        return None
    x, y = float(offset[0]), float(offset[1])
    full_width, full_height = float(full_resolution[0]), float(full_resolution[1])
    if not all(math.isfinite(v) for v in (x, y, full_width, full_height)):
        return None
    if full_width <= 0 or full_height <= 0:
        return None
    if x == 0 and y == 0 and full_width == width and full_height == height:
        return None
    return {
        "x": x,
        "y": y,
        "width": float(width),
        "height": float(height),
        "fullWidth": full_width,
        "fullHeight": full_height,
    }


def _matrix_set() -> dict[str, np.ndarray]:
    return {
        "projection": mat4_create(),
        "viewProjection": mat4_create(),
        "inverseViewProjection": mat4_create(),
    }


class ViewContext:
    def __init__(self, camera: ProgramCamera | None = None):
        self.camera = camera if camera is not None else ProgramCamera()
        self.width = 1
        self.height = 1
        self.aspect = 1.0
        self.tile_region = None
        self.tile = None
        self.render_scale = 1.0
        self.position = [0.0, 0.0, 5.0]
        self.target = [0.0, 0.0, 0.0]
        self.up = [0.0, 1.0, 0.0]
        self.fov = 60.0
        self.ortho_height = 2.0
        self.near = 0.1
        self.far = 1000.0
        self.tan_half_fov = math.tan(deg_to_rad(self.fov) * 0.5)
        self.view_matrix = mat4_create()
        self._sets = {b: {p: _matrix_set() for p in _PROJECTIONS} for b in _BACKENDS}

    def latch(
        self, width: int, height: int, tile_region: dict | None = None, camera: ProgramCamera | None = None
    ) -> ViewContext:
        if camera is not None:
            self.camera = camera
        state = self.camera.state
        self.width = width
        self.height = height
        self.tile_region = tile_region
        self.render_scale = (tile_region or {}).get("renderScale", 1.0)
        tile = resolve_tile(tile_region, width, height)
        self.tile = tile
        self.aspect = (tile["fullWidth"] / tile["fullHeight"]) if tile else (width / height)
        self.position = list(state["pos"])
        self.target = list(state["target"])
        self.up = list(state["up"])
        self.fov = float(state["fov"])
        self.ortho_height = float(state["height"])
        self.near = float(state["near"])
        self.far = float(state["far"])
        self.tan_half_fov = math.tan(deg_to_rad(self.fov) * 0.5)

        look_at_matrix(self.view_matrix, state["pos"], state["target"], state["up"])
        gl = self._sets["webgl2"]
        if tile:
            tile_frustum_matrix(gl["perspective"]["projection"], self.fov, self.near, self.far, tile)
            tile_orthographic_matrix(gl["orthographic"]["projection"], self.ortho_height, self.near, self.far, tile)
        else:
            perspective_matrix(gl["perspective"]["projection"], self.fov, width / height, self.near, self.far)
            orthographic_matrix(
                gl["orthographic"]["projection"], self.ortho_height, width / height, self.near, self.far
            )
        for projection in _PROJECTIONS:
            self._sets["webgpu"][projection]["projection"][:] = gl[projection]["projection"]
            to_webgpu_clip(self._sets["webgpu"][projection]["projection"])
            for backend in _BACKENDS:
                mset = self._sets[backend][projection]
                mat4_multiply(mset["viewProjection"], mset["projection"], self.view_matrix)
                if mat4_invert(mset["inverseViewProjection"], mset["viewProjection"]) is None:
                    mset["inverseViewProjection"].fill(0.0)
        return self

    def matrices(self, backend: str = "webgl2", projection: str = "perspective") -> dict[str, np.ndarray]:
        bset = self._sets.get(backend)
        if bset is None or projection not in bset:
            raise ValueError(f"no view matrices for backend '{backend}' and projection '{projection}'")
        return bset[projection]

    def write_globals(self, globals_out: dict | None = None, backend: str = "webgl2") -> dict:
        out = {} if globals_out is None else globals_out
        mset = self.matrices(backend, "perspective")
        out["viewMatrix"] = np.array(self.view_matrix, dtype=_F32, copy=True)
        out["projectionMatrix"] = np.array(mset["projection"], dtype=_F32, copy=True)
        out["inverseViewProjection"] = np.array(mset["inverseViewProjection"], dtype=_F32, copy=True)
        out["viewPosition"] = np.array(self.position, dtype=_F32)
        out["viewNear"] = float(_F32(self.near))
        out["viewFar"] = float(_F32(self.far))
        out["viewTanHalfFov"] = float(_F32(self.tan_half_fov))
        out["viewOrthoHeight"] = float(_F32(self.ortho_height))
        return out


def normalize_view_bindings(raw: dict) -> dict:
    return {
        "viewMatrix": np.asarray(raw["viewMatrix"], dtype=_F32),
        "projectionMatrix": np.asarray(raw["projectionMatrix"], dtype=_F32),
        "inverseViewProjection": np.asarray(raw["inverseViewProjection"], dtype=_F32),
        "viewPosition": np.asarray(raw["viewPosition"], dtype=_F32),
        "viewNear": float(_F32(raw["viewNear"])),
        "viewFar": float(_F32(raw["viewFar"])),
        "viewTanHalfFov": float(_F32(raw["viewTanHalfFov"])),
        "viewOrthoHeight": float(_F32(raw["viewOrthoHeight"])),
    }


def default_view_bindings(
    width: int, height: int, tile_offset=None, full_resolution=None
) -> dict:
    ctx = ViewContext()
    region = (
        {
            "offset": [float(tile_offset[0]), float(tile_offset[1])],
            "fullResolution": [float(full_resolution[0]), float(full_resolution[1])],
        }
        if tile_offset is not None and full_resolution is not None
        else None
    )
    ctx.latch(width, height, region)
    return normalize_view_bindings(ctx.write_globals({}, "webgl2"))


def evaluate_program_view_globals(
    program_camera: dict | None, width: int, height: int, time: float, tile_region: dict | None = None
) -> dict:
    if not program_camera:
        return default_view_bindings(
            width,
            height,
            tile_offset=(tile_region or {}).get("offset"),
            full_resolution=(tile_region or {}).get("fullResolution"),
        )
    fields = {
        name: (list(value) if isinstance(value, list) else value)
        for name, value in program_camera["fields"].items()
    }
    for name in program_camera.get("bound", ()):
        cmin, cmax = CAMERA_FIELDS[name]["range"]
        fields[name] = resolve_automation_uniform(program_camera["fields"][name], time, {"min": cmin, "max": cmax})
    try:
        validated = validate_program_camera(fields)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"The program camera at time {time} is refused: {exc}") from exc
    ctx = ViewContext(ProgramCamera(validated))
    ctx.latch(width, height, tile_region)
    return normalize_view_bindings(ctx.write_globals({}, "webgl2"))
