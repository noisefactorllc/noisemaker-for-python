"""Render a bundled effect: load metadata + transpiled kernel, run the pass(es).

P0 supports single-pass generators (solid) and single-input filters (invert).
The multi-pass render graph (named attachments, half-float quantization, blend,
drawMode) is P1.
"""

from __future__ import annotations

import json
import math
import os
import time as _clock

import numpy as np

from .adapters import get_adapter
from .adapters._palette_data import PALETTE_DATA
from .automation import _js_round
from .automation import is_automation_value as _is_automation_value
from .automation import is_bound_value as _is_bound_value
from .automation import is_bound_vector as _is_bound_vector
from .automation import is_finite_number as _is_finite_number
from .automation import resolve_automation_uniform as _resolve_automation_uniform
from .draw_ops import get_draw_op
from .dsl import compile_dsl
from .external_input import empty_mesh_data
from .external_textures import external_data_surface
from .frame_export import CpuFrameExportAdapter, FrameExportQueue
from .iteration import (
    compute_iteration_groups,
    is_particle_state_name,
    is_shared_global_texture,
    iteration_schedule,
)
from .kernel_loader import KernelCache
from . import legacy_1x as _legacy_1x
from .mesh_render import get_mesh_op
from .overlay_gen import OVERLAY_EFFECTS, render_worm_overlay
from .pass_runner import Ctx, run_pass, run_pass_deriv, run_pass_mrt
from .runtime import F32, Runtime, f32, _oracle_pass_repeat_clamp
from .shared_enums import SHARED_ENUMS
from .sink import SinkManager
from .surface import Surface
from .texture_format import quantize_texture
from .view_context import default_view_bindings, evaluate_program_view_globals, normalize_view_bindings

_META = None
_CACHE = KernelCache()
_RADIAN_ROTATION_RENDERERS = frozenset(
    {
        "render/renderLandscape3d",
        "render/pointsRender",
        "render/pointsBillboardRender",
    }
)


def _with_rotation_radians(effect_id, uniforms):
    if not effect_id or effect_id not in _RADIAN_ROTATION_RENDERERS:
        return uniforms
    degrees = uniforms.get("rotation")
    if isinstance(degrees, (int, float, np.integer, np.floating)) and not isinstance(degrees, bool):
        uniforms["rotation"] = float(degrees) * math.pi / 180.0
    elif isinstance(degrees, (list, tuple, np.ndarray)):
        uniforms["rotation"] = [float(d) * math.pi / 180.0 for d in degrees]
    return uniforms
_PARTICLE_STATE_FALLBACK_SIZE = 256
_PARTICLE_STATE_FORMATS = {
    "global_xyz": "rgba32f",
    "global_vel": "rgba32f",
    "global_rgba": "rgba8",
    "global_life_data": "rgba16f",
}


def _is_chain_bundle(value):
    return isinstance(value, dict) and "image" in value


def _chain_bundle(value):
    if _is_chain_bundle(value):
        return value
    return {"image": value, "volume": None, "geometry": None, "volumeSize": None}


def _bundle_output(name, input_surface, resources):
    if not name or name in {"inputTex", "inputTex3d", "inputGeo"}:
        return input_surface
    return resources.get(name)


def _inherit_volume_size(effect, params, bundle):
    volume = bundle["volume"]
    if volume is None or "volumeSize" not in effect.get("params", {}):
        return params
    # On 2.x, inline 3D volume generators own their own volumeSize rather than
    # inheriting the upstream volume's atlas width; shaders 1* preserves legacy
    # inheritance.
    domain = effect.get("domain")
    allowed = (
        {"volume-generator", "volume-filter", "volume-renderer"}
        if _legacy_1x.current_edition() is not None
        else {"volume-filter", "volume-renderer"}
    )
    if domain not in allowed:
        return params
    expected_height = volume.width**2
    if volume.height != expected_height:
        raise ValueError(
            f"input volume atlas expected {volume.width}x{expected_height}, received {volume.width}x{volume.height}"
        )
    inherited = dict(params)
    inherited["volumeSize"] = volume.width
    return inherited


def _automation_param_spec(param):
    """The consumer-range spec upstream's expander builds for automation scaling
    (shaders/src/runtime/expander.js uniformSpecs): a float/int parameter without
    choices scales the 0..1 automation output into its declared min..max (0..100
    when undeclared); an int parameter with choices (a conditional selector) is
    only rounded to the selected integer, scaled into its declared range when it
    declares one. Everything else gets no spec, so an automation value resolves
    unscaled."""
    if not param:
        return None
    param_type = param.get("type")
    if param_type in ("float", "int") and not param.get("choices"):
        param_min = param.get("min")
        param_max = param.get("max")
        return {"min": 0 if param_min is None else param_min, "max": 100 if param_max is None else param_max}
    if param_type == "int" and param.get("choices"):
        spec = {"type": "int"}
        param_min = param.get("min")
        param_max = param.get("max")
        if _is_finite_number(param_min) and _is_finite_number(param_max):
            spec["min"] = param_min
            spec["max"] = param_max
        return spec
    return None


def _resolve_effect_automation(effect, params, time):
    """Resolves `osc(...)` automation values (including bound vector components)
    in a step's params to concrete numbers for this render, using `time`."""
    has_automation = any(_is_bound_value(value) for value in params.values())
    if not has_automation:
        return params
    effect_params = (effect or {}).get("params", {})
    resolved = {}
    for name, value in params.items():
        spec = effect_params.get(name) or {}
        if (_is_automation_value(value) and spec.get("type") in ("float", "int")) or (
            _is_bound_vector(value) and spec.get("type") in ("vec2", "vec3", "vec4")
        ):
            resolved[name] = _resolve_automation_uniform(value, time, _automation_param_spec(spec))
        else:
            resolved[name] = value
    return resolved


def bundle_dir() -> str:
    return os.environ.get("NOISEMAKER_BUNDLE") or os.path.join(os.path.dirname(__file__), "bundle")


def _meta() -> dict:
    edition = _legacy_1x.current_edition()
    if edition is not None:
        return edition["meta"]
    global _META
    if _META is None:
        # `utf-8-sig` decodes away a leading byte-order mark (a file saved as
        # "UTF-8 with BOM") and is identical to `utf-8` for BOM-free files.
        with open(os.path.join(bundle_dir(), "metadata.json"), encoding="utf-8-sig") as f:
            _META = json.load(f)
    return _META


def _kernel_for(key: str):
    edition = _legacy_1x.current_edition()
    if edition is not None:
        kernels = edition.get("kernels")
        if isinstance(kernels, dict) and key in kernels:
            return kernels[key]
        kernel_files = edition.get("kernel_files")
        if not isinstance(kernel_files, dict) or key not in kernel_files:
            raise KeyError(f"legacy 1.x edition {edition['resolved_version']} has no bundled kernel for {key}")
        path = kernel_files[key]

        def legacy_factory():
            with open(path, encoding="utf-8") as f:
                return f.read()

        return edition["kernel_cache"].get(key, legacy_factory)

    def factory():
        fname = key.replace("/", "__").replace(":", "__") + ".py"
        with open(os.path.join(bundle_dir(), "kernels", "python", fname), encoding="utf-8") as f:
            return f.read()

    return _CACHE.get(key, factory)


def _parse_hex(s: str):
    s = s.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    r = int(s[0:2], 16) / 255.0
    g = int(s[2:4], 16) / 255.0
    b = int(s[4:6], 16) / 255.0
    if len(s) >= 8:
        a = int(s[6:8], 16) / 255.0
        return [r, g, b, a]
    return [r, g, b]


class ParameterRangeError(ValueError):
    """A numeric parameter value falls outside its declared min/max range.

    Mirrors the pinned oracle's src/effects/definition.js, which raises
    `RangeError('Parameter "<name>" must be at most <max>')` after coercing
    every numeric parameter value.
    """


def _bound_text(bound) -> str:
    """Render a declared range bound the way JS Number -> String does: the
    metadata declares some maxima as integral floats (1000.0) but the reference
    diagnostic prints `1000`."""
    if isinstance(bound, float) and bound.is_integer():
        return str(int(bound))
    return str(bound)


def _check_param_range(spec: dict, name: str | None, value) -> None:
    """Enforce a numeric parameter's declared min/max range. `name=None` skips
    the check: the unvalidated call paths are the DSL renderer's implicit
    render-seed threading (runtime/renderer.js spreads the render seed into step
    params without a range check, while explicit DSL assignments go through
    coerceWithRange) and per-render resolved `osc()` automation values (the JS
    engine validates the automation object at normalization, never the number
    resolved from it at render time)."""
    if (
        name is None
        or isinstance(value, bool)
        or not isinstance(value, (int, float, np.integer, np.floating))
    ):
        return
    number = value.item() if isinstance(value, (np.integer, np.floating)) else value
    declared_min, declared_max = spec.get("min"), spec.get("max")
    if declared_min is not None and number < declared_min:
        raise ParameterRangeError(f'Parameter "{name}" must be at least {_bound_text(declared_min)}')
    if declared_max is not None and number > declared_max:
        raise ParameterRangeError(f'Parameter "{name}" must be at most {_bound_text(declared_max)}')


