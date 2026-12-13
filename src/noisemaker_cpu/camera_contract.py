"""Shared program camera contract matching noisemaker-for-cpu src/runtime/camera-contract.js."""

from __future__ import annotations

import math

import numpy as np

from .camera_math import look_at_matrix, orthographic_matrix, perspective_matrix

_F32 = np.float32


def _f32(value) -> float:
    return float(_F32(value))


def _is_finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


CAMERA_FIELDS = {
    "pos": {"type": "vec3", "default": (0.0, 0.0, 5.0), "range": (-100.0, 100.0)},
    "target": {"type": "vec3", "default": (0.0, 0.0, 0.0), "range": (-100.0, 100.0)},
    "up": {"type": "vec3", "default": (0.0, 1.0, 0.0), "range": (-1.0, 1.0)},
    "fov": {"type": "float", "default": 60.0, "range": (1.0, 179.0)},
    "height": {"type": "float", "default": 2.0, "range": (0.01, 100.0)},
    "near": {"type": "float", "default": 0.1, "range": (0.0001, 10000.0)},
    "far": {"type": "float", "default": 1000.0, "range": (0.0001, 10000.0)},
}


def default_program_camera() -> dict:
    return {
        name: (list(spec["default"]) if spec["type"] == "vec3" else spec["default"])
        for name, spec in CAMERA_FIELDS.items()
    }


def validate_program_camera(camera: dict) -> dict:
    if not isinstance(camera, dict):
        raise TypeError("camera must be a dict")
    for name in camera:
        if name not in CAMERA_FIELDS:
            raise TypeError(f"camera has no field '{name}'")
    for name, spec in CAMERA_FIELDS.items():
        value = camera.get(name)
        if spec["type"] == "vec3":
            if (
                value is None
                or isinstance(value, (str, bytes, dict))
                or len(value) != 3
                or not all(_is_finite_number(value[i]) for i in range(3))
            ):
                raise TypeError(f"camera.{name} must be three finite numbers")
        elif not _is_finite_number(value):
            raise TypeError(f"camera.{name} must be a finite number")
    if all(_f32(camera["pos"][i]) == _f32(camera["target"][i]) for i in range(3)):
        raise ValueError("camera.pos must not equal camera.target")
    if not (camera["fov"] > 0 and camera["fov"] <= 179):
        raise ValueError(f"camera.fov must be greater than 0 and at most 179 degrees (got {camera['fov']})")
    if not (camera["height"] > 0):
        raise ValueError(f"camera.height must be greater than 0 (got {camera['height']})")
    if not (camera["near"] > 0):
        raise ValueError(f"camera.near must be greater than 0 (got {camera['near']})")
    if not (camera["far"] > camera["near"]):
        raise ValueError(f"camera.far must be greater than camera.near (got {camera['far']})")
    return camera


class ProgramCamera:
    def __init__(self, fields: dict | None = None):
        self._state = default_program_camera()
        self._written: set[str] = set()
        if fields is not None:
            self.set(fields)

    def set(self, fields: dict) -> ProgramCamera:
        if not isinstance(fields, dict):
            raise TypeError("camera fields must be a dict")
        nxt = {k: (list(v) if isinstance(v, list) else v) for k, v in self._state.items()}
        for name, value in fields.items():
            if name not in CAMERA_FIELDS:
                raise TypeError(f"camera has no field '{name}'")
            nxt[name] = list(value) if CAMERA_FIELDS[name]["type"] == "vec3" and value is not None else value
        self._state = validate_program_camera(nxt)
        self._written.update(fields.keys())
        return self

    @property
    def state(self) -> dict:
        return self._state


def to_webgpu_clip(m: np.ndarray) -> np.ndarray:
    for column in range(4):
        i = column * 4
        m[i + 1] = _F32(-float(m[i + 1]))
        m[i + 2] = _F32((float(m[i + 2]) + float(m[i + 3])) * 0.5)
    return m


def view_matrix(out: np.ndarray, camera: dict) -> np.ndarray:
    return look_at_matrix(out, camera["pos"], camera["target"], camera["up"])


def projection_matrix(
    out: np.ndarray,
    camera: dict,
    output: dict,
    *,
    projection: str = "perspective",
    backend: str = "webgl2",
) -> np.ndarray:
    width = output.get("width", 0) if isinstance(output, dict) else 0
    height = output.get("height", 0) if isinstance(output, dict) else 0
    if not (width > 0 and height > 0):
        raise ValueError("the output must have a positive width and height")
    aspect = width / height
    if projection == "perspective":
        perspective_matrix(out, camera["fov"], aspect, camera["near"], camera["far"])
    elif projection == "orthographic":
        orthographic_matrix(out, camera["height"], aspect, camera["near"], camera["far"])
    else:
        raise ValueError(f"unknown projection '{projection}'")
    if backend == "webgpu":
        to_webgpu_clip(out)
    elif backend != "webgl2":
        raise ValueError(f"unknown backend '{backend}'")
    return out
