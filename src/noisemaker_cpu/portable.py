"""Portable effect format admission and normalization helpers."""

from __future__ import annotations

import math

from noisemaker_cpu.tiling import infer_effect_tiling_restrictions

SUPPORTED_PORTABLE_FORMAT = "noisemaker-portable-effect"
SUPPORTED_PORTABLE_VERSIONS = (2,)
_TILING_MODES = frozenset(("exact", "overlap", "none"))
_LOOP_LEVELS = frozenset(("noise", "exact"))
_RADIUS_PX_KEYS = frozenset(("px", "renderScale"))
_RADIUS_PARAM_KEYS = frozenset(("param", "scale", "add", "min", "max", "abs", "renderScale"))
_RADIUS_COMBINE_KEYS = ("max", "sum", "prod")


def _is_finite_number(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _validate_sampling_radius(spec, globals_map, base_path: str, depth: int, errors: list[str]) -> None:
    if depth > 8:
        errors.append(f"{base_path} exceeds maximum nesting depth")
        return
    if _is_finite_number(spec):
        if spec < 0:
            errors.append(f"{base_path} must be a non-negative finite number")
        return
    if not isinstance(spec, dict):
        errors.append(f"{base_path} must be a non-negative number or a radius expression object")
        return
    if not spec:
        errors.append(f"{base_path} must not be empty")
        return
    has_px = "px" in spec
    has_param = "param" in spec
    combine_key = None
    if not has_px and not has_param:
        for k in _RADIUS_COMBINE_KEYS:
            if k in spec:
                combine_key = k
                break
    form_count = int(has_px) + int(has_param) + int(combine_key is not None)
    if form_count != 1:
        errors.append(f"{base_path} must specify exactly one of px, param, max, sum, or prod")
        return
    if has_px:
        for k in spec:
            if k not in _RADIUS_PX_KEYS:
                errors.append(f"{base_path}.{k} is not a recognized pixel-radius field")
        px = spec.get("px")
        if not _is_finite_number(px) or px < 0:
            errors.append(f"{base_path}.px must be a non-negative finite number")
        if "renderScale" in spec and not isinstance(spec["renderScale"], bool):
            errors.append(f"{base_path}.renderScale must be a boolean")
        return
    if has_param:
        for k in spec:
            if k not in _RADIUS_PARAM_KEYS:
                errors.append(f"{base_path}.{k} is not a recognized parameter-radius field")
        param = spec.get("param")
        if not isinstance(param, str) or not param:
            errors.append(f"{base_path}.param must be a non-empty parameter name")
        elif isinstance(globals_map, dict) and param not in globals_map:
            errors.append(f"{base_path}.param names '{param}', which is not declared in globals")
        for num_key in ("scale", "add", "min", "max"):
            if num_key in spec and not _is_finite_number(spec[num_key]):
                errors.append(f"{base_path}.{num_key} must be a finite number")
        mn = spec.get("min")
        mx = spec.get("max")
        if _is_finite_number(mn) and mn < 0:
            errors.append(f"{base_path}.min must be non-negative")
        if _is_finite_number(mx) and mx < 0:
            errors.append(f"{base_path}.max must be non-negative")
        if _is_finite_number(mn) and _is_finite_number(mx) and mn > mx:
            errors.append(f"{base_path}.min ({mn}) must not exceed max ({mx})")
        for bool_key in ("abs", "renderScale"):
            if bool_key in spec and not isinstance(spec[bool_key], bool):
                errors.append(f"{base_path}.{bool_key} must be a boolean")
        return
    for k in spec:
        if k != combine_key:
            errors.append(f"{base_path}.{k} is not allowed alongside '{combine_key}'")
    items = spec.get(combine_key)
    if not isinstance(items, list) or len(items) == 0:
        errors.append(f"{base_path}.{combine_key} must be a non-empty array of radius expressions")
        return
    for i, item in enumerate(items):
        _validate_sampling_radius(item, globals_map, f"{base_path}.{combine_key}.{i}", depth + 1, errors)


def _validate_tiling_and_loop(definition: dict, effect_id: str) -> None:
    errors: list[str] = []
    has_tiling = "tiling" in definition and definition["tiling"] is not None
    has_reason = "tilingReason" in definition and definition["tilingReason"] is not None
    has_radius = "samplingRadius" in definition and definition["samplingRadius"] is not None
    tiling = definition.get("tiling")
    reason = definition.get("tilingReason")
    radius = definition.get("samplingRadius")
    if not has_tiling:
        if has_reason:
            errors.append('tilingReason requires tiling: "none"')
        if has_radius:
            errors.append("samplingRadius requires a tiling declaration")
    elif not isinstance(tiling, str) or tiling not in _TILING_MODES:
        errors.append(f"invalid tiling {tiling!r} (expected 'exact', 'overlap', or 'none')")
    elif tiling == "exact":
        if has_reason:
            errors.append('tilingReason is only allowed when tiling is "none"')
        if has_radius and (not _is_finite_number(radius) or radius != 0):
            errors.append('samplingRadius must be 0 or omitted when tiling is "exact"')
    elif tiling == "overlap":
        if has_reason:
            errors.append('tilingReason is only allowed when tiling is "none"')
        if not has_radius:
            errors.append('samplingRadius is required when tiling is "overlap"')
        else:
            globals_map = definition.get("globals")
            if not isinstance(globals_map, dict):
                globals_map = definition.get("params")
            _validate_sampling_radius(radius, globals_map, "samplingRadius", 0, errors)
    elif tiling == "none":
        if not isinstance(reason, str) or not reason.strip():
            errors.append('tilingReason must be a non-empty string when tiling is "none"')
        if has_radius:
            errors.append('samplingRadius must be omitted when tiling is "none"')
    if tiling in ("exact", "overlap"):
        inferred = infer_effect_tiling_restrictions(definition)
        if inferred["requiresNone"]:
            errors.append(f'tiling "{tiling}" contradicts effect state/history: {"; ".join(inferred["reasons"])}')
    if "loopLevel" in definition and definition["loopLevel"] is not None:
        loop_level = definition["loopLevel"]
        if not isinstance(loop_level, str) or loop_level not in _LOOP_LEVELS:
            errors.append(f"invalid loopLevel {loop_level!r} (expected 'noise' or 'exact')")
    if errors:
        raise ValueError(f"{effect_id}: {'; '.join(errors)}")


def assert_supported_portable_definition(definition, effect_id: str = "<effect>"):
    """Validate that a Portable effect package declares a supported format, version, and tiling metadata.

    Legacy non-portable definitions omitting ``format`` pass through unchanged
    regardless of any unrelated ``version`` metadata.
    """
    if not isinstance(definition, dict):
        raise TypeError(f"{effect_id}: effect definition must be a mapping")
    _validate_tiling_and_loop(definition, effect_id)
    if "format" not in definition:
        return definition
    fmt = definition.get("format")
    version = definition.get("version")
    if fmt != SUPPORTED_PORTABLE_FORMAT:
        raise ValueError(f"{effect_id}: unsupported portable format {fmt!r}")
    if isinstance(version, bool) or not isinstance(version, int) or version not in SUPPORTED_PORTABLE_VERSIONS:
        supported = ", ".join(str(v) for v in SUPPORTED_PORTABLE_VERSIONS)
        raise ValueError(f"{effect_id}: unsupported portable format version {version!r} (supported: {supported})")
    return definition


def normalize_passes(passes) -> list[dict]:
    """Normalize either an array or a Portable v2 object-keyed passes mapping to a list."""
    if isinstance(passes, list):
        return list(passes)
    if isinstance(passes, dict):
        out = []
        for name, spec in passes.items():
            if isinstance(spec, dict) and "name" not in spec:
                out.append({"name": name, **spec})
            else:
                out.append(spec)
        return out
    return []