DISCRETE_INT_LIMIT = 1 << 24


def _clamp_bound_int(bound, label: str) -> int:
    """Read a declared clamp bound through the same finite/rounded rules as a value.

    A bound is copied into the result after the value's own guards, so it must
    not be able to carry in what those guards refuse: ``float(bound)`` on NaN or
    an infinity leaks the interpreter's ``ValueError``/``OverflowError`` out of
    the coercion, and a bound past the float64 range does the same. Refuse it
    as the shared ``TypeError`` instead.
    """
    try:
        number = float(bound)
    except OverflowError:
        raise TypeError(f"{label} bound must be an integer") from None
    except (TypeError, ValueError) as exc:
        raise TypeError(f"{label} bound must be an integer") from exc
    if not math.isfinite(number):
        raise TypeError(f"{label} bound must be an integer")
    return int(_js_round(number))


def coerce_discrete_int(value, *, min_val=None, max_val=None, name: str | None = None, clamp: bool = False) -> int:
    """Round a numeric value using JS Math.round semantics and enforce the 2^24 discrete integer bound."""
    label = f'Parameter "{name}"' if name is not None else "Integer parameter"
    if isinstance(value, bool):
        number = float(int(value))
    elif isinstance(value, (int, float, np.integer, np.floating)):
        raw = value.item() if isinstance(value, (np.integer, np.floating)) else value
        try:
            number = float(raw)
        except OverflowError:
            # An integer past the float64 range has no finite double value; it
            # is the same "not a finite number" refusal as NaN/inf rather than
            # a leaked OverflowError from the conversion itself.
            raise TypeError(f"{label} must be an integer") from None
    else:
        try:
            number = float(value)
        except OverflowError:
            # A non-builtin numeric (Fraction, arbitrary Decimal) can be too
            # large for a double; refuse it like any other non-finite input
            # instead of leaking the conversion's OverflowError.
            raise TypeError(f"{label} must be an integer") from None
        except (TypeError, ValueError) as exc:
            raise TypeError(f"{label} must be an integer") from exc
    if not math.isfinite(number):
        raise TypeError(f"{label} must be an integer")
    if abs(number) >= DISCRETE_INT_LIMIT:
        raise ParameterRangeError(f"{label} must have magnitude below 2^24 ({DISCRETE_INT_LIMIT})")
    rounded = int(_js_round(number))
    if rounded == 0:
        rounded = 0
    if abs(rounded) >= DISCRETE_INT_LIMIT:
        raise ParameterRangeError(f"{label} must have magnitude below 2^24 ({DISCRETE_INT_LIMIT})")
    if clamp:
        if min_val is not None:
            rounded = max(_clamp_bound_int(min_val, label), rounded)
        if max_val is not None:
            rounded = min(_clamp_bound_int(max_val, label), rounded)
        # A declared bound can itself sit on or past 2^24, which would lift a
        # value that passed both guards above the discrete bound. The clamp is
        # not an escape hatch: report the same 2^24 breach instead of returning
        # an unwritable integer.
        if abs(rounded) >= DISCRETE_INT_LIMIT:
            raise ParameterRangeError(f"{label} must have magnitude below 2^24 ({DISCRETE_INT_LIMIT})")
    return rounded


def _finite_member_number(value, label: str, expected: str) -> float:
    """Return a member/enum index's float64 magnitude, refusing what has none.

    An index is truncated to an int below, so a value with no finite double
    (`10**400`, an unbounded `Decimal`, JSON `Infinity`) must be refused with
    the same `TypeError` as NaN/inf; converting it later would either raise the
    interpreter's `OverflowError` or silently become an unwritable index.
    """
    try:
        number = float(value)
    except OverflowError:
        raise TypeError(f"{label} must be {expected}") from None
    except (TypeError, ValueError) as exc:
        raise TypeError(f"{label} must be {expected}") from exc
    if not math.isfinite(number):
        raise TypeError(f"{label} must be {expected}")
    return number


def _member_choices(spec: dict) -> dict:
    choices = spec.get("choices")
    if isinstance(choices, dict) and choices:
        return choices
    enum_name = spec.get("enum") or spec.get("enumPath")
    if isinstance(enum_name, str) and enum_name:
        return SHARED_ENUMS.get(enum_name.split(".", 1)[0]) or {}
    return {}


def _coerce(spec: dict, value, name: str | None = None):
    t = spec["type"]
    if value is None:
        value = spec.get("default")
    if _is_automation_value(value):
        # An `osc(...)` automation value (numeric params only, matching the JS
        # EffectDefinition.normalizeValue contract) is kept as-is here and
        # resolved to a concrete number per render in _render_effect_once;
        # other types keep rejecting it.
        if t in ("float", "int"):
            return value
        raise TypeError(f'Parameter "{name}" does not accept an osc() automation value')
    if t == "color":
        if isinstance(value, str):
            value = _parse_hex(value)
        return np.array(value, dtype=F32)
    if t in ("vec2", "vec3", "vec4", "mat3"):
        if isinstance(value, str):  # CLI --param: "0.1,0.2,0.3"
            value = [float(x) for x in value.split(",")]
        return np.array(value, dtype=F32)
    if t == "float":
        choices = spec.get("choices") if isinstance(spec.get("choices"), dict) else {}
        was_text = isinstance(value, str)
        if was_text and choices:
            key = value.split(".")[-1]  # "rotation.fwd" -> "fwd"
            if value in choices:
                value = choices[value]
            elif key in choices:
                value = choices[key]
        try:
            number = float(value)
        except OverflowError:
            # An integer literal past the float64 range has no double value, so
            # it is refused as non-finite rather than leaking OverflowError.
            label = f'Parameter "{name}"' if name is not None else "Float parameter"
            raise TypeError(f"{label} must be a finite number") from None
        except (TypeError, ValueError):
            # Only text can spell a choice name. A named choice that resolves to
            # nothing (unknown name or a None group heading) reports the
            # selectable names like the int/enum branch instead of leaking
            # float()'s own message; a non-string is a *type* error, so float()'s
            # TypeError propagates just as the int/enum branch raises TypeError.
            if was_text and choices:
                valid = ", ".join(choice for choice, item in choices.items() if item is not None)
                raise ValueError(f'Parameter "{name}" must be one of {valid}') from None
            raise
        if not math.isfinite(number):
            label = f'Parameter "{name}"' if name is not None else "Float parameter"
            raise TypeError(f"{label} must be a finite number")
        _check_param_range(spec, name, number)
        # Keep the full double like the JS oracle: canonical kernels bind
        # uniforms as plain JS numbers (csl/glsl-runtime.js stores Float32Array
        # results, never the uniform itself), so scalar arithmetic that reads a
        # float uniform runs at double precision until the next f32 boundary.
        # An f32-rounded bind collapsed the e1-e0 denominator in degenerate
        # smoothstep bands (filter/colorReplace smoothing=0) to +0 where JS
        # computes a negative zero-width remainder.
        return number
    if t in ("int", "enum", "member"):
        label = f'Parameter "{name}"' if name is not None else "Integer parameter"
        expected = "an integer" if t == "int" else "an enum value"
        if isinstance(value, str):
            choices = _member_choices(spec) if t in ("enum", "member") else (spec.get("choices") or {})
            key = value.split(".")[-1]  # "oscType.sine" -> "sine"
            if value in choices:
                raw_choice = choices[value]
                if raw_choice is None:
                    valid = ", ".join(choice for choice, item in choices.items() if item is not None)
                    raise ValueError(f'Parameter "{name}" must be one of {valid}')
                number = int(raw_choice)
            elif key in choices:
                raw_choice = choices[key]
                if raw_choice is None:
                    valid = ", ".join(choice for choice, item in choices.items() if item is not None)
                    raise ValueError(f'Parameter "{name}" must be one of {valid}')
                number = int(raw_choice)
            else:
                try:
                    parsed = float(value)
                except ValueError:
                    if choices:
                        valid = ", ".join(choice for choice, item in choices.items() if item is not None)
                        raise ValueError(f'Parameter "{name}" must be one of {valid}') from None
                    return 0  # CDN member with no inline choices: defaults are the 0th member
                if not math.isfinite(parsed):
                    raise TypeError(f"{label} must be {expected}")
                number = coerce_discrete_int(parsed, name=name) if t == "int" else int(parsed)
        else:
            if t == "int":
                number = coerce_discrete_int(value, name=name)
            else:
                # A member index truncates, so it carries the same finite-number
                # contract the int branch gets from coerce_discrete_int. Convert
                # once and truncate the validated double, never the raw value.
                number = int(_finite_member_number(value, label, expected))
        _check_param_range(spec, name, number)
        return number
    if t in ("bool", "boolean"):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if t == "string":
        label = f'Parameter "{name}"' if name is not None else "String parameter"
        if not isinstance(value, str):
            raise TypeError(f"{label} must be a string")
        choices = spec.get("choices")
        if isinstance(choices, dict) and choices:
            key = value.rsplit(".", 1)[-1] if "." in value else value
            if key in choices and isinstance(choices[key], str):
                return choices[key]
            valid_values = [item for item in choices.values() if isinstance(item, str)]
            if value in valid_values:
                return value
            valid_keys = [k for k, item in choices.items() if isinstance(item, str)]
            raise TypeError(f"{label} must be one of {', '.join(valid_keys)}")
        return value
    return value


