"""Program overlap calculation and clamped tile layout helper.

Sampling-radius evaluation and clamped tile-layout computation for the tiling
contract that :mod:`noisemaker_cpu.portable` admits.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Any

from noisemaker_cpu.shared_enums import SHARED_ENUMS


class TilingRangeError(ValueError):
    """Raised where the reference throws RangeError from computeClampedTileLayout."""


MAX_AUTOMATION_BOUND_DEPTH = 16
MAX_SAMPLING_RADIUS_DEPTH = 16
_MAX_SAFE_INTEGER = 9007199254740991
_AUTOMATION_TYPES = frozenset(("Oscillator", "Midi", "Audio"))
_CONFIG_TYPES = frozenset(("OscConfig", "MidiConfig", "AudioConfig"))


def _has(record: Any, key: str) -> bool:
    return isinstance(record, dict) and key in record


def _is_record(value: Any) -> bool:
    return isinstance(value, dict)


def _is_finite_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _js_number_string(value: float) -> str:
    """Format a number the way ECMAScript `String(number)` does."""
    if isinstance(value, bool):
        return "true" if value else "false"
    value = float(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    digits_tuple = Decimal(repr(abs(value))).normalize().as_tuple()
    digits = "".join(str(digit) for digit in digits_tuple.digits).lstrip("0")
    if not digits:
        return sign + "0"
    count = len(digits)
    point = count + digits_tuple.exponent
    if count <= point <= 21:
        body = digits + "0" * (point - count)
    elif 0 < point <= 21:
        body = digits[:point] + "." + digits[point:]
    elif -6 < point <= 0:
        body = "0." + "0" * (-point) + digits
    else:
        exponent = point - 1
        mantissa = digits[0] + ("." + digits[1:] if count > 1 else "")
        body = mantissa + "e" + ("+" if exponent >= 0 else "-") + str(abs(exponent))
    return sign + body


def _format_diagnostic_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _js_number_string(value)
    return repr(value)


def _js_round(value: float) -> int:
    """`Math.round`: half-way values go toward positive infinity."""
    return math.floor(value + 0.5)


def _resolve_enum(path: Any) -> float | None:
    if not isinstance(path, str) or "." not in path:
        return None
    current: Any = SHARED_ENUMS
    for part in path.split("."):
        if not _is_record(current) or part not in current:
            return None
        current = current[part]
    if _is_record(current) and _is_finite_number(current.get("value")):
        return current["value"]
    return current if _is_finite_number(current) else None


def _is_automation_descriptor(value: Any) -> bool:
    if not _is_record(value):
        return False
    if value.get("type") in _AUTOMATION_TYPES:
        return True
    ast = value.get("_ast")
    return _is_record(ast) and ast.get("type") in _AUTOMATION_TYPES


def _resolve_automation_field_bounds(field: Any, fallback: float, depth: int, seen: set) -> tuple:
    if _is_automation_descriptor(field):
        return _resolve_automation_normalized_bounds(field, depth + 1, seen)
    if _is_finite_number(field):
        return (field, field)
    return (fallback, fallback)


def _resolve_automation_normalized_bounds(desc: Any, depth: int = 0, seen: set | None = None) -> tuple:
    if seen is None:
        seen = set()
    if not _is_automation_descriptor(desc) or depth > MAX_AUTOMATION_BOUND_DEPTH or id(desc) in seen:
        return (0, 1)
    seen.add(id(desc))
    try:
        min_lo, min_hi = _resolve_automation_field_bounds(desc.get("min"), 0, depth, seen)
        max_lo, max_hi = _resolve_automation_field_bounds(desc.get("max"), 1, depth, seen)
        return (min(min_lo, min_hi, max_lo, max_hi), max(min_lo, min_hi, max_lo, max_hi))
    finally:
        seen.discard(id(desc))


def _resolve_param_bounds(param_name: Any, param_values: Any, globals_map: Any) -> tuple:
    if not isinstance(param_name, str):
        return (0, 0)
    spec = globals_map[param_name] if _has(globals_map, param_name) else None
    if _has(param_values, param_name):
        raw = param_values[param_name]
    else:
        raw = spec.get("default") if _is_record(spec) else None

    if _is_finite_number(raw):
        return (raw, raw)
    if isinstance(raw, str):
        choices = spec.get("choices") if _is_record(spec) else None
        if _is_record(choices) and raw in choices and _is_finite_number(choices[raw]):
            return (choices[raw], choices[raw])
        enum_value = _resolve_enum(raw)
        if _is_finite_number(enum_value):
            return (enum_value, enum_value)
    if _is_record(raw):
        if _is_automation_descriptor(raw):
            norm_lo, norm_hi = _resolve_automation_normalized_bounds(raw)
            spec_min = spec.get("min") if _is_record(spec) else None
            spec_max = spec.get("max") if _is_record(spec) else None
            has_explicit_bounds = _is_finite_number(spec_min) and _is_finite_number(spec_max)
            spec_type = spec.get("type") if _is_record(spec) else None
            is_numeric_range = spec_type in ("float", "int") and not (spec or {}).get("choices")
            if has_explicit_bounds or is_numeric_range:
                range_min = spec_min if _is_finite_number(spec_min) else 0
                range_max = spec_max if _is_finite_number(spec_max) else 100

                def lerp(t: float) -> float:
                    direct = range_min + t * (range_max - range_min)
                    return direct if math.isfinite(direct) else range_min * (1 - t) + range_max * t

                value_lo = lerp(norm_lo)
                value_hi = lerp(norm_hi)
                if spec_type == "int":
                    span_lo = min(range_min, range_max)
                    span_hi = max(range_min, range_max)
                    value_lo = min(span_hi, max(span_lo, _js_round(value_lo)))
                    value_hi = min(span_hi, max(span_lo, _js_round(value_hi)))
                return (min(value_lo, value_hi), max(value_lo, value_hi))
            if spec_type == "int":
                round_lo = _js_round(norm_lo)
                round_hi = _js_round(norm_hi)
                return (min(round_lo, round_hi), max(round_lo, round_hi))
            return (min(norm_lo, norm_hi), max(norm_lo, norm_hi))
        if _is_finite_number(raw.get("value")):
            return (raw["value"], raw["value"])
        if _is_finite_number(raw.get("min")) and _is_finite_number(raw.get("max")):
            return (min(raw["min"], raw["max"]), max(raw["min"], raw["max"]))
        if raw.get("type") in _CONFIG_TYPES or raw.get("kind") == "var":
            config_min = spec.get("min") if _is_record(spec) else None
            config_max = spec.get("max") if _is_record(spec) else None
            config_default = spec.get("default") if _is_record(spec) else None
            low = (
                config_min
                if _is_finite_number(config_min)
                else (config_default if _is_finite_number(config_default) else 0)
            )
            high = config_max if _is_finite_number(config_max) else low
            return (min(low, high), max(low, high))
    if _is_record(spec) and _is_finite_number(spec.get("default")):
        return (spec["default"], spec["default"])
    return (0, 0)


def _evaluate_sampling_radius_inner(
    spec: Any, param_values: Any, render_scale: float, globals_map: Any, depth: int, seen: set
) -> float:
    if not isinstance(spec, bool) and isinstance(spec, (int, float)):
        return float(spec) if math.isfinite(spec) and spec > 0 else 0.0
    if not _is_record(spec) or depth > MAX_SAMPLING_RADIUS_DEPTH or id(spec) in seen:
        return 0.0

    if "px" in spec:
        px = spec["px"]
        base = float(px) if _is_finite_number(px) and px > 0 else 0.0
        return base * render_scale if spec.get("renderScale") else base

    if "param" in spec:
        low, high = _resolve_param_bounds(spec["param"], param_values, globals_map)
        scale = float(spec["scale"]) if _is_finite_number(spec.get("scale")) else 1.0
        add = float(spec["add"]) if _is_finite_number(spec.get("add")) else 0.0

        def evaluate_one(value: float) -> float:
            scaled_input = abs(value) if spec.get("abs") else value
            radius = scaled_input * scale + add
            if spec.get("renderScale"):
                radius *= render_scale
            if _is_finite_number(spec.get("min")):
                radius = max(float(spec["min"]), radius)
            if _is_finite_number(spec.get("max")):
                radius = min(float(spec["max"]), radius)
            if math.isnan(radius):
                return math.inf
            return max(0.0, radius)

        candidates = [evaluate_one(low), evaluate_one(high)]
        if spec.get("abs") and low < 0 and high > 0:
            candidates.append(evaluate_one(0))
        return max(candidates)

    seen.add(id(spec))
    try:
        max_items = spec.get("max")
        if _has(spec, "max") and isinstance(max_items, list):
            result = 0.0
            for item in max_items:
                result = max(
                    result,
                    _evaluate_sampling_radius_inner(item, param_values, render_scale, globals_map, depth + 1, seen),
                )
            return result
        sum_items = spec.get("sum")
        if _has(spec, "sum") and isinstance(sum_items, list):
            result = 0.0
            for item in sum_items:
                result += _evaluate_sampling_radius_inner(
                    item, param_values, render_scale, globals_map, depth + 1, seen
                )
            return result
        prod_items = spec.get("prod")
        if _has(spec, "prod") and isinstance(prod_items, list):
            if not prod_items:
                return 0.0
            product = 1.0
            saw_zero = False
            saw_non_finite = False
            for item in prod_items:
                value = _evaluate_sampling_radius_inner(item, param_values, render_scale, globals_map, depth + 1, seen)
                if not math.isfinite(value):
                    saw_non_finite = True
                elif value == 0:
                    saw_zero = True
                else:
                    product *= value
            if saw_non_finite:
                return math.inf
            if saw_zero:
                return 0.0
            return product
        return 0.0
    finally:
        seen.discard(id(spec))


def evaluate_sampling_radius(spec: Any, param_values: Any = None, options: Any = None) -> float:
    """Evaluate a ``samplingRadius`` expression in output pixels."""
    opts = options if _is_record(options) else {}
    render_scale_value = opts.get("renderScale")
    render_scale = (
        float(render_scale_value) if _is_finite_number(render_scale_value) and render_scale_value > 0 else 1.0
    )
    globals_map = opts.get("globals") if _is_record(opts.get("globals")) else None
    return _evaluate_sampling_radius_inner(spec, param_values, render_scale, globals_map, 0, set())


def compute_clamped_tile_layout(
    full_width: Any, full_height: Any, tile_width: Any, tile_height: Any, overlap: Any = 0
) -> list[dict]:
    """Split a frame into tile rectangles clamped to the frame, with a halo of ``overlap`` pixels."""
    for name, value in (
        ("fullWidth", full_width),
        ("fullHeight", full_height),
        ("tileWidth", tile_width),
        ("tileHeight", tile_height),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not float(value).is_integer()
            or abs(value) > _MAX_SAFE_INTEGER
            or value <= 0
        ):
            raise TilingRangeError(
                "computeClampedTileLayout: "
                f"{name} must be a positive safe integer (got {_format_diagnostic_value(value)})"
            )
    if isinstance(overlap, bool) or not isinstance(overlap, (int, float)) or not math.isfinite(overlap):
        raise TilingRangeError(
            f"computeClampedTileLayout: overlap must be a finite number (got {_format_diagnostic_value(overlap)})"
        )
    pad = max(0, math.ceil(overlap))
    tiles: list[dict] = []
    full_width = int(full_width)
    full_height = int(full_height)
    tile_width = int(tile_width)
    tile_height = int(tile_height)
    region_y = 0
    while region_y < full_height:
        region_height = min(tile_height, full_height - region_y)
        offset_y = max(0, region_y - pad)
        render_bottom = min(full_height, region_y + region_height + pad)
        region_x = 0
        while region_x < full_width:
            region_w = min(tile_width, full_width - region_x)
            offset_x = max(0, region_x - pad)
            render_right = min(full_width, region_x + region_w + pad)
            tiles.append(
                {
                    "regionX": region_x,
                    "regionY": region_y,
                    "regionWidth": region_w,
                    "regionHeight": region_height,
                    "offsetX": offset_x,
                    "offsetY": offset_y,
                    "renderWidth": render_right - offset_x,
                    "renderHeight": render_bottom - offset_y,
                    "cropX": region_x - offset_x,
                    "cropY": region_y - offset_y,
                }
            )
            region_x += tile_width
        region_y += tile_height
    return tiles


_SURFACE_REF_PATTERN = re.compile(r"^(o[0-7]|vol[0-7]|geo[0-7]|xyz[0-7]|vel[0-7]|rgba[0-7]|mesh[0-7])$")
_SURFACE_KINDS = frozenset(("output", "source", "vol", "geo", "xyz", "vel", "rgba", "mesh"))
# `^` under MULTILINE only matches after LF, so a program saved with bare-CR
# breaks would hide the pragma (and, for `shaders 1*`, skip the legacy blocker).
_SHADERS_PRAGMA_RE = re.compile(r"(?:^|(?<=[\r\n]))[ \t]*shaders[ \t]+([0-9][0-9.]*)", re.MULTILINE)
_ARG_SKIP = frozenset(("_id", "_seed", "_skip", "_drawOp"))


def _surface_key_for_ref(ref):
    if isinstance(ref, str):
        if ref == "none":
            return None
        return ref if _SURFACE_REF_PATTERN.match(ref) else None
    if not _is_record(ref):
        return None
    if ref.get("name") == "none":
        return None
    if ref.get("kind") == "feedback":
        name = ref.get("name")
        return f"feedback:{name}" if isinstance(name, str) else None
    name = ref.get("name")
    if ref.get("kind") in _SURFACE_KINDS and isinstance(name, str) and name:
        return name
    return None


def _extract_shaders_pragma(dsl):
    match = _SHADERS_PRAGMA_RE.search(dsl)
    return match.group(1) if match else None


def _is_legacy_1x(version):
    return isinstance(version, str) and version.split(".")[0] == "1"


def _add_blocker(blockers, entry):
    key = (entry["step"], entry["op"], entry["reason"])
    if not any((item["step"], item["op"], item["reason"]) == key for item in blockers):
        blockers.append(entry)


def _legacy_answer(pragma):
    return {
        "canTile": False,
        "overlap": None,
        "blockers": [
            {
                "step": None,
                "op": "shaders",
                "reason": f"legacy pragma 'shaders {pragma}' runs 1.x effects that do not declare tiling",
            }
        ],
        "stepRadii": {},
    }


def compute_program_overlap(compiled_or_source, options=None):
    """Compute the output-pixel overlap required to render a program in tiles.

    ``compiled_or_source`` is a DSL string or a compiled ``{plans, render}``
    mapping. ``options`` accepts ``renderScale``, ``getEffect`` and
    ``compileScene``.
    """
    if isinstance(compiled_or_source, str):
        pragma_version = _extract_shaders_pragma(compiled_or_source)
        if _is_legacy_1x(pragma_version):
            return _legacy_answer(pragma_version)
        compiled = _compile_program(compiled_or_source, options)
    else:
        compiled = compiled_or_source

    if not _is_record(compiled):
        raise TypeError("compute_program_overlap expects a DSL string or a compiled mapping")

    compiled_pragma = compiled.get("shaders")
    if _is_record(compiled_pragma):
        compiled_pragma = compiled_pragma.get("value")
    if _is_legacy_1x(compiled_pragma):
        return _legacy_answer(compiled_pragma)

    diagnostics = compiled.get("diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, list) else []
    error_diagnostics = [
        diag
        for diag in diagnostics
        if (isinstance(diag, str) and diag) or (_is_record(diag) and diag.get("severity") not in ("warning", "info"))
    ]
    if error_diagnostics:
        blockers = []
        for diag in error_diagnostics:
            if isinstance(diag, str):
                reason = diag
            else:
                message = diag.get("message")
                code = diag.get("code")
                reason = (
                    message
                    if isinstance(message, str) and message
                    else (code if isinstance(code, str) and code else "program compilation failed")
                )
            _add_blocker(blockers, {"step": None, "op": "compile", "reason": reason})
        return {"canTile": False, "overlap": None, "blockers": blockers, "stepRadii": {}}

    opts = options if _is_record(options) else {}
    lookup_effect = opts.get("getEffect") if callable(opts.get("getEffect")) else _default_get_effect
    render_scale = opts.get("renderScale")
    render_scale = render_scale if _is_finite_number(render_scale) and render_scale > 0 else 1
    compile_scene = opts.get("compileScene") if callable(opts.get("compileScene")) else _unavailable_scene_compiler
    states = {"activeSceneCount": 0}

    plans = compiled.get("plans")
    plans = plans if isinstance(plans, list) else []
    blockers = []
    step_radii = {}
    surface_radius = {}
    surface_blockers = {}
    plan_tail_radii = []
    plan_tail_blockers = []

    for plan_index, plan in enumerate(plans):
        if not _is_record(plan) or not isinstance(plan.get("chain"), list):
            continue
        temp_radius = {}
        temp_blockers = {}

        def merge_source(radius, src_blockers, inherited):
            max_upstream = radius if radius is not None else 0
            if src_blockers:
                for entry in src_blockers:
                    _add_blocker(inherited[0], entry)
            return max_upstream

        def collect_input_state(step, prev_temp, inherited, temp_radius=temp_radius, temp_blockers=temp_blockers):
            max_upstream = 0
            args = step.get("args")
            source_index = step["from"] if "from" in step else prev_temp  # noqa: SIM401 - presence, not truthiness
            if source_index is not None and source_index in temp_radius:
                candidate = temp_radius[source_index]
                if candidate > max_upstream:
                    max_upstream = candidate
                for entry in temp_blockers.get(source_index) or []:
                    _add_blocker(inherited[0], entry)
            if _is_record(args):
                for arg_name, arg in args.items():
                    if arg_name in _ARG_SKIP:
                        continue
                    if _is_record(arg) and arg.get("kind") == "temp" and isinstance(arg.get("index"), int):
                        if arg["index"] in temp_radius:
                            candidate = temp_radius[arg["index"]]
                            if candidate > max_upstream:
                                max_upstream = candidate
                            for entry in temp_blockers.get(arg["index"]) or []:
                                _add_blocker(inherited[0], entry)
                        continue
                    surface_key = _surface_key_for_ref(arg)
                    if not surface_key:
                        continue
                    if surface_key.startswith("feedback:"):
                        _add_blocker(
                            inherited[0],
                            {
                                "step": step.get("temp"),
                                "op": step.get("op") or "_read",
                                "reason": f"reads previous-frame feedback surface '{surface_key[len('feedback:') :]}'",
                            },
                        )
                        continue
                    if surface_key in surface_radius:
                        candidate = surface_radius[surface_key]
                        if candidate > max_upstream:
                            max_upstream = candidate
                        for entry in surface_blockers.get(surface_key) or []:
                            _add_blocker(inherited[0], entry)
                    else:
                        _add_blocker(
                            inherited[0],
                            {
                                "step": step.get("temp"),
                                "op": step.get("op") or "_read",
                                "reason": f"reads surface '{surface_key}' before it is written in the current frame",
                            },
                        )
            return max_upstream

        prev_temp = None
        chain_final_temp = None
        for step in plan["chain"]:
            if not _is_record(step):
                continue
            temp = step.get("temp")
            src_temp = step["from"] if "from" in step else prev_temp  # noqa: SIM401 - presence, not truthiness
            args = step.get("args") if _is_record(step.get("args")) else {}

            if args.get("_skip") is True:
                upstream = temp_radius.get(src_temp, 0) if src_temp is not None else 0
                temp_radius[temp] = upstream
                temp_blockers[temp] = list(temp_blockers.get(src_temp) or []) if src_temp is not None else []
                prev_temp = temp
                chain_final_temp = temp
                continue

            if step.get("builtin"):
                op = step.get("op")
                inherited = [[]]
                upstream = temp_radius.get(src_temp, 0) if src_temp is not None else 0
                upstream_blockers = list(temp_blockers.get(src_temp) or []) if src_temp is not None else []
                if op in ("_read", "_read3d"):
                    upstream = collect_input_state(step, None, inherited)
                    upstream_blockers = inherited[0]
                elif op == "_write":
                    target_key = _surface_key_for_ref(args.get("tex"))
                    if target_key and not target_key.startswith("feedback:"):
                        surface_radius[target_key] = upstream
                        surface_blockers[target_key] = list(upstream_blockers)
                elif op == "_write3d":
                    for field in ("tex3d", "geo"):
                        target_key = _surface_key_for_ref(args.get(field))
                        if target_key and not target_key.startswith("feedback:"):
                            surface_radius[target_key] = upstream
                            surface_blockers[target_key] = list(upstream_blockers)
                temp_radius[temp] = upstream
                temp_blockers[temp] = upstream_blockers
                prev_temp = temp
                chain_final_temp = temp
                continue

            if step.get("scene"):
                inherited = [[]]
                max_upstream = collect_input_state(step, prev_temp, inherited)
                step_op = step.get("op") or "_scene.scene"
                states["activeSceneCount"] += 1
                if states["activeSceneCount"] > 1:
                    dup = {"step": temp, "op": step_op, "reason": "Only one scene() per program is supported"}
                    _add_blocker(inherited[0], dup)
                    _add_blocker(blockers, dup)
                elif step_op != "_scene.scene":
                    unknown = {
                        "step": temp,
                        "op": step_op,
                        "reason": f"unknown scene step '{_format_diagnostic_value(step_op)}'",
                    }
                    _add_blocker(inherited[0], unknown)
                    _add_blocker(blockers, unknown)
                elif not _is_record((step.get("args") or {}).get("_ast")):
                    missing_ast = {"step": temp, "op": step_op, "reason": "scene() step is missing AST metadata"}
                    _add_blocker(inherited[0], missing_ast)
                    _add_blocker(blockers, missing_ast)
                else:
                    scene_ir = None
                    try:
                        scene_ir = compile_scene({"plans": [{"chain": [step]}]})
                    except Exception as err:
                        message = getattr(err, "message", None)
                        if not isinstance(message, str) or not message:
                            message = str(err)
                        reason = message if message else "scene() compilation failed"
                        compile_blocker = {"step": temp, "op": step_op, "reason": reason}
                        _add_blocker(inherited[0], compile_blocker)
                        _add_blocker(blockers, compile_blocker)
                    if _is_record(scene_ir):
                        environment = scene_ir.get("environment")
                        env_surface = environment.get("surface") if _is_record(environment) else None
                        if isinstance(env_surface, str) and env_surface:
                            _add_blocker(
                                inherited[0],
                                {
                                    "step": temp,
                                    "op": step_op,
                                    "reason": f"scene environment({env_surface}) samples full-frame 2D surface '{env_surface}'",  # noqa: E501 - reference message text
                                },
                            )
                            if env_surface in surface_radius:
                                for entry in surface_blockers.get(env_surface) or []:
                                    _add_blocker(inherited[0], entry)
                            else:
                                _add_blocker(
                                    inherited[0],
                                    {
                                        "step": temp,
                                        "op": step_op,
                                        "reason": f"reads surface '{env_surface}' before it is written in the current frame",  # noqa: E501 - reference message text
                                    },
                                )
                        seen_albedo = set()
                        seen_volume = set()
                        for node in scene_ir.get("nodes") or []:
                            if not _is_record(node):
                                continue
                            material_name = node.get("material")
                            if node.get("type") == "mesh" and isinstance(material_name, str) and material_name:
                                materials = scene_ir.get("materials") if _is_record(scene_ir.get("materials")) else {}
                                material = materials.get(material_name) if material_name in materials else None
                                albedo = material.get("albedoSurface") if _is_record(material) else None
                                if isinstance(albedo, str) and albedo and albedo not in seen_albedo:
                                    seen_albedo.add(albedo)
                                    _add_blocker(
                                        inherited[0],
                                        {
                                            "step": temp,
                                            "op": step_op,
                                            "reason": f"scene material surface({albedo}) samples full-frame 2D surface '{albedo}'",  # noqa: E501 - reference message text
                                        },
                                    )
                                    if albedo in surface_radius:
                                        for entry in surface_blockers.get(albedo) or []:
                                            _add_blocker(inherited[0], entry)
                                    else:
                                        _add_blocker(
                                            inherited[0],
                                            {
                                                "step": temp,
                                                "op": step_op,
                                                "reason": f"reads surface '{albedo}' before it is written in the current frame",  # noqa: E501 - reference message text
                                            },
                                        )
                            elif (
                                node.get("type") == "volume"
                                and isinstance(node.get("surface"), str)
                                and node["surface"]
                            ):
                                volume_surface = node["surface"]
                                if volume_surface in seen_volume:
                                    continue
                                seen_volume.add(volume_surface)
                                if volume_surface in surface_radius:
                                    volume_radius = surface_radius[volume_surface]
                                    if volume_radius > max_upstream:
                                        max_upstream = volume_radius
                                    for entry in surface_blockers.get(volume_surface) or []:
                                        _add_blocker(inherited[0], entry)
                                else:
                                    _add_blocker(
                                        inherited[0],
                                        {
                                            "step": temp,
                                            "op": step_op,
                                            "reason": f"reads surface '{volume_surface}' before it is written in the current frame",  # noqa: E501 - reference message text
                                        },
                                    )
                temp_radius[temp] = max_upstream
                temp_blockers[temp] = inherited[0]
                prev_temp = temp
                chain_final_temp = temp
                continue

            inherited = [[]]
            max_upstream = collect_input_state(step, prev_temp, inherited)
            op_label = _format_diagnostic_value(step.get("op"))
            effect_def = lookup_effect(step.get("op"))
            if not _is_record(effect_def):
                _add_blocker(
                    inherited[0],
                    {"step": temp, "op": step.get("op"), "reason": f"unknown effect '{op_label}'"},
                )
                temp_radius[temp] = max_upstream
                temp_blockers[temp] = inherited[0]
                prev_temp = temp
                chain_final_temp = temp
                continue

            inferred = _infer_effect_tiling_restrictions(effect_def)
            mode = effect_def.get("tiling")
            own_radius = 0.0
            if mode is None:
                _add_blocker(
                    inherited[0],
                    {"step": temp, "op": step.get("op"), "reason": f"effect '{op_label}' does not declare tiling"},
                )
            elif mode == "none":
                _add_blocker(
                    inherited[0],
                    {
                        "step": temp,
                        "op": step.get("op"),
                        "reason": effect_def.get("tilingReason") or f"effect '{op_label}' declares tiling: \"none\"",
                    },
                )
            elif inferred["requiresNone"]:
                joined = "; ".join(inferred["reasons"])
                _add_blocker(
                    inherited[0],
                    {
                        "step": temp,
                        "op": step.get("op"),
                        "reason": f"effect '{op_label}' declares tiling: \"{_format_diagnostic_value(mode)}\" but {joined}",  # noqa: E501 - reference message text
                    },
                )
            elif mode == "overlap":
                own_radius = evaluate_sampling_radius(
                    effect_def.get("samplingRadius"),
                    args,
                    {"renderScale": render_scale, "globals": effect_def.get("globals")},
                )
                if own_radius is None or not math.isfinite(own_radius):
                    _add_blocker(
                        inherited[0],
                        {
                            "step": temp,
                            "op": step.get("op"),
                            "reason": f"effect '{op_label}' evaluated a non-finite sampling radius",
                        },
                    )
                    own_radius = math.nan
            elif mode == "exact":
                own_radius = 0.0
            else:
                _add_blocker(
                    inherited[0],
                    {
                        "step": temp,
                        "op": step.get("op"),
                        "reason": f"effect '{op_label}' has invalid tiling mode '{_format_diagnostic_value(mode)}'",
                    },
                )

            if math.isfinite(own_radius):
                step_radii[f"{plan_index}:{_format_diagnostic_value(temp)}"] = own_radius
                next_radius = max_upstream + own_radius
                if not math.isfinite(next_radius):
                    _add_blocker(
                        inherited[0],
                        {
                            "step": temp,
                            "op": step.get("op"),
                            "reason": f"effect '{op_label}' overflowed accumulated overlap radius",
                        },
                    )
                    temp_radius[temp] = max_upstream
                else:
                    temp_radius[temp] = next_radius
            else:
                temp_radius[temp] = max_upstream
            temp_blockers[temp] = inherited[0]
            prev_temp = temp
            chain_final_temp = temp

        final_temp = plan.get("final") if plan.get("final") is not None else chain_final_temp
        write = plan.get("write")
        if write is not None and final_temp is not None and final_temp in temp_radius:
            target_key = _surface_key_for_ref(write)
            if target_key and not target_key.startswith("feedback:"):
                surface_radius[target_key] = temp_radius[final_temp]
                surface_blockers[target_key] = list(temp_blockers.get(final_temp) or [])
        if final_temp is not None and final_temp in temp_radius:
            plan_tail_radii.append(temp_radius[final_temp])
            plan_tail_blockers.append(list(temp_blockers.get(final_temp) or []))
        write3d = plan.get("write3d")
        if _is_record(write3d) and final_temp is not None and final_temp in temp_radius:
            for field in ("tex3d", "geo"):
                target_key = _surface_key_for_ref(write3d.get(field))
                if target_key and not target_key.startswith("feedback:"):
                    surface_radius[target_key] = temp_radius[final_temp]
                    surface_blockers[target_key] = list(temp_blockers.get(final_temp) or [])

    render_key = _surface_key_for_ref(compiled.get("render"))
    max_overlap = 0
    if render_key and render_key in surface_radius:
        max_overlap = surface_radius[render_key]
        for entry in surface_blockers.get(render_key) or []:
            _add_blocker(blockers, entry)
    elif render_key:
        _add_blocker(
            blockers,
            {
                "step": None,
                "op": "render",
                "reason": f"render target '{render_key}' is never written in the current frame",
            },
        )
    else:
        for key, radius in surface_radius.items():
            if radius > max_overlap:
                max_overlap = radius
            for entry in surface_blockers.get(key) or []:
                _add_blocker(blockers, entry)
        if not surface_radius:
            for index, radius in enumerate(plan_tail_radii):
                if radius > max_overlap:
                    max_overlap = radius
                for entry in plan_tail_blockers[index]:
                    _add_blocker(blockers, entry)

    if not math.isfinite(max_overlap):
        _add_blocker(blockers, {"step": None, "op": "overlap", "reason": "accumulated program overlap is non-finite"})

    if blockers:
        return {"canTile": False, "overlap": None, "blockers": blockers, "stepRadii": step_radii}
    return {"canTile": True, "overlap": math.ceil(max_overlap), "blockers": [], "stepRadii": step_radii}


def _unavailable_scene_compiler(_program):
    raise RuntimeError("scene() compilation failed")


def bundle_effects() -> dict:
    from noisemaker_cpu import renderer

    effects = renderer._meta().get("effects")
    return effects if _is_record(effects) else {}


def _default_get_effect(name):
    return bundle_effects().get(name)


_SURFACE_KIND_BY_PREFIX = {
    "o": "output",
    "vol": "vol",
    "geo": "geo",
    "xyz": "xyz",
    "vel": "vel",
    "rgba": "rgba",
    "mesh": "mesh",
}


def _surface_ref_from_binding(binding):
    if isinstance(binding, str):
        return binding
    if isinstance(binding, (tuple, list)) and len(binding) == 2 and binding[0] == "surface":
        name = binding[1]
        if isinstance(name, str):
            for prefix in ("vol", "geo", "xyz", "vel", "rgba", "mesh"):
                if name.startswith(prefix):
                    return {"kind": _SURFACE_KIND_BY_PREFIX[prefix], "name": name}
            if name.startswith("o"):
                return {"kind": "output", "name": name}
            return {"kind": "source", "name": name}
    return binding


def _surface_object(name):
    if _is_record(name):
        return name
    if not isinstance(name, str):
        return name
    if _SURFACE_REF_PATTERN.match(name):
        prefix = name.rstrip("01234567")
        kind = "output" if prefix == "o" else _SURFACE_KIND_BY_PREFIX[prefix]
        return {"kind": kind, "name": name}
    if name == "none":
        return {"kind": "output", "name": "none"}
    return None


def _append_chain_steps(chain, steps, inline_temps):
    write = None
    write3d = None
    for step in steps:
        kind = step.get("kind")
        if kind == "effect":
            for inline in step.get("inlineChains") or []:
                sub = inline.get("chain") if _is_record(inline.get("chain")) else inline
                _append_chain_steps(chain, sub.get("steps") or [], inline_temps)
                surface = inline.get("surface")
                if isinstance(surface, str) and chain:
                    inline_temps[surface] = chain[-1]["temp"]
            temp = len(chain)
            args = dict(step.get("params") or {})
            for arg_name, binding in (step.get("surfaces") or {}).items():
                if (
                    isinstance(binding, (tuple, list))
                    and len(binding) == 2
                    and binding[0] == "surface"
                    and binding[1] in inline_temps
                ):
                    args[arg_name] = {"kind": "temp", "index": inline_temps[binding[1]]}
                    continue
                args[arg_name] = _surface_ref_from_binding(binding)
            chain.append({"temp": temp, "op": step.get("effect_id"), "args": args})
        elif kind == "write":
            write = _surface_object(step.get("surface"))
            if write is None:
                raise ValueError("write() requires a valid surface reference")
            temp = len(chain)
            chain.append(
                {
                    "temp": temp,
                    "op": "_write",
                    "builtin": True,
                    "args": {"tex": write},
                    "from": temp - 1 if temp else None,
                }
            )

        elif kind == "write3d":
            volume = step.get("volume")
            geometry = step.get("geometry")
            write3d = {
                "tex3d": {"kind": "vol" if str(volume).startswith("vol") else "tex3d", "name": volume},
                "geo": {"kind": "geo", "name": geometry},
            }
            temp = len(chain)
            chain.append(
                {
                    "temp": temp,
                    "op": "_write3d",
                    "builtin": True,
                    "args": write3d,
                    "from": temp - 1 if temp else None,
                }
            )
        elif kind == "read":
            temp = len(chain)
            chain.append(
                {"temp": temp, "op": "_read", "builtin": True, "args": {"tex": step.get("surface")}, "from": temp - 1}
            )
        elif kind == "read3d":
            temp = len(chain)
            chain.append(
                {
                    "temp": temp,
                    "op": "_read3d",
                    "builtin": True,
                    "args": {"tex3d": step.get("volume"), "geo": step.get("geometry")},
                    "from": temp - 1,
                }
            )
        elif kind == "scene":
            temp = len(chain)
            chain.append(
                {
                    "temp": temp,
                    "op": step.get("op") or "_scene.scene",
                    "scene": True,
                    "args": {"_ast": step.get("ast")},
                    "from": temp - 1,
                }
            )
    return write, write3d


def _chain_from_steps(steps):
    chain = []
    inline_temps = {}
    write, write3d = _append_chain_steps(chain, steps, inline_temps)
    plan = {"chain": chain, "final": chain[-1]["temp"] if chain else None, "write": write}
    if write3d is not None:
        plan["write3d"] = write3d
    return plan


def _compiled_from_plan(plan):
    plans = []
    for chain in plan.get("chains") or []:
        steps = chain.get("steps") or []
        plans.append(_chain_from_steps(steps))
    return {
        "plans": plans,
        "render": plan.get("render_surface"),
        "shaders": plan.get("shaders"),
        "diagnostics": plan.get("diagnostics") or [],
    }


def _default_compile(source):
    from noisemaker_cpu.dsl import compile_dsl

    return _compiled_from_plan(compile_dsl(source, bundle_effects()))


def _compile_program(source, options):
    opts = options if _is_record(options) else {}
    compile_fn = opts.get("compile") if callable(opts.get("compile")) else _default_compile
    return compile_fn(source)


def _infer_effect_tiling_restrictions(definition):
    return infer_effect_tiling_restrictions(definition)


_TEXTURE_MAP_FIELDS = ("textures", "textures3d")


def _normalize_passes_array(definition):
    passes = definition.get("passes")
    if isinstance(passes, list):
        return [item for item in passes if _is_record(item)]
    if not _is_record(passes):
        return []
    normalized = []
    for name, spec in passes.items():
        if not _is_record(spec):
            continue
        entry = dict(spec)
        if "name" not in entry:
            entry["name"] = name
        normalized.append(entry)
    return normalized


def _normalize_dim(value):
    return "screen" if value in ("full", "100%") else value


def _dim_specs_equal(left, right):
    if left == right:
        return True
    if _normalize_dim(left) == _normalize_dim(right):
        return True
    if _is_record(left) and _is_record(right):
        if sorted(left) != sorted(right):
            return False
        return all(_dim_specs_equal(left[key], right[key]) for key in sorted(left))
    return left == right


def _js_truthy(value: Any) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == value and value != 0
    if isinstance(value, str):
        return value != ""
    return True


def _viewport_covers_outputs(pass_spec, textures):
    viewport = pass_spec.get("viewport")
    if not viewport:
        return True
    if isinstance(viewport, str):
        return viewport in ("screen", "full", "100%")
    if not _is_record(viewport):
        return False
    if (viewport.get("x") if viewport.get("x") is not None else 0) != 0:
        return False
    if (viewport.get("y") if viewport.get("y") is not None else 0) != 0:
        return False
    width_spec = viewport.get("width") if viewport.get("width") is not None else viewport.get("w")
    height_spec = viewport.get("height") if viewport.get("height") is not None else viewport.get("h")
    if width_spec is None or height_spec is None:
        return False
    outputs = []
    for field in ("outputs", "storageTextures"):
        mapping = pass_spec.get(field)
        if _is_record(mapping):
            outputs.extend(mapping.values())
    if not outputs:
        return False
    for ref in outputs:
        if not isinstance(ref, str):
            return False
        spec = textures.get(ref)
        if not _is_record(spec):
            if not (_dim_specs_equal(width_spec, "screen") and _dim_specs_equal(height_spec, "screen")):
                return False
            continue
        spec_width = spec["width"] if "width" in spec else "screen"  # noqa: SIM401 - absent vs null
        spec_height = spec["height"] if "height" in spec else "screen"  # noqa: SIM401 - absent vs null
        if not (_dim_specs_equal(spec_width, width_spec) and _dim_specs_equal(spec_height, height_spec)):
            return False
    return True


def infer_effect_tiling_restrictions(effect_def):
    """Infer tiling restrictions from an effect definition's passes and textures."""
    reasons = []
    if not _is_record(effect_def):
        return {"requiresNone": False, "reasons": reasons}

    textures = effect_def.get("textures") if _is_record(effect_def.get("textures")) else {}
    textures3d = effect_def.get("textures3d") if _is_record(effect_def.get("textures3d")) else {}
    passes = _normalize_passes_array(effect_def)

    persistent_names = set()
    for texture_map in (textures, textures3d):
        for texture_name, spec in texture_map.items():
            if _is_record(spec) and spec.get("persistent") is True and texture_name not in persistent_names:
                persistent_names.add(texture_name)
                reasons.append(f"declares persistent texture '{texture_name}'")

    external_mesh = effect_def.get("externalMesh")
    if isinstance(external_mesh, str) and external_mesh:
        reasons.append(f"reads host-filled mesh geometry ('{external_mesh}')")

    global_refs = set()
    for texture_name in list(textures) + list(textures3d):
        if texture_name.startswith("global_"):
            global_refs.add(texture_name)
    for pass_spec in passes:
        for field in ("inputs", "outputs", "storageTextures"):
            mapping = pass_spec.get(field)
            if not _is_record(mapping):
                continue
            for ref in mapping.values():
                if isinstance(ref, str) and ref.startswith("global_"):
                    global_refs.add(ref)
    if global_refs:
        reasons.append(f"uses shared global state ({', '.join(sorted(global_refs))})")

    feedback_inputs = set()
    scatter_draw_modes = set()
    for pass_spec in passes:
        draw_mode = pass_spec.get("drawMode")
        if isinstance(draw_mode, str) and draw_mode and draw_mode != "quad":
            scatter_draw_modes.add(draw_mode)
        inputs = pass_spec.get("inputs")
        if _is_record(inputs):
            for ref in inputs.values():
                if ref in ("feedback", "selfTex"):
                    feedback_inputs.add(ref)
        for field in ("outputs", "storageTextures"):
            mapping = pass_spec.get(field)
            if not _is_record(mapping):
                continue
            for ref in mapping.values():
                if isinstance(ref, str) and ref.startswith("feedback_"):
                    feedback_inputs.add(ref)
    if feedback_inputs:
        reasons.append(f"reads previous-frame feedback ({', '.join(sorted(feedback_inputs))})")
    if scatter_draw_modes:
        reasons.append(f"uses full-frame geometry draw mode ({', '.join(sorted(scatter_draw_modes))})")

    all_textures = {**textures, **textures3d}
    reads = []
    writes = []
    definite = []
    for pass_spec in passes:
        outputs = []
        seen = set()
        for field in ("outputs", "storageTextures"):
            mapping = pass_spec.get(field)
            if not _is_record(mapping):
                continue
            for ref in mapping.values():
                if isinstance(ref, str) and ref not in seen:
                    seen.add(ref)
                    outputs.append(ref)
        inputs = set()
        input_map = pass_spec.get("inputs")
        if _is_record(input_map):
            for ref in input_map.values():
                if isinstance(ref, str):
                    inputs.add(ref)
        partial_viewport = bool(
            _js_truthy(pass_spec.get("viewport"))
            and not _js_truthy(pass_spec.get("clear"))
            and not _viewport_covers_outputs(pass_spec, all_textures)
        )
        draw_mode = pass_spec.get("drawMode")
        partial = bool(
            (isinstance(draw_mode, str) and draw_mode and draw_mode != "quad")
            or _js_truthy(pass_spec.get("blend"))
            or partial_viewport
        )
        if partial:
            for key in outputs:
                inputs.add(key)
        reads.append(inputs)
        writes.append(outputs)
        definite.append(not _js_truthy(pass_spec.get("conditions")) and not partial)

    definitely_written = set()
    written = set()
    read_before_write = set()
    for index in range(len(passes)):
        for key in reads[index]:
            if key not in definitely_written:
                read_before_write.add(key)
        for key in writes[index]:
            written.add(key)
            if definite[index]:
                definitely_written.add(key)

    frame_history_keys = sorted(
        key for key in read_before_write if key in written and not key.startswith("global_") and key != "outputTex"
    )
    if frame_history_keys:
        reasons.append(f"reads previous-frame internal state ({', '.join(frame_history_keys)})")

    return {"requiresNone": len(reasons) > 0, "reasons": reasons}