class _DefaultTex(dict):
    """Texture map where an unbound sampler reads as a 1x1 black surface (WebGL
    zero-initializes unbound samplers)."""

    def __init__(self, default):
        super().__init__()
        self._default = default

    def __missing__(self, key):
        return self._default


_REMAP_BOUNDS_SLOT = 267


def _remap_uniform_data(u, width, height):
    """Pack synth/remap's std140 `data[275]` block from the bound uniforms —
    port of noisemaker-cpu renderer.js remapUniformData. At the default
    zoneCount=0 this yields the background color for every pixel."""

    def g(name, default):
        v = u.get(name)
        return default if v is None else v

    data = [np.zeros(4, dtype=F32) for _ in range(275)]
    bg = np.asarray(g("bgColor", [0, 0, 0]), dtype=F32)
    data[0] = np.array([bg[0], bg[1], bg[2], g("bgAlpha", 1)], dtype=F32)
    data[1] = np.array([g("zoneCount", 0), g("smoothEdge", 0.04), 0, g("time", 0)], dtype=F32)
    for zone in range(8):
        data[2 + zone] = np.array(
            [g(f"zone{zone}_count", 0), g(f"zone{zone}_active", 0), 0, g(f"zone{zone}_alpha", 1)], dtype=F32
        )
        for pair in range(32):
            data[10 + zone * 32 + pair] = np.asarray(g(f"zone{zone}_v{pair}", [0, 0, 0, 0]), dtype=F32)
        data[_REMAP_BOUNDS_SLOT + zone] = np.asarray(g(f"zone{zone}_bounds", [0, 0, 1, 1]), dtype=F32)
    data[266] = np.array([width, height, 0, 0], dtype=F32)
    return data


# Reactive (MIDI/audio) uniform defaults and mesh/external data-texture bindings.
# Port of noisemaker-cpu renderer.js bindExternalInputs (the reactive/mesh
# import): mirrors the upstream pipeline's global-uniform stage
# (updateGlobalUniforms) — the 128-float audio arrays and the MIDI clock counter
# are bound only for the effects whose kernels declare them, zero-initialized
# when no external state is supplied, and the packed note grid uploads as a
# 128x16 RGBA data texture. Mesh textures (`global_mesh0_*`) bind from
# `external_inputs["meshData"]` — the same packed RGBA arrays the upstream
# `uploadMeshData` path feeds.
_REACTIVE_EFFECT_IDS = frozenset({"synth/roll", "synth/scope", "synth/spectrum"})
_MESH_TEX_WIDTH = 256
_MESH_TEX_HEIGHT = 256


def _bind_external_inputs(effect_id, eff, uniforms, attachments, external_inputs):
    external_inputs = external_inputs or {}
    pass_input_names = set()
    for render_pass in eff.get("passes") or []:
        for resource_name in (render_pass.get("inputs") or {}).values():
            pass_input_names.add(resource_name)
    if effect_id in _REACTIVE_EFFECT_IDS:
        midi_state = external_inputs.get("midiState")
        audio_state = external_inputs.get("audioState")
        uniforms["midiClockCount"] = midi_state.clock_count if midi_state else 0
        # GLSL uniform arrays are zero-initialized when the upstream pipeline has
        # no external state; the CPU kernels index them unconditionally, so
        # always bind 128-float arrays (zeros when no audio state is supplied).
        uniforms["audioWaveform"] = (
            audio_state.waveform if audio_state else np.zeros(128, dtype=np.float32)
        )
        uniforms["audioSpectrum"] = (
            audio_state.spectrum if audio_state else np.zeros(128, dtype=np.float32)
        )
        if "midiNoteGrid" in pass_input_names:
            grid = midi_state.note_grid if midi_state else np.zeros(128 * 16 * 4, dtype=np.float32)
            attachments["midiNoteGrid"] = external_data_surface(grid, 128, 16)
    mesh_names = [name for name in pass_input_names if name.startswith("global_mesh0_")]
    if mesh_names:
        # With no meshData, bind the zero mesh the upstream pipeline samples
        # before an OBJ upload (noisemaker-for-cpu renderer.js emptyMeshData).
        mesh_data = external_inputs.get("meshData")
        if mesh_data is None:
            mesh_data = empty_mesh_data()
        tex_width = mesh_data.get("texWidth") or _MESH_TEX_WIDTH
        tex_height = mesh_data.get("texHeight") or _MESH_TEX_HEIGHT
        if "global_mesh0_positions" in mesh_names:
            attachments["global_mesh0_positions"] = external_data_surface(mesh_data["positionData"], tex_width, tex_height)
        if "global_mesh0_normals" in mesh_names:
            attachments["global_mesh0_normals"] = external_data_surface(mesh_data["normalData"], tex_width, tex_height)
        if "global_mesh0_uvs" in mesh_names:
            attachments["global_mesh0_uvs"] = external_data_surface(mesh_data["uvData"], tex_width, tex_height)


def _round_half_up(value) -> int:
    # JS Math.round: half away from zero, not Python banker's rounding
    # (round(0.5) == 0 in Python but 1 in JS). Dimension specs must resolve
    # identically to the -cpu engine.
    return math.floor(value + 0.5)


def _validate_extent(width, height) -> None:
    """Reject render extents that cannot describe a pixel grid.

    Zero, negative, boolean and non-finite (NaN/inf) extents would otherwise
    divide by zero while deriving the aspect ratio, or produce NaN uniforms.
    """
    if not isinstance(width, int) or isinstance(width, bool) or width <= 0:
        raise ValueError("width must be a positive integer")
    if not isinstance(height, int) or isinstance(height, bool) or height <= 0:
        raise ValueError("height must be a positive integer")


def _size_component(spec, params, full_size, resources=None, axis="width"):
    if spec is None or (
        isinstance(spec, str) and spec in {"input", "screen", "auto", "resolution", "100%"}
    ):
        return full_size
    if isinstance(spec, (int, float)):
        return _positive_extent(spec, axis, f"{axis} {spec!r}", round_half=True)
    if isinstance(spec, str) and spec.endswith("%"):
        return _positive_extent(
            full_size * float(spec[:-1]) / 100, axis, f"{axis} {spec!r}", round_half=True
        )
    if isinstance(spec, dict):
        input_override = spec.get("inputOverride")
        if input_override and resources and resources.get(input_override) is not None:
            surface = resources[input_override]
            return surface.width if axis == "width" else surface.height
        if "param" in spec:
            # Mirrors noisemaker-for-cpu textureDimension's `{ param }` form:
            # multiply/power transforms apply to the param value (or its
            # paramDefault/default fallback, which bottoms out at 64); when a
            # transform is present and the param is absent, an explicit
            # `default` is used verbatim instead of the transformed value.
            has_transform = "power" in spec or "multiply" in spec
            param_default = spec.get("paramDefault", spec.get("default", 64))
            value = params.get(spec["param"], param_default)
            try:
                if "multiply" in spec:
                    value *= spec["multiply"]
                if "power" in spec:
                    # Volume atlases stack volumeSize slices: width is the slice
                    # edge, height its square. Exponentiating the raw value
                    # squared away the sign of a negative size (`(-3) ** 2 == 9`)
                    # while the width axis clamped to 1, so the atlas came out
                    # 1x9 and contradicted the `height == width ** 2` invariant
                    # `_inherit_volume_size` enforces on the way back in. Clamp
                    # the base first so a clamped size stays cubic.
                    value = (
                        _positive_extent(
                            value, axis, f"{axis} from param '{spec['param']}'", round_half=True
                        )
                        ** spec["power"]
                    )
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f"{axis} dimension from param '{spec['param']}' is not a finite number"
                ) from exc
            if has_transform and spec["param"] not in params and "default" in spec:
                value = spec["default"]
            return _positive_extent(
                value, axis, f"{axis} from param '{spec['param']}'", round_half=True
            )
        if "screenDivide" in spec:
            divisor = float(params.get(spec["screenDivide"], spec.get("default", 1)))
            if not math.isfinite(divisor) or divisor <= 0:
                raise ValueError(f"{axis} screenDivide divisor must be a finite positive number")
            return max(1, math.ceil(full_size / max(1.0, divisor)))
        if "scale" in spec:
            try:
                computed = math.floor(full_size * float(spec["scale"]))
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"{axis} scale must resolve to a finite number") from exc
            clamp = spec.get("clamp")
            if clamp:
                if "min" in clamp:
                    computed = max(clamp["min"], computed)
                if "max" in clamp:
                    computed = min(clamp["max"], computed)
            return _positive_extent(computed, axis, f"{axis} scale {spec['scale']!r}")
    return full_size


def _positive_extent(value, axis, description, *, round_half=False):
    """Clamp a resolved dimension to >= 1, refusing NaN/inf and non-numbers
    rather than letting int() raise a bare ValueError/OverflowError (or emit a
    NaN/extreme size)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{description} must be a finite number, received {value!r}")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{description} must be a finite number, received {value!r}")
    return max(1, _round_half_up(value) if round_half else int(value))


def _texture_dimensions(texture_spec, params, width, height, resources=None):
    texture_spec = texture_spec or {}
    # `w`/`h` are aliases of `width`/`height` (noisemaker-for-cpu canonicalDestination).
    return (
        _size_component(texture_spec.get("w", texture_spec.get("width")), params, width, resources, "width"),
        _size_component(texture_spec.get("h", texture_spec.get("height")), params, height, resources, "height"),
    )


def _particle_state_dimensions(params):
    size = params.get("stateSize", _PARTICLE_STATE_FALLBACK_SIZE)
    if isinstance(size, bool) or not isinstance(size, (int, float)):
        raise ValueError(f"stateSize must be a finite number, received {size!r}")
    if isinstance(size, float) and not math.isfinite(size):
        raise ValueError(f"stateSize must be a finite number, received {size!r}")
    return max(1, int(size)), max(1, int(size))


def _declares_inherited_state_size_textures(effect):
    # The particle emitter owns global_xyz and its own stateSize. Downstream
    # particle effects always inherit `stateSize` from the group owner (2.x
    # omits redundant `inherit: true`, while 1.x definitions may set it
    # explicitly).
    textures = effect.get("textures") or {}
    if "global_xyz" in textures:
        return False
    for texture in textures.values():
        for spec in (texture.get("width"), texture.get("height")):
            if isinstance(spec, dict) and spec.get("param") == "stateSize":
                return True
    return False


def _texture_format(effect, name):
    declared = (effect.get("textures") or {}).get(name, {})
    if "format" in declared:
        return declared["format"]
    if is_particle_state_name(name):
        return _PARTICLE_STATE_FORMATS.get(name, "rgba16f")
    return "rgba16f"


def _pass_enabled(render_pass, uniforms):
    conditions = render_pass.get("conditions") or {}
    for condition in conditions.get("runIf", []):
        if uniforms.get(condition["uniform"]) != condition.get("equals"):
            return False
    for condition in conditions.get("skipIf", []):
        if uniforms.get(condition["uniform"]) == condition.get("equals"):
            return False
    return True


def _repeat_count(render_pass, uniforms):
    repeat = render_pass.get("repeat", 1)
    if isinstance(repeat, str):
        repeat = uniforms.get(repeat, 1)
    return max(0, int(repeat))


def _canonical_uniforms(width, height, time, seed, effect_uniforms, frame=0, delta_time=0, view_globals=None):
    """Match noisemaker-cpu src/csl/glsl-kernel.js createCanonicalBindings."""
    _validate_extent(width, height)
    res = np.array([float(width), float(height)], dtype=F32)
    # createCanonicalBindings computes the aspect and its reciprocal from
    # completeResolution (fullResolution ?? resolution) — the render's own
    # dimensions, not a pass destination's. Upstream's Pipeline computes these
    # scalar reciprocals on the CPU and uploads them as uniforms instead of
    # dividing in-shader (relaxed-math backends lower a division to an
    # approximate reciprocal multiply), so the transpiled kernels read them as
    # plain bindings built the same way: the reciprocal uses the unrounded
    # double quotient, each value rounds once.
    aspect_value = float(width) / float(height)
    aspect = f32(aspect_value)
    resolved_view = (
        normalize_view_bindings(view_globals)
        if view_globals is not None
        else default_view_bindings(width, height)
    )
    u = {
        "renderScale": f32(1.0),
        "speed": 0,
        "seed": f32(seed),
        "centerLoX": 0,
        "centerLoY": 0,
        "size": np.zeros(4, dtype=F32),
        "motion": np.zeros(4, dtype=F32),
    }
    u.update(effect_uniforms)  # effect params override base defaults
    u.update(
        {  # canonical values always win
            "resolution": res,
            "fullResolution": res,
            "tileOffset": np.zeros(2, dtype=F32),
            "aspectRatio": aspect,
            "aspect": aspect,
            "aspectInv": f32(1.0 / aspect_value),
            "invFullResolution": np.array(
                [f32(1.0 / float(width)), f32(1.0 / float(height))], dtype=F32
            ),
            "time": f32(time),
            "globalTime": f32(time),
            "frame": int(frame),
            "deltaTime": f32(delta_time),
        }
    )
    u.update(resolved_view)
    return u


def _render_effect_once(
    effect_id,
    params=None,
    inputs=None,
    width=256,
    height=256,
    seed=1,
    time=0.0,
    *,
    attachments=None,
    previous_output=None,
    frame=0,
    delta_time=0,
    external_inputs=None,
    validate_implicit_seed=True,
    view_globals=None,
) -> Surface:
    params = params or {}
    inputs = inputs or {}
    eff = _meta()["effects"][effect_id]
    domain = eff.get("domain", "image")
    # `osc()` automation values resolve to concrete numbers against this render's
    # normalized time (renderer.js effectParams); raw_params keeps the pre-resolution
    # view so coercion knows which params bypass the declared-range check.
    raw_params = params
    params = _resolve_effect_automation(eff, raw_params, time)
    input_bundle = {
        "image": inputs.get("inputTex"),
        "volume": inputs.get("inputTex3d"),
        "geometry": inputs.get("inputGeo"),
        "volumeSize": inputs.get("inputTex3d").width if inputs.get("inputTex3d") is not None else None,
    }
    input_was_bundle = input_bundle["volume"] is not None or input_bundle["geometry"] is not None

    effect_uniforms = {}
    param_values = {}
    surface_params = {}  # sampler-name -> provided Surface (or None)
    surface_param_sources = {}  # param-name or sampler-name -> provided Surface (or None)
    for pname, spec in eff["params"].items():
        if spec.get("type") == "surface":
            sampler = spec.get("uniform") or spec.get("texture") or pname
            surf = inputs.get(sampler) or inputs.get(pname)
            surface_params[sampler] = surf
            surface_param_sources[pname] = surf
            surface_param_sources[sampler] = surf
            # colorModeUniform (e.g. mashup's layerN_active): 1 when the surface
            # is wired, 0 when unbound, so the kernel can fall back per band.
            if spec.get("colorModeUniform"):
                effect_uniforms[spec["colorModeUniform"]] = 1 if surf is not None else 0
            continue
        if pname == "seed" and "seed" not in params:
            # Match noisemaker-cpu bin/noisemaker-cpu.js `effect` command: an
            # effect's own `seed` param shares the GLSL uniform name with the
            # canonical render seed. When the caller doesn't explicitly set the
            # param, the CLI threads the render `seed` into it instead of
            # falling back to the param's own (possibly different) metadata
            # default, so `seed=` actually changes the generator's look.
            # The CLI/effect-command path validates the threaded seed against
            # the declared range; the DSL's implicit threading (validate_implicit_seed
            # False) matches runtime/renderer.js, which spreads the render seed
            # into step params without a range check.
            val = _coerce(spec, seed, pname if validate_implicit_seed else None)
        else:
            val = _coerce(
                spec,
                params.get(pname),
                None if _is_automation_value(raw_params.get(pname)) else pname,
            )
        param_values[pname] = val
        if spec.get("uniform") is not None:
            effect_uniforms[spec["uniform"]] = val
        if spec.get("define") is not None:
            effect_uniforms[spec["define"]] = val

    # classicNoisedeck palette presets: a `palette`-type param > 0 selects
    # cosine-palette coefficients from the shared table, overriding the
    # paletteAmp/Freq/Offset/Phase/Mode uniforms (reference renderer.js).
    if eff.get("namespace") == "classicNoisedeck":
        pal = next(
            (pn for pn, sp in eff["params"].items() if isinstance(sp, dict) and sp.get("type") == "palette"), None
        )
        if pal is not None:
            idx = _coerce(eff["params"][pal], params.get(pal), pal)
            if isinstance(idx, int) and 0 < idx <= len(PALETTE_DATA):
                e = PALETTE_DATA[idx - 1]
                effect_uniforms["paletteAmp"] = np.array(e[0:3], dtype=F32)
                effect_uniforms["paletteFreq"] = np.array(e[4:7], dtype=F32)
                effect_uniforms["paletteOffset"] = np.array(e[8:11], dtype=F32)
                effect_uniforms["palettePhase"] = np.array(e[12:15], dtype=F32)
                effect_uniforms["paletteMode"] = 3 if e[3] == 0 else int(e[3])

    uniforms = _canonical_uniforms(
        width, height, time, seed, effect_uniforms, frame=frame, delta_time=delta_time, view_globals=view_globals
    )
    # synth/remap's std140 `data` block is packed from the bound uniforms.
    if effect_id == "synth/remap":
        uniforms["data"] = _remap_uniform_data(uniforms, width, height)
    blank = Surface(1, 1)

    rt = Runtime()
    result = None
    output_result = None
    if attachments is None:
        attachments = {}

    for pname, spec in eff["params"].items():
        param_type = spec.get("type")
        if param_type not in {"volume", "geometry"}:
            continue
        typed_input = input_bundle["volume" if param_type == "volume" else "geometry"]
        if typed_input is not None:
            attachments[pname] = typed_input
            continue
        output_name = eff.get("outputTex3d" if param_type == "volume" else "outputGeo")
        output_spec = (eff.get("textures") or {}).get(output_name)
        if output_spec is None:
            raise ValueError(f'{effect_id} parameter "{pname}" requires a {param_type} input')
        typed_width, typed_height = _texture_dimensions(
            output_spec,
            param_values,
            width,
            height,
            {**inputs, **attachments},
        )
        attachments[pname] = Surface(typed_width, typed_height)

    # One-shot CPU-generated textures declared but not produced by any pass
    # (fibers/scratches/strayHair overlayTex): generate and bind before the loop.
    if effect_id in OVERLAY_EFFECTS:
        produced = {an for pp in eff["passes"] for an in (pp.get("outputs") or {}).values()}
        for tname in eff.get("textures", {}):
            if tname == "overlayTex" and tname not in produced and tname not in surface_params:
                gen = {}
                for pn in ("seed", "density"):
                    if pn in eff["params"]:
                        gp = eff["params"][pn]
                        gen[pn] = (
                            _coerce(gp, seed, pn if validate_implicit_seed else None)
                            if pn == "seed" and "seed" not in params
                            else _coerce(
                                gp,
                                params.get(pn),
                                None if _is_automation_value(raw_params.get(pn)) else pn,
                            )
                        )
                attachments[tname] = render_worm_overlay(effect_id, width, height, gen)

    for texture_name, texture_spec in (eff.get("textures") or {}).items():
        if texture_name not in attachments:
            texture_width, texture_height = _texture_dimensions(
                texture_spec,
                param_values,
                width,
                height,
                {**inputs, **attachments},
            )
            attachments[texture_name] = Surface(texture_width, texture_height)

    # Texture filtering must match the JS oracle: it sets filter='linear' ONLY on
    # the declared external texture (renderer.js buildBindings); every pooled
    # surface (inputTex, heightMap, mixer surface params) has no filter set, so
    # `surface.filter === 'linear'` is false and the JS sampler uses NEAREST. The
    # difference is invisible at texel-center (identity) sampling but decisive for
    # warp/displacement/refraction effects that sample at fractional coordinates.
    external_tex = eff.get("externalTexture")
    if external_tex and inputs.get(external_tex) is None:
        raise ValueError(f'{effect_id} requires external texture "{external_tex}"')

    # Reactive uniform defaults and mesh/note-grid data-texture bindings (see
    # _bind_external_inputs). Bound like the JS buildBindings externalInputs stage,
    # after canonical resources initialize and before any pass runs.
    _bind_external_inputs(effect_id, eff, uniforms, attachments, external_inputs)

    for p in eff["passes"]:
        # Pass-level uniform aliases: the definition may expose a param under one
        # name (e.g. `color`) while this pass's GLSL declares another (`splatColor`).
        pass_uniforms = dict(uniforms)
        for glsl_name, param_name in (p.get("uniforms") or {}).items():
            if not isinstance(param_name, str):
                # A literal pass-level uniform override (e.g. depthMerge's per-clone
                # `runLength`, pointsBillboardRender deposit's `blurLayer`) -- not a
                # reference to another param name, use the value as-is.
                pass_uniforms[glsl_name] = param_name
            elif param_name in effect_uniforms:
                pass_uniforms[glsl_name] = effect_uniforms[param_name]
            elif param_name in uniforms:
                pass_uniforms[glsl_name] = uniforms[param_name]
        # Pass-level defines (e.g. VIEW_MODE/BLEND_MODE/BLUR_LAYER on a
        # `.flatMap()`-cloned pass): bind this clone's literal value as if it
        # were an ordinary uniform, matching how build.py's runtime_defines
        # lowered the identifier to a `uniform int NAME` runtime branch.
        pass_uniforms.update(p.get("defines") or {})
        _with_rotation_radians(effect_id, pass_uniforms)
        if not _pass_enabled(p, pass_uniforms):
            continue
        for _ in range(_repeat_count(p, pass_uniforms)):
            textures = _DefaultTex(blank)
            for sampler, surf in surface_params.items():
                if surf is not None:
                    surf.filter = "linear" if sampler == external_tex else "nearest"
                    textures[sampler] = surf
            for sampler_name, source in (p.get("inputs") or {}).items():
                if source in {"selfTex", "feedback"}:
                    surf = previous_output
                elif source == "inputTex" and inputs.get("inputTex") is not None:
                    surf = inputs["inputTex"]
                elif source in surface_param_sources:
                    surf = surface_param_sources[source]
                else:
                    surf = attachments.get(source) or inputs.get(source) or inputs.get(sampler_name)
                if surf is None and is_particle_state_name(source):
                    particle_width, particle_height = _particle_state_dimensions(param_values)
                    surf = Surface(particle_width, particle_height)
                    attachments[source] = surf
                if surf is not None:
                    surf.filter = "linear" if sampler_name == external_tex else "nearest"
                    textures[sampler_name] = surf

            outputs = p.get("outputs") or {}
            out_names = list(outputs.values())
            texture_spec = (eff.get("textures") or {}).get(out_names[0], {}) if out_names else {}
            dimension_spec = p.get("viewport") or texture_spec
            prior_output = attachments.get(out_names[0]) if out_names else None
            if prior_output is not None and out_names[0] not in (eff.get("textures") or {}):
                pass_width, pass_height = prior_output.width, prior_output.height
            elif out_names and is_particle_state_name(out_names[0]) and out_names[0] not in (eff.get("textures") or {}):
                pass_width, pass_height = _particle_state_dimensions(param_values)
            else:
                pass_width, pass_height = _texture_dimensions(
                    dimension_spec,
                    param_values,
                    width,
                    height,
                    {**inputs, **attachments},
                )
            # MRT shader uniforms use the canvas resolution; pixel contexts
            # retain the destination resolution. Single-output uniforms also
            # use the destination resolution, as in the CPU authority.
            resolution_width, resolution_height = (width, height) if len(out_names) > 1 else (pass_width, pass_height)
            pass_resolution = np.array([float(resolution_width), float(resolution_height)], dtype=F32)
            pass_uniforms.update({"resolution": pass_resolution})
            mesh_op = get_mesh_op(effect_id, p["program"]) if p.get("drawMode") == "triangles" else None
            draw_op = mesh_op or (get_draw_op(effect_id, p["program"]) if p.get("drawMode") else None)
            produced = []
            if mesh_op is not None:
                destination = Surface(pass_width, pass_height)
                prior = attachments.get(out_names[0]) if out_names else None
                if prior is not None and prior.data.shape == destination.data.shape:
                    destination.data[:] = prior.data
                mesh_op(textures, destination, pass_uniforms, p, external_inputs=external_inputs)
                produced = [destination]
            elif draw_op is not None:
                destination = Surface(pass_width, pass_height)
                prior = attachments.get(out_names[0]) if out_names else None
                if prior is not None and prior.data.shape == destination.data.shape:
                    destination.data[:] = prior.data
                # The adapter sees the attachment's declared format like the
                # sibling's destination.format (set at surface creation).
                destination.format = _texture_format(eff, out_names[0]) if out_names else "rgba16f"
                draw_op(textures, destination, pass_uniforms, p)
                produced = [destination]
            else:
                ctx = Ctx(
                    rt,
                    uniforms=pass_uniforms,
                    textures=textures,
                    resolution=np.array([float(pass_width), float(pass_height)], dtype=F32),
                    time=time,
                    seed=seed,
                )
                kernel = _kernel_for(p["key"])
                adapter = get_adapter(effect_id, p["program"])
                if adapter is not None:
                    kernel = adapter(rt, kernel)
                if len(out_names) > 1:
                    produced = run_pass_mrt(kernel, ctx, pass_width, pass_height)
                else:
                    runner = run_pass_deriv if getattr(kernel, "uses_derivatives", False) else run_pass
                    produced = [runner(kernel, ctx, pass_width, pass_height)]
            for attach_name, surface in zip(out_names, produced, strict=True):
                quantize_texture(surface, _texture_format(eff, attach_name))
                attachments[attach_name] = surface
                if attach_name == "outputTex":
                    output_result = surface
            if produced:
                result = produced[0]
    is_volume_domain = domain in {"volume-generator", "volume-filter", "volume-renderer"}
    image = (
        _bundle_output(eff.get("outputTex"), input_bundle["image"], attachments)
        if eff.get("outputTex")
        else (attachments.get("outputTex") or (input_bundle["image"] if is_volume_domain else result))
    )
    volume = _bundle_output(eff.get("outputTex3d"), input_bundle["volume"], attachments)
    geometry = _bundle_output(eff.get("outputGeo"), input_bundle["geometry"], attachments)
    volume_size = (
        param_values.get("volumeSize", volume.width if volume is not None else None)
        if domain == "volume-generator"
        else (
            input_bundle["volumeSize"]
            or param_values.get("volumeSize")
            or (volume.width if volume is not None else None)
        )
    )
    if is_volume_domain and volume is None and domain != "volume-renderer":
        raise ValueError(f"{effect_id} did not produce outputTex3d")
    if volume is not None and domain in {"volume-generator", "volume-filter"}:
        # Allocate exactly what textureDimension does: both atlas axes clamp to
        # a positive extent (`_positive_extent`), so a volumeSize below 1 still
        # yields a 1x1 atlas. Comparing against the raw parameter instead raised
        # a bogus internal "expected 0x0, received 1x1" mismatch for volumeSize
        # 0 or -1, i.e. the invariant disagreed with the atlas it describes.
        # The clamped slice edge is also the base of the stacked height axis, so
        # a non-positive size stays cubic (1x1) instead of clamping one axis and
        # squaring the other into 1x9.
        slice_edge = max(1, int(volume_size))
        expected_width = slice_edge
        expected_height = slice_edge**2
        if volume.width != expected_width or volume.height != expected_height:
            raise ValueError(
                f"{effect_id} volume atlas expected {expected_width}x{expected_height}, "
                f"received {volume.width}x{volume.height}"
            )
    if image is None and domain not in {"volume-generator", "volume-filter"}:
        raise ValueError(f"{effect_id} did not produce outputTex")
    if input_was_bundle or is_volume_domain:
        return {"image": image, "volume": volume, "geometry": geometry, "volumeSize": volume_size}
    return output_result if output_result is not None else image


def render_effect(
    effect_id, params=None, inputs=None, width=256, height=256, seed=1, time=0.0, external_inputs=None,
    *, validate_implicit_seed=True, view_globals=None,
):
    params = params or {}
    inputs = inputs or {}
    _validate_extent(width, height)
    effect = _meta()["effects"][effect_id]
    input_bundle = {
        "image": inputs.get("inputTex"),
        "volume": inputs.get("inputTex3d"),
        "geometry": inputs.get("inputGeo"),
        "volumeSize": inputs.get("inputTex3d").width if inputs.get("inputTex3d") is not None else None,
    }
    params = _inherit_volume_size(effect, params, input_bundle)
    if not effect.get("iterated"):
        return _render_effect_once(
            effect_id, params, inputs, width, height, seed, time, external_inputs=external_inputs,
            validate_implicit_seed=validate_implicit_seed, view_globals=view_globals,
        )

    # Pass-repeat rule (see _run_iterated_group): when any pass of the definition
    # carries a `repeat`, the iteration loop is inert above 0 and the per-frame
    # multiplier is the pass repeat resolved from its uniform.
    # JS derives the group's iteration count (and the zero-iteration sizing below)
    # from the init-time effectParams resolution at the render's normalized time;
    # per-iteration re-resolution happens inside _render_effect_once against each
    # tick's own rewound time.
    init_params = _resolve_effect_automation(effect, params, time)
    iteration_spec = effect["params"]["iterationCount"]
    iteration_count = _coerce(
        iteration_spec,
        init_params.get("iterationCount"),
        None if _is_automation_value(params.get("iterationCount")) else "iterationCount",
    )
    if _oracle_pass_repeat_clamp() and any(p.get("repeat") for p in effect.get("passes", [])):
        iteration_count = min(iteration_count, 1)
    if iteration_count <= 0:
        if input_bundle["volume"] is not None or input_bundle["geometry"] is not None:
            return {
                "image": input_bundle["image"].clone() if input_bundle["image"] is not None else None,
                "volume": input_bundle["volume"].clone() if input_bundle["volume"] is not None else None,
                "geometry": input_bundle["geometry"].clone() if input_bundle["geometry"] is not None else None,
                "volumeSize": input_bundle["volumeSize"],
            }
        source = input_bundle["image"]
        if source is not None:
            return source.clone()
        if effect.get("domain") == "volume-generator":
            param_values = {
                name: _coerce(
                    spec,
                    init_params.get(name),
                    None if _is_automation_value(params.get(name)) else name,
                )
                for name, spec in effect["params"].items()
            }
            output_name = effect.get("outputTex3d")
            output_spec = (effect.get("textures") or {}).get(output_name, {})
            volume_width, volume_height = _texture_dimensions(output_spec, param_values, width, height)
            geometry = None
            geometry_name = effect.get("outputGeo")
            if geometry_name and geometry_name != "inputGeo":
                geometry_spec = (effect.get("textures") or {}).get(geometry_name, {})
                geometry_width, geometry_height = _texture_dimensions(geometry_spec, param_values, width, height)
                geometry = Surface(geometry_width, geometry_height)
            return {
                "image": None,
                "volume": Surface(volume_width, volume_height),
                "geometry": geometry,
                "volumeSize": param_values.get("volumeSize", volume_width),
            }
        return Surface(width, height)
    attachments = {}
    previous_output = None
    result = None
    legacy_1x = _legacy_1x.current_edition() is not None
    for tick in iteration_schedule(time, iteration_count, legacy_1x=legacy_1x):
        result = _render_effect_once(
            effect_id,
            params,
            inputs,
            width,
            height,
            seed,
            tick["time"],
            attachments=attachments,
            previous_output=previous_output,
            frame=tick["frame"],
            delta_time=tick["delta_time"],
            validate_implicit_seed=validate_implicit_seed,
            view_globals=view_globals,
        )
        previous_output = _chain_bundle(result)["image"]
    return result


def _resolve_surface_marker(marker, current, surfaces):
    """Turn a compiled surface binding into a Surface (or None for unbound)."""
    if marker is None:
        # An explicitly unbound binding names no surface; nothing to bind.
        return None
    if marker == "@current":
        return _chain_bundle(current)["image"]
    if isinstance(marker, str):
        # A hand-built or 1.x-shaped step names the surface directly. Unpacking
        # a bare name as a tuple would misread a two-character name ("o7" ->
        # "o", "7") and resolve the wrong surface, so keep the name whole.
        name = marker
    else:
        _, name = marker
    surf = surfaces.get(name)
    if surf is None:
        raise ValueError(f"Surface {name} has not been written")
    return surf


def _resolve_external_texture(step, external_tex, external_textures):
    """Resolve an effect's declared externalTexture in oracle precedence order:
    mediaTextureId, <stateKey>_<externalTexture>, <externalTexture>_step_<stepIndex>,
    then the bare <externalTexture>."""
    ext_map = external_textures or {}
    if isinstance(step, dict):
        media_id = step.get("mediaTextureId")
        if isinstance(media_id, str) and media_id and ext_map.get(media_id) is not None:
            return ext_map[media_id]
        state_key = step.get("stateKey") or step.get("state_key")
        if isinstance(state_key, str) and state_key:
            keyed = f"{state_key}_{external_tex}"
            if ext_map.get(keyed) is not None:
                return ext_map[keyed]
        step_index = step.get("stepIndex") if "stepIndex" in step else step.get("step_index")
        if isinstance(step_index, int) and not isinstance(step_index, bool):
            positional = f"{external_tex}_step_{step_index}"
            if ext_map.get(positional) is not None:
                return ext_map[positional]
    if ext_map.get(external_tex) is not None:
        return ext_map[external_tex]
    return None


def _effect_step_inputs(step, current, surfaces, external_textures, particle_surfaces=None, effect=None):
    # Mirror the JS renderer's per-step binding: the chain's current image is the
    # effect's inputTex; each surface param is bound by param name (the path
    # render_effect resolves), and external textures resolve in oracle lookup
    # order when the effect declares externalTexture. Explicit surface args and
    # inputTex-defaults win over them.
    inputs = dict(external_textures or {})
    if effect is not None:
        external_tex = effect.get("externalTexture")
        if external_tex:
            resolved = _resolve_external_texture(step, external_tex, external_textures)
            if resolved is not None:
                inputs[external_tex] = resolved
            else:
                inputs.pop(external_tex, None)
    bundle = _chain_bundle(current)
    # An inline starter (2.x) opens a new chain segment: it authors its own
    # image and releases the inherited volume/geometry, so the stale 3D inputs
    # from before the starter never reach its effect or its output bundle.
    starts_fresh = effect is not None and step.get("inline_starter") is True
    if bundle["image"] is not None:
        inputs["inputTex"] = bundle["image"]
    if not starts_fresh:
        if bundle["volume"] is not None:
            inputs["inputTex3d"] = bundle["volume"]
        if bundle["geometry"] is not None:
            inputs["inputGeo"] = bundle["geometry"]
    for pname, marker in (step.get("surfaces") or {}).items():
        surf = _resolve_surface_marker(marker, current, surfaces)
        if surf is not None:
            inputs[pname] = surf
    if particle_surfaces and effect is not None:
        explicit = set(step.get("explicit_params") or ())
        params_def = effect.get("params") or {}
        for pname in ("heightTex", "diffuseTex"):
            if pname in explicit:
                continue
            pspec = params_def.get(pname)
            if isinstance(pspec, dict) and pspec.get("type") == "surface" and pname in particle_surfaces:
                inputs[pname] = particle_surfaces[pname]
    return inputs


def _run_effect_step(
    step, current, surfaces, external_textures, width, height, seed, time, external_inputs=None, view_globals=None
):
    effect = _meta()["effects"][step["effect_id"]]
    inputs = _effect_step_inputs(step, current, surfaces, external_textures, effect=effect)
    params = _inherit_volume_size(effect, step["params"], _chain_bundle(current))
    # The DSL's implicit render-seed threading is unvalidated, matching
    # runtime/renderer.js (explicit DSL assignments still go through the range
    # check inside render_effect).
    return render_effect(
        step["effect_id"], params, inputs, width=width, height=height, seed=seed, time=time,
        external_inputs=external_inputs, validate_implicit_seed=False, view_globals=view_globals,
    )


def _run_iterated_group(
    group,
    current,
    surfaces,
    external_textures,
    effects,
    width,
    height,
    seed,
    time,
    external_inputs=None,
    chain_attachments=None,
    view_globals=None,
):
    # The group's iteration count comes from its owner step (the authority picks
    # the first `iterated` definition in the group; a joined non-iterated step
    # only owns a group alone — the flow3d/noise3d pairing — where the rule falls
    # back to group.steps[0]).
    first_step = next(
        (step for step in group["steps"] if effects[step["effect_id"]].get("iterated")),
        group["steps"][0],
    )
    first_effect = effects[first_step["effect_id"]]
    # Upstream (shaders/src/runtime/pipeline.js render()) executes each pass exactly
    # resolveRepeatCount(pass) times per frame — there is no group-level multiplier.
    # For effects whose passes carry a `repeat` (synth/reactionDiffusion,
    # synth/navierStokes, synth3d/reactionDiffusion3d) the pass repeat IS the
    # per-frame iteration count, so the group loop must not multiply it again; the
    # documented iterationCount:0 bypass (zero passes run) is still honored. All
    # other iterated effects keep the established `iterationCount` group loop
    # (filter/temporalAberration requires N=60).
    # JS derives the group's iteration count and owner stateSize from the owner
    # step's init-time effectParams resolution (render-level time); per-iteration
    # re-resolution happens inside _render_effect_once against each tick's time.
    first_init_params = _resolve_effect_automation(first_effect, first_step["params"], time)
    iteration_spec = first_effect["params"]["iterationCount"]
    iteration_count = _coerce(
        iteration_spec,
        first_init_params.get("iterationCount"),
        None if _is_automation_value(first_step["params"].get("iterationCount")) else "iterationCount",
    )
    if _oracle_pass_repeat_clamp() and any(p.get("repeat") for p in first_effect.get("passes", [])):
        iteration_count = min(iteration_count, 1)
    if iteration_count <= 0:
        if _is_chain_bundle(current):
            return {
                "image": current["image"].clone() if current["image"] is not None else None,
                "volume": current["volume"].clone() if current["volume"] is not None else None,
                "geometry": current["geometry"].clone() if current["geometry"] is not None else None,
                "volumeSize": current["volumeSize"],
            }
        if current is None and first_effect.get("domain") == "volume-generator":
            return render_effect(
                first_step["effect_id"],
                first_step["params"],
                width=width,
                height=height,
                seed=seed,
                time=time,
                external_inputs=external_inputs,
            )
        return current.clone() if current is not None else Surface(width, height)

    state_size = None
    if "stateSize" in first_effect["params"]:
        state_size = _coerce(
            first_effect["params"]["stateSize"],
            first_init_params.get("stateSize"),
            None if _is_automation_value(first_step["params"].get("stateSize")) else "stateSize",
        )

    group_input = current
    group_attachments = {}
    # The loop accumulator is a chain-scoped global shared by different effects,
    # so a second loop region in the same chain continues the first region's
    # feedback surface instead of a zeroed one. An inherited surface of the
    # wrong size (cannot arise in one chain's image stream, but guarded) is
    # dropped and re-created.
    if group.get("loop") and chain_attachments is not None:
        inherited = chain_attachments.pop("global_accum", None)
        if inherited is not None:
            input_image = _chain_bundle(group_input)["image"] if group_input is not None else None
            if input_image is not None and (inherited.width != input_image.width or inherited.height != input_image.height):
                inherited = None
            else:
                group_attachments["global_accum"] = inherited
    legacy_1x = _legacy_1x.current_edition() is not None
    step_attachments = [{} for _ in group["steps"]]
    previous_outputs = [None] * len(group["steps"])
    for tick in iteration_schedule(time, iteration_count, legacy_1x=legacy_1x):
        iteration_current = group_input
        particle_surfaces = {}
        for index, step in enumerate(group["steps"]):
            effect = effects[step["effect_id"]]
            params = _inherit_volume_size(effect, dict(step["params"]), _chain_bundle(iteration_current))
            # A joining step sizes its state textures from the group's shared
            # stateSize: its own `stateSize` param is overridden to the owner's
            # value, and a behavior whose textures read the scope's stateSize
            # through `inherit: true` (a base-color memory) sizes from the owner
            # too — or from the shared particle fallback when no owner supplies
            # one and the step declares no `stateSize` param of its own.
            declares_inherited = _declares_inherited_state_size_textures(effect)
            if state_size is not None and ("stateSize" in effect["params"] or declares_inherited):
                params["stateSize"] = state_size
            elif state_size is None and declares_inherited and "stateSize" not in effect["params"]:
                params["stateSize"] = _PARTICLE_STATE_FALLBACK_SIZE
            is_particle_emitter = "global_xyz" in (effect.get("textures") or {})
            inputs = _effect_step_inputs(
                step,
                iteration_current,
                surfaces,
                external_textures,
                particle_surfaces=None if is_particle_emitter else particle_surfaces,
                effect=effect,
            )
            if is_particle_emitter:
                particle_surfaces = {}
                params_def = effect.get("params") or {}
                for pname in ("heightTex", "diffuseTex"):
                    pspec = params_def.get(pname)
                    if isinstance(pspec, dict) and pspec.get("type") == "surface" and inputs.get(pname) is not None:
                        particle_surfaces[pname] = inputs[pname]
            shared_inputs = {
                name: surface
                for name, surface in group_attachments.items()
                if is_shared_global_texture(effect, name, legacy_1x=legacy_1x)
            }
            attachments = {**step_attachments[index], **shared_inputs}
            iteration_current = _render_effect_once(
                step["effect_id"],
                params,
                inputs,
                width,
                height,
                seed,
                tick["time"],
                attachments=attachments,
                previous_output=previous_outputs[index],
                frame=tick["frame"],
                delta_time=tick["delta_time"],
                validate_implicit_seed=False,
                view_globals=view_globals,
            )
            step_attachments[index] = {
                name: surface
                for name, surface in attachments.items()
                if not is_shared_global_texture(effect, name, legacy_1x=legacy_1x)
            }
            group_attachments.update(
                {
                    name: surface
                    for name, surface in attachments.items()
                    if is_shared_global_texture(effect, name, legacy_1x=legacy_1x)
                }
            )
            previous_outputs[index] = _chain_bundle(iteration_current)["image"]
        current = iteration_current
    # The accumulator is chain-scoped: hand it to the chain's next loop region
    # instead of dropping it with the group's other scratch state.
    if chain_attachments is not None:
        accum = group_attachments.pop("global_accum", None)
        if accum is not None:
            chain_attachments["global_accum"] = accum
    return current


def render_dsl(
    source,
    width=512,
    height=512,
    seed=1,
    time=0.0,
    external_textures=None,
    seed_surfaces=None,
    external_inputs=None,
    *,
    legacy_shaders_provider=_legacy_1x._DEFAULT,
) -> Surface:
    """Render a Polymorphic DSL program on the CPU — the Python counterpart of
    noisemaker-cpu's CpuRenderer.render(). Compiles the program to a plan, then
    threads each chain's `current` surface through read/write/effect steps over a
    named-surface map (o0..o7). Stateful and particle chains execute as iteration
    groups so their attachments persist across frames and joining effects."""
    from .dsl.parser import parse_dsl

    _validate_extent(width, height)
    if isinstance(source, str) and "shaders" in source:
        try:
            ast = parse_dsl(source)
        except Exception:
            ast = None
        shaders = ast.get("shaders") if isinstance(ast, dict) else None
        if shaders is not None:
            ver = shaders["version"] if isinstance(shaders, dict) else shaders
            edition = _legacy_1x.resolve(ver, provider=legacy_shaders_provider)
            if edition is None:
                raise ValueError(f"Legacy 1.x shader edition '{ver}' is unavailable")
            with _legacy_1x.with_edition(edition):
                return _render_dsl_with_effects(
                    source,
                    edition["effects"],
                    width=width,
                    height=height,
                    seed=seed,
                    time=time,
                    external_textures=external_textures,
                    seed_surfaces=seed_surfaces,
                    external_inputs=external_inputs,
                    compile_options={"legacy_shaders_provider": lambda _v, _p: edition},
                )
    return _render_dsl_with_effects(
        source,
        _meta()["effects"],
        width=width,
        height=height,
        seed=seed,
        time=time,
        external_textures=external_textures,
        seed_surfaces=seed_surfaces,
        external_inputs=external_inputs,
    )


def _render_dsl_with_effects(
    source,
    effects,
    *,
    width=512,
    height=512,
    seed=1,
    time=0.0,
    external_textures=None,
    seed_surfaces=None,
    external_inputs=None,
    compile_options=None,
) -> Surface:
    plan = compile_dsl(source, effects) if compile_options is None else compile_dsl(source, effects, compile_options)
    surfaces = dict(seed_surfaces or {})

    legacy_1x = _legacy_1x.current_edition() is not None
    view_globals = evaluate_program_view_globals(plan.get("camera"), width, height, time)

    def _group_iteration_count(step):
        if step.get("kind") != "effect":
            return 0
        eff = effects[step["effect_id"]]
        if "iterationCount" not in (eff.get("params") or {}):
            return 0
        resolved = _resolve_effect_automation(eff, step["params"], time)
        raw = step["params"].get("iterationCount")
        return _coerce(
            eff["params"]["iterationCount"],
            resolved.get("iterationCount"),
            None if _is_automation_value(raw) else "iterationCount",
        )

    def run_chain(chain):
        # Chain-scoped attachment map: the loop accumulator is a chain-scoped
        # global, so the chain's next loop region continues the previous
        # region's feedback surface. Each inline chain argument is its own
        # chain scope (fresh map inside the recursive call).
        chain_attachments = {}
        current = None
        for group in compute_iteration_groups(
            chain["steps"], effects, legacy_1x=legacy_1x, iteration_count=_group_iteration_count
        ):
            for step in group["steps"]:
                for inline in step.get("inlineChains", []):
                    surfaces[inline["surface"]] = _chain_bundle(run_chain(inline["chain"]))["image"]
            if group["iterated"]:
                current = _run_iterated_group(
                    group,
                    current,
                    surfaces,
                    external_textures,
                    effects,
                    width,
                    height,
                    seed,
                    time,
                    external_inputs,
                    chain_attachments,
                    view_globals,
                )
                continue
            for step in group["steps"]:
                kind = step["kind"]
                if kind == "read":
                    current = surfaces.get(step["surface"])
                    if current is None:
                        raise ValueError(f"Surface {step['surface']} has not been written")
                elif kind == "write":
                    surfaces[step["surface"]] = _chain_bundle(current)["image"]
                elif kind == "write3d":
                    bundle = _chain_bundle(current)
                    for name, channel in ((step["volume"], "volume"), (step["geometry"], "geometry")):
                        if name != "none" and bundle[channel] is not None:
                            surfaces[name] = bundle[channel]
                elif kind == "read3d":
                    volume = surfaces.get(step["volume"])
                    if volume is None:
                        raise ValueError(f"Surface {step['volume']} has not been written")
                    current = {
                        "image": None,
                        "volume": volume,
                        "geometry": surfaces.get(step["geometry"]),
                        "volumeSize": volume.width,
                    }
                else:
                    current = _run_effect_step(
                        step,
                        current,
                        surfaces,
                        external_textures,
                        width,
                        height,
                        seed,
                        time,
                        external_inputs,
                        view_globals,
                    )
        return current

    for chain in plan["chains"]:
        run_chain(chain)
    rendered = surfaces.get(plan["render_surface"])
    if rendered is None:
        raise ValueError(f"Surface {plan['render_surface']} has not been written")
    return rendered


def _report_sink_error(error, sink) -> None:
    """Pass an isolated sink failure to the sink that threw it. A sink opts in
    with an optional on_error(error) method, for example to end an output whose
    new size it cannot send. Rendering and the other sinks continue either way."""
    hook = getattr(sink, "on_error", None)
    if not callable(hook):
        hook = getattr(sink, "onError", None)
    if callable(hook):
        hook(error)


class CpuRenderer:
    """Stateful renderer facade that owns output sinks and export queues."""

    def __init__(self, *, on_sink_error=None):
        self.sink_manager = SinkManager(on_error=_report_sink_error if on_sink_error is None else on_sink_error)
        self._sink_descriptor = {
            "width": 0,
            "height": 0,
            "format": "rgba8unorm",
            "colorSpace": "srgb",
            "alphaMode": "straight",
            "fps": 60,
        }
        self._sinks_configured = False

    @staticmethod
    def key_of(step: dict, step_index: int) -> str | None:
        if not isinstance(step, dict) or step.get("kind") != "effect":
            return None
        element_id = step.get("element_id")
        if isinstance(element_id, str) and element_id:
            # A part-scoped element keeps its enclosing use path, matching the
            # compiler's state_key: two `use` sites of one part must not share
            # a history key.
            id_scope = step.get("idScope")
            if isinstance(id_scope, str) and id_scope:
                element_id = f"{id_scope}/{element_id}"
            op = step.get("effect_id")
            if isinstance(op, str) and op:
                return f"id_{element_id}@{op.replace('/', '.')}"
            return f"id_{element_id}"
        return f"node_{step_index}"

    def state_keys_of(self, step: dict, step_index: int, effect_spec: dict | None = None) -> dict[str, str] | None:
        prefix = self.key_of(step, step_index)
        if prefix is None:
            return None
        spec = effect_spec
        if spec is None:
            spec = _meta()["effects"].get(step.get("effect_id"))
        if not isinstance(spec, dict):
            return {}
        textures = spec.get("textures") or {}
        return {tex_name: f"{prefix}_{tex_name}" for tex_name in textures}

    def add_sink(self, sink):
        return self.sink_manager.add(sink)

    def should_defer_render(self) -> bool:
        return self.sink_manager.should_defer_render()

    shouldDeferRender = should_defer_render

    @staticmethod
    def create_frame_export_queue(*, slots=3, on_error=None):
        return FrameExportQueue(CpuFrameExportAdapter(), slots=slots, on_error=on_error)

    def _configure_sinks(self, width, height) -> None:
        extent_unchanged = self._sink_descriptor["width"] == width and self._sink_descriptor["height"] == height
        if self._sinks_configured and extent_unchanged:
            return
        self._sink_descriptor["width"] = width
        self._sink_descriptor["height"] = height
        self._sinks_configured = True
        self.sink_manager.configure(self._sink_descriptor)

    @staticmethod
    def _validate_options(width, height, seed, time) -> None:
        if not isinstance(width, int) or isinstance(width, bool) or width <= 0:
            raise ValueError("width must be a positive integer")
        if not isinstance(height, int) or isinstance(height, bool) or height <= 0:
            raise ValueError("height must be a positive integer")
        valid_time_type = isinstance(time, (int, float, np.integer, np.floating)) and not isinstance(time, bool)
        if not valid_time_type or not math.isfinite(time):
            raise TypeError("time must be finite")
        if not isinstance(seed, (int, np.integer)) or isinstance(seed, bool):
            raise TypeError("seed must be an integer")

    def render(
        self,
        source,
        *,
        width=512,
        height=512,
        seed=1,
        time=0.0,
        external_textures=None,
        seed_surfaces=None,
        presentation_timestamp=None,
        external_inputs=None,
    ) -> Surface:
        self._validate_options(width, height, seed, time)
        self._configure_sinks(width, height)
        result = render_dsl(
            source,
            width=width,
            height=height,
            seed=seed,
            time=time,
            external_textures=external_textures,
            seed_surfaces=seed_surfaces,
            external_inputs=external_inputs,
        )
        timestamp = presentation_timestamp if presentation_timestamp is not None else _clock.perf_counter() * 1000
        self.sink_manager.submit(result, timestamp)
        return result

    def dispose(self) -> None:
        self.sink_manager.close()
