"""Compile a parsed DSL program into a render plan — port of noisemaker-cpu
src/dsl/compiler.js.

Resolves each call against the effect catalog (metadata.json), merges `let`
partials, evaluates value expressions/bindings, and lowers every chain into a
flat list of read/write/effect steps. Effect steps split arguments into value
params (handed to render_effect, which coerces + fills defaults) and surface
bindings (param name -> "@current" or ("surface", oN)), applying each surface
param's own default ("inputTex"/"none") exactly as the JS engine does.
"""

from __future__ import annotations

import math
import re
import sys

from .. import legacy_1x as _legacy_1x
from ..automation import MAX_AUTOMATION_DEPTH, is_automation_value
from ..camera_contract import CAMERA_FIELDS, default_program_camera
from ..runtime import f32
from .error import DslError
from .migration_entries import is_valid_draw_origin
from .parser import parse_dsl

_ELEMENT_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _ieee_divide(left, right):
    left_f = float(left)
    right_f = float(right)
    if right_f != 0.0:
        return left_f / right_f
    if math.isnan(left_f) or math.isnan(right_f) or left_f == 0.0:
        return float("nan")
    neg = math.copysign(1.0, left_f) * math.copysign(1.0, right_f) < 0.0
    return float("-inf") if neg else float("inf")


def _is_surface(value):
    return isinstance(value, dict) and value.get("kind") == "surface"


# Mirrors upstream std_enums.js oscKind (sine..noise2d; noise/noise1d alias kind 5,
# noise2d is the two-stage periodic noise).
_OSC_KINDS = {"sine": 0, "tri": 1, "saw": 2, "sawInv": 3, "square": 4, "noise": 5, "noise1d": 5, "noise2d": 6}
_OSC_PARAM_ORDER = ["type", "min", "max", "speed", "offset", "seed"]
_UNSUPPORTED_INPUT = object()
_VALUE_CALLS = {"osc", "midi", "audio"}


def _clamp01(value):
    return max(0.0, min(1.0, value))


def _compile_oscillator(call, bindings, depth, resolving=None):
    """Compiles an `osc(...)` value-position call into the automation value shape
    the runtime evaluator consumes ({type: 'Oscillator', oscType, min, max, speed,
    offset, seed}), mirroring upstream's parser transformOscInvocation plus the
    validator's compileAutomationDescriptor: positional args fill
    type/min/max/speed/offset/seed in order, kwargs select by name, every field
    defaults as upstream defaults, min/max clamp into [0,1], nested osc() fields
    are allowed, and the oscType resolves from an integer 0..6 or an oscKind name
    (bare or oscKind-qualified). Invalid programs throw DslError, as everywhere
    else in this compiler."""
    loc = call.get("loc")
    if depth > MAX_AUTOMATION_DEPTH:
        raise DslError(f"Automation nesting exceeds the maximum depth of {MAX_AUTOMATION_DEPTH}", loc)
    fields = {}
    if call["argMode"] == "named":
        for arg in call["args"]:
            if arg["name"] not in _OSC_PARAM_ORDER:
                raise DslError(
                    f"osc() unknown parameter '{arg['name']}'; valid: {', '.join(_OSC_PARAM_ORDER)}", loc
                )
            fields[arg["name"]] = arg["value"]
    else:
        for index, arg in enumerate(call["args"]):
            if index < len(_OSC_PARAM_ORDER):
                fields[_OSC_PARAM_ORDER[index]] = arg["value"]

    raw_type = (
        0
        if fields.get("type") is None
        else _evaluate_value(fields["type"], bindings, depth + 1, resolving)
    )
    if isinstance(raw_type, (int, float)) and not isinstance(raw_type, bool):
        if not (isinstance(raw_type, int) or (isinstance(raw_type, float) and raw_type.is_integer())) or not 0 <= raw_type <= 6:
            raise DslError("osc() type must resolve to a supported oscKind value (0-6)", loc)
        osc_type = int(raw_type)
    elif isinstance(raw_type, str):
        kind_name = raw_type[len("oscKind."):] if raw_type.startswith("oscKind.") else raw_type
        if kind_name not in _OSC_KINDS:
            raise DslError(f'osc() type must resolve to a supported oscKind value; got "{raw_type}"', loc)
        osc_type = _OSC_KINDS[kind_name]
    else:
        raise DslError("osc() type must resolve to a supported oscKind value", loc)

    def number_field(node, name, fallback, clamp):
        if node is None:
            return fallback
        value = _evaluate_value(node, bindings, depth + 1, resolving)
        if value is _UNSUPPORTED_INPUT:
            return fallback
        if is_automation_value(value):
            return value
        if value is True:
            return 1
        if value is False:
            return 0
        if not _is_number(value) or not math.isfinite(value):
            raise DslError(f"osc() {name} must be a number or a nested osc()", loc)
        return _clamp01(value) if clamp else value

    return {
        "type": "Oscillator",
        "oscType": osc_type,
        "min": number_field(fields.get("min"), "min", 0, True),
        "max": number_field(fields.get("max"), "max", 1, True),
        "speed": number_field(fields.get("speed"), "speed", 1, False),
        "offset": number_field(fields.get("offset"), "offset", 0, False),
        "seed": number_field(fields.get("seed"), "seed", 1, False),
    }


class _CompileScope(dict):
    def __init__(self, effects, search, *, legacy_1x=False):
        super().__init__()
        self.effects = effects
        self.search = search
        self.legacy_1x = legacy_1x
        self.pending = None
        self.inline_count = 0
        self.seen_ids = set()
        self.diagnostics = []
        # Names of the program's lets that a later statement declares. Reading one
        # before its let reports S003, as upstream's validator does.
        self.pending_names = None

    def compile_inline_chain(self, chain):
        compiled = _compile_chain(chain, self, self.search, self.effects, inline=True, legacy_1x=self.legacy_1x)
        surface = f"inline:{self.inline_count}"
        self.inline_count += 1
        self.pending.append({"surface": surface, "chain": compiled})
        return {"kind": "surface", "name": surface, "loc": chain["loc"]}


def _evaluate_value(value, bindings, osc_depth=0, resolving=None):
    if resolving is None:
        resolving = []
    if isinstance(value, list):
        return [_evaluate_value(item, bindings, osc_depth, resolving) for item in value]
    if not isinstance(value, dict):
        return value
    kind = value.get("kind")
    if kind == "surface":
        return value
    if kind == "Call":
        if value["name"] in {"midi", "audio"}:
            print(f"Warning: {value['name']}() is unsupported in CPU ports; real-time input is unavailable. Ignoring this unsupported input value.", file=sys.stderr)
            return _UNSUPPORTED_INPUT
        if value["name"] == "osc":
            return _compile_oscillator(value, bindings, osc_depth, resolving)
        raise DslError(f'Unsupported DSL value {kind} "{value["name"]}"', value.get("loc"))
    if kind == "identifier":
        name = value["name"]
        if name in bindings:
            binding = bindings[name]
            if binding["kind"] == "partial":
                raise DslError(f'Effect partial "{name}" cannot be used as a value', value.get("loc"))
            if binding["kind"] == "alias":
                return binding["name"]
            # A value binding resolves lazily at its first use. Statement order
            # (upstream 9cc041d0) makes a chain see only lets declared at or before
            # its own index, so a name declared by a later let is pending here and
            # reading it reports S003, as upstream does.
            if binding["resolved"]:
                return binding["value"]
            if name in resolving:
                raise DslError(f"Automation cycle detected: {' -> '.join([*resolving, name])}", value.get("loc"))
            binding["value"] = _evaluate_value(binding["expr"], bindings, osc_depth, [*resolving, name])
            binding["resolved"] = True
            return binding["value"]
        if bindings.pending_names is not None and name in bindings.pending_names:
            raise DslError(f"Variable used before assignment: '{name}'", value.get("loc"))
        return name
    if kind == "vector":
        components = [_evaluate_value(item, bindings, 0, resolving) for item in value["values"]]
        width = value["width"]
        if len(components) != width:
            raise DslError(f"vec{width} requires {width} numeric values", value.get("loc"))
        for item in components:
            if _is_number(item):
                continue
            if width == 3 and (is_automation_value(item) or item is _UNSUPPORTED_INPUT):
                continue
            raise DslError(f"vec{width} requires {width} numeric values", value.get("loc"))
        return components
    if kind == "unary":
        operand = _evaluate_value(value["argument"], bindings, 0, resolving)
        if not _is_number(operand):
            raise DslError("Unary arithmetic requires a number", value.get("loc"))
        return -operand if value["operator"] == "-" else operand
    if kind == "binary":
        left = _evaluate_value(value["left"], bindings, 0, resolving)
        right = _evaluate_value(value["right"], bindings, 0, resolving)
        if not _is_number(left) or not _is_number(right):
            raise DslError("Arithmetic requires numeric values", value.get("loc"))
        operator = value["operator"]
        if operator == "+":
            return left + right
        if operator == "-":
            return left - right
        if operator == "*":
            return left * right
        return _ieee_divide(left, right)
    if kind == "Chain" and bindings.pending is not None:
        return bindings.compile_inline_chain(value)
    raise DslError(f"Unsupported DSL value {kind}", value.get("loc"))


def _resolve_args(args, bindings):
    return [{**arg, "value": _evaluate_value(arg["value"], bindings)} for arg in args]


def _merge_args(stored, call):
    if not stored["argMode"]:
        return {**call, "name": stored["name"]}
    if not call["argMode"]:
        return {**stored, "loc": call["loc"]}
    if stored["argMode"] != call["argMode"]:
        raise DslError("Partial and call arguments must use the same named or positional form", call["loc"])
    if stored["argMode"] == "positional":
        return {**call, "name": stored["name"], "args": [*stored["args"], *call["args"]]}
    merged = {arg["name"]: arg for arg in stored["args"]}
    for arg in call["args"]:
        merged[arg["name"]] = arg
    return {**call, "name": stored["name"], "args": list(merged.values()), "argMode": "named"}


def _merge_partial(stored, call):
    merged = _merge_args(stored, call)
    namespace = call.get("namespace", stored.get("namespace"))
    if namespace:
        merged["namespace"] = namespace
    else:
        merged.pop("namespace", None)
    return merged


def _volume_references(call):
    if call["argMode"] != "positional" or len(call["args"]) != 2:
        return None
    names = []
    for arg in call["args"]:
        value = arg["value"]
        if not isinstance(value, dict) or value.get("kind") not in {"surface", "identifier"}:
            return None
        if value["kind"] == "identifier" and "." in value["name"]:
            return None
        names.append(value["name"])
    return names


def _read3d_references(call):
    if call["argMode"] == "named":
        named = {arg["name"]: arg for arg in call["args"]}
        if "tex3d" not in named or "geo" not in named:
            return None
        return _volume_references({"argMode": "positional", "args": [named["tex3d"], named["geo"]]})
    return _volume_references(call)


def _resolve_effect(func, search, effects):
    for namespace in search:
        effect_id = f"{namespace}/{func}"
        if effect_id in effects:
            return effect_id
    return None


def _surface_marker(value, name, loc):
    """Lower a surface argument (or a param's own default) to an evaluator
    binding: None means leave unbound (a blank 1x1, matching JS emptySurface),
    "@current" binds the chain's current image, ("surface", oN) a named surface."""
    if value is None or value == "none":
        return None
    if value == "inputTex":
        return "@current"
    if _is_surface(value):
        return ("surface", value["name"])
    raise DslError(f'Parameter "{name}" must be a surface reference', loc)


def _member_enum_root(pspec):
    prefix = pspec.get("enumPath") or pspec.get("enum")
    if isinstance(prefix, str) and prefix:
        return prefix.split(".", 1)[0]
    default = pspec.get("default")
    if isinstance(default, str) and "." in default:
        return default.split(".", 1)[0]
    return None


def _is_enum_identifier(node, bindings, seen=None):
    if not isinstance(node, dict) or node.get("kind") != "identifier":
        return False
    name = node["name"]
    if name not in bindings:
        return True
    if seen is None:
        seen = set()
    if name in seen:
        return False
    seen.add(name)
    binding = bindings[name]
    return binding["kind"] == "value" and _is_enum_identifier(binding["expr"], bindings, seen)


def _normalize_effect_detailed(effect_id, spec, args, bindings=None, raw_args=None):
    """Map a call's arguments onto the effect's params, splitting value params
    (handed to render_effect) from surface bindings.

    Unlike the JS EffectDefinition.normalizeArguments, this does NOT validate
    value type/range/enum-membership here; render_effect's _coerce performs the
    coercion (and fills defaults). Consequence: the Python DSL accepts a superset
    of what the JS engine rejects — e.g. an out-of-range number, a non-integer
    for an int param, or a bool for a float param will render here where JS
    throws. Byte-parity for VALID programs is unaffected (coercion matches); only
    the rejection of malformed programs is more lenient. Unknown parameter NAMES
    are still rejected (below), matching JS.
    """
    param_specs = spec["params"]
    param_names = list(param_specs.keys())
    # Deprecated parameter aliases (mirroring the JS EffectDefinition): a named
    # argument using an old name resolves to the canonical name — an alias
    # present without its canonical name migrates the value; with both present
    # the canonical name wins; the alias is always consumed.
    aliases = spec.get("paramAliases") or {}
    named = len(args) > 0 and args[0]["name"] is not None
    params = {}
    surfaces = {}
    provided = set()
    alias_migrated = set()
    element_id = None
    if named:
        canonical_supplied = {arg["name"] for arg in args if arg["value"] is not _UNSUPPORTED_INPUT and arg["name"] is not None}
    for index, arg in enumerate(args):
        supplied = arg["name"] if named else (param_names[index] if index < len(param_names) else None)
        if named and supplied == "_id":
            value = arg["value"]
            if not isinstance(value, str) or not _ELEMENT_ID_RE.match(value):
                raise DslError('S001: Parameter "_id" must match ^[A-Za-z][A-Za-z0-9_]*$', arg["loc"])
            seen_ids = getattr(bindings, "seen_ids", None)
            if seen_ids is not None and value in seen_ids:
                diagnostics = getattr(bindings, "diagnostics", None)
                if isinstance(diagnostics, list):
                    diagnostics.append(
                        {
                            "code": "S010",
                            "severity": "warning",
                            "message": f'Duplicate _id "{value}" in program; using positional state key',
                            "loc": arg["loc"],
                        }
                    )
                continue
            if seen_ids is not None:
                seen_ids.add(value)
            element_id = value
            continue
        if named and supplied == "_drawOp":
            origin = arg["value"]
            if not isinstance(origin, str) or not origin:
                raise DslError("S001: _drawOp must be a literal string naming a migrated effect op", arg["loc"])
            if not is_valid_draw_origin(origin, effect_id.replace("/", ".")):
                raise DslError(
                    f"S001: _drawOp '{origin}' is not a recorded migration origin for '{effect_id.replace('/', '.')}'",
                    arg["loc"],
                )
            continue
        name = aliases.get(supplied, supplied) if named else supplied
        if not name or name not in param_specs:
            bad = supplied if supplied else f"argument {index + 1}"
            raise DslError(f'Unknown parameter "{bad}" for {effect_id}; accepted: {", ".join(param_names)}', arg["loc"])
        if named and supplied != name:
            # The alias is always consumed. As upstream's aliasWarned set
            # does, only the first defined hit of an alias name warns and
            # carries its value — a repeated alias after that hit is
            # consumed without migrating again — and the canonical name
            # wins when it is also supplied directly.
            if arg["value"] is _UNSUPPORTED_INPUT or supplied in alias_migrated:
                continue
            alias_migrated.add(supplied)
            print(f"param '{supplied}' is deprecated, use '{name}' instead. Aliases will be removed on 2028-06-01.", file=sys.stderr)
            if name in canonical_supplied:
                continue
        if arg["value"] is _UNSUPPORTED_INPUT:
            continue
        provided.add(name)
        pspec = param_specs[name]
        if pspec.get("type") == "surface":
            marker = _surface_marker(arg["value"], name, arg["loc"])
            if marker is not None:
                surfaces[name] = marker
        else:
            value = arg["value"]
            if pspec.get("type") == "vec3" and isinstance(value, list) and any(
                item is _UNSUPPORTED_INPUT for item in value
            ):
                default_vec = pspec.get("default")
                value = [
                    (default_vec[idx] if isinstance(default_vec, (list, tuple)) and idx < len(default_vec) else 0)
                    if item is _UNSUPPORTED_INPUT
                    else item
                    for idx, item in enumerate(value)
                ]
            if pspec.get("type") == "member" and bindings is not None and isinstance(value, str):
                enum_root = _member_enum_root(pspec)
                raw_val = raw_args[index]["value"] if raw_args is not None and index < len(raw_args) else None
                if enum_root and enum_root in bindings and _is_enum_identifier(raw_val, bindings):
                    value = 0
            params[name] = value
    for name, pspec in param_specs.items():
        if pspec.get("type") == "surface" and name not in provided and "default" in pspec:
            marker = _surface_marker(pspec["default"], name, None)
            if marker is not None:
                surfaces[name] = marker
        elif pspec.get("type") == "member" and name not in provided and bindings is not None:
            enum_root = _member_enum_root(pspec)
            if enum_root and enum_root in bindings:
                params[name] = 0
    return params, surfaces, provided, element_id


def _normalize_effect(effect_id, spec, args, bindings=None, raw_args=None):
    params, surfaces, _provided, _element_id = _normalize_effect_detailed(effect_id, spec, args, bindings, raw_args)
    return params, surfaces


def _first_unset_input(spec, provided, kinds):
    for pname, pspec in (spec.get("params") or {}).items():
        if pspec.get("type") in kinds and pname not in provided:
            return pname
    return None


def _compile_chain(chain, bindings, search, effects, inline=False, legacy_1x=False):
    steps = []
    has_image = False
    has_volume = False
    starts_with_generator = False
    open_loop = None
    calls = [
        call
        for element in chain["calls"]
        for call in (element["body"] if element.get("kind") == "Subchain" else [element])
    ]
    for index, raw_call in enumerate(calls):
        call = raw_call
        binding = bindings.get(call["name"])
        if binding is not None:
            if binding["kind"] == "alias":
                call = {**call, "name": binding["name"]}
            elif binding["kind"] == "partial":
                call = _merge_partial(binding["call"], call)
            else:
                namespaces = [call["namespace"]] if call.get("namespace") else search
                is_builtin = not call.get("namespace") and call["name"] in {"read", "write", "write3d", "read3d"}
                if not is_builtin and _resolve_effect(call["name"], namespaces, effects) is None:
                    raise DslError(f'Binding "{call["name"]}" is not callable', call["loc"])
        outer_pending = bindings.pending
        bindings.pending = []
        try:
            args = _resolve_args(call["args"], bindings)
        finally:
            inline_chains = bindings.pending
            bindings.pending = outer_pending
        if call["name"] == "read":
            if index != 0 or len(args) != 1 or not _is_surface(args[0]["value"]):
                raise DslError("read(surface) must begin a chain", call["loc"])
            steps.append({"kind": "read", "surface": args[0]["value"]["name"], "loc": call["loc"]})
            has_image = True
            continue
        if call["name"] == "write":
            if open_loop is not None:
                raise DslError("loopBegin must be closed by loopEnd before write", call["loc"])
            if not has_image or len(args) != 1 or not _is_surface(args[0]["value"]):
                raise DslError("write(surface) requires a current image", call["loc"])
            steps.append({"kind": "write", "surface": args[0]["value"]["name"], "loc": call["loc"]})
            continue
        if call["name"] == "write3d":
            if index == 0:
                raise DslError("Expected effect or IO function name", call["loc"])
            if open_loop is not None:
                raise DslError("loopBegin must be closed by loopEnd before write", call["loc"])
            references = _volume_references(call)
            if not references:
                raise DslError("Expected surface reference", call["loc"])
            steps.append({"kind": "write3d", "volume": references[0], "geometry": references[1], "loc": call["loc"]})
            continue
        references = _read3d_references(call) if call["name"] == "read3d" and index == 0 else None
        if references:
            steps.append({"kind": "read3d", "volume": references[0], "geometry": references[1], "loc": call["loc"]})
            has_volume = True
            continue
        namespaces = [call["namespace"]] if call.get("namespace") else search
        effect_id = _resolve_effect(call["name"], namespaces, effects)
        if effect_id is None:
            raise DslError(f'Unknown effect "{call["name"]}" in search namespaces {", ".join(namespaces)}', call["loc"])
        spec = effects[effect_id]
        domain = spec.get("domain", "image")
        inline_starter = False
        received_image = has_image
        received_volume = has_volume
        if domain == "volume-generator":
            if index != 0 and not (spec.get("iterated") and has_volume):
                if legacy_1x or spec.get("starter") is False:
                    raise DslError(f"Generator {effect_id} must begin a chain", call["loc"])
                inline_starter = True
            if index == 0:
                starts_with_generator = True
            has_volume = True
        elif domain == "volume-filter":
            if not has_volume:
                raise DslError(f"volume filter {effect_id} requires a volume input", call["loc"])
        elif domain == "volume-renderer":
            if not has_volume:
                raise DslError(f"volume renderer {effect_id} requires a volume input", call["loc"])
            has_image = True
        elif domain == "loop-begin":
            if not has_image:
                raise DslError(f"{effect_id} requires a current image", call["loc"])
            if open_loop is not None:
                raise DslError("nested loopBegin regions are not supported", call["loc"])
            open_loop = call["loc"]
        elif domain == "loop-end":
            if open_loop is None:
                raise DslError("loopEnd has no matching loopBegin", call["loc"])
            if not has_image:
                raise DslError(f"{effect_id} requires a current image", call["loc"])
            open_loop = None
        elif spec["kind"] == "generator" or spec.get("starter") is True:
            if index != 0:
                if legacy_1x or spec.get("starter") is False:
                    raise DslError(f"Generator {effect_id} must begin a chain", call["loc"])
                inline_starter = True
            else:
                starts_with_generator = True
            has_image = True
        elif not has_image:
            passes = spec["passes"] if isinstance(spec["passes"], list) else list((spec["passes"] or {}).values())
            requires_input_tex = any("inputTex" in (p.get("inputs") or {}).values() for p in passes)
            if requires_input_tex:
                raise DslError(
                    f"{spec['kind']} {effect_id} requires an input; begin with a generator or read(oN)",
                    call["loc"],
                )
            has_image = True
        params, surfaces, provided, element_id = _normalize_effect_detailed(
            effect_id, spec, args, bindings, call["args"]
        )
        if inline_starter:
            if received_image:
                target_input = _first_unset_input(spec, provided, {"surface"})
                if target_input is not None:
                    surfaces[target_input] = "@current"
            elif received_volume:
                target_input = _first_unset_input(spec, provided, {"volume", "geometry"})
                if target_input is not None:
                    surfaces[target_input] = "@current"
        step = {"kind": "effect", "effect_id": effect_id, "params": params, "surfaces": surfaces, "loc": call["loc"]}
        if provided:
            step["explicit_params"] = sorted(provided)
        if inline_starter:
            step["inline_starter"] = True
        if element_id is not None:
            step["element_id"] = element_id
            step["state_key"] = f"id_{element_id}@{effect_id.replace('/', '.')}"
        if inline_chains:
            step["inlineChains"] = inline_chains
        steps.append(step)
    if open_loop is not None:
        raise DslError("loopBegin must be closed by loopEnd before the chain ends", open_loop)
    if not inline and starts_with_generator and (not steps or steps[-1]["kind"] not in {"write", "write3d"}):
        raise DslError("Generator chain must end with write(oN)", chain["loc"])
    return {"steps": steps, "loc": chain["loc"]}


def _alias_binding(value, bindings):
    if not isinstance(value, dict) or value.get("kind") != "identifier" or "." in value["name"]:
        return None
    bound = bindings.get(value["name"])
    if bound is not None:
        return bound if bound["kind"] in {"partial", "alias"} else None
    if _resolve_effect(value["name"], bindings.search, bindings.effects):
        return {"kind": "alias", "name": value["name"]}
    return None


def _declare_binding(binding, bindings):
    """Declares one let. Statement order (upstream 9cc041d0): a chain sees only the
    lets declared at or before its own statement index; a later `let` of the same
    name reassigns it for later statements; reading a pending name reports S003.
    A bare identifier value must name something resolvable now (an earlier
    binding, an alias, or an effect), as upstream's declareVar requires."""
    value = binding["value"]
    if isinstance(value, dict) and value.get("kind") == "Call" and value.get("name") not in _VALUE_CALLS:
        # A partial keeps its call unresolved. Its arguments resolve where it is
        # called, as upstream's validator substitutes a symbol at each use.
        bindings[binding["name"]] = {"kind": "partial", "call": value}
        return
    alias = _alias_binding(value, bindings)
    if alias is not None:
        bindings[binding["name"]] = alias
        return
    if (
        isinstance(value, dict)
        and value.get("kind") == "identifier"
        and "." not in value["name"]
        and value["name"] not in bindings
        and not _resolve_effect(value["name"], bindings.search, bindings.effects)
    ):
        raise DslError(f"Variable used before assignment: '{value['name']}'", value.get("loc"))
    bindings[binding["name"]] = {"kind": "value", "expr": value, "resolved": False, "value": None}


def _overlay_user_effects(edition_effects, caller_effects):
    if not isinstance(caller_effects, dict) or caller_effects is edition_effects:
        return edition_effects
    user_entries = {
        key: value
        for key, value in caller_effects.items()
        if (isinstance(key, str) and (key.startswith("user/") or key.startswith("user.")))
        or (isinstance(value, dict) and value.get("namespace") == "user")
    }
    if not user_entries:
        return edition_effects
    merged = dict(edition_effects)
    merged.update(user_entries)
    return merged


def _default_compiled_camera():
    return {"source": "default", "fields": default_program_camera(), "bound": []}


def _compile_program_camera_call(call, bindings):
    for arg in call["args"]:
        if arg["name"] is None:
            raise DslError("camera() takes keyword arguments only", arg.get("loc") or call.get("loc"))
        if arg["name"] not in CAMERA_FIELDS:
            raise DslError(
                f"camera() has no keyword '{arg['name']}'; valid: {', '.join(CAMERA_FIELDS)}",
                arg.get("loc") or call.get("loc"),
            )
    kwargs = {arg["name"]: arg for arg in call["args"]}
    fields = {}
    bound = []

    def loc_of(name):
        arg = kwargs.get(name)
        if not arg:
            return call.get("loc")
        val = arg.get("value")
        return (val.get("loc") if isinstance(val, dict) else None) or arg.get("loc") or call.get("loc")

    for name, spec in CAMERA_FIELDS.items():
        arg = kwargs.get(name)
        if arg is None:
            fields[name] = list(spec["default"]) if spec["type"] == "vec3" else spec["default"]
            continue
        loc = loc_of(name)
        if spec["type"] == "vec3":
            value = _evaluate_value(arg["value"], bindings, 0)
            if value is _UNSUPPORTED_INPUT or is_automation_value(value):
                raise DslError(
                    f"camera() {name} takes three components; bind a component, as in vec3(0, osc(), 0)",
                    loc,
                )
            if not isinstance(value, list) or len(value) != 3:
                raise DslError(f"{name} must contain exactly 3 values", loc)
            components = []
            for idx, comp in enumerate(value):
                if comp is _UNSUPPORTED_INPUT:
                    components.append(spec["default"][idx])
                elif (_is_number(comp) and math.isfinite(comp)) or is_automation_value(comp):
                    components.append(comp)
                else:
                    raise DslError(
                        f"{name} must contain finite numbers, or osc(), midi() or audio() components",
                        loc,
                    )
            fields[name] = components
            if any(is_automation_value(c) for c in components):
                bound.append(name)
        else:
            value = _evaluate_value(arg["value"], bindings, 0)
            if value is _UNSUPPORTED_INPUT:
                fields[name] = spec["default"]
                continue
            if is_automation_value(value):
                fields[name] = value
                bound.append(name)
                continue
            if not _is_number(value) or not math.isfinite(value):
                raise DslError(f"{name} must be a finite number", loc)
            fields[name] = value

    def is_literal(name):
        return name not in bound

    if is_literal("fov") and not (0 < fields["fov"] <= 179):
        raise DslError("fov must be between 0 and 179 degrees", loc_of("fov"))
    if is_literal("height") and not (fields["height"] > 0):
        raise DslError("height must be greater than zero", loc_of("height"))
    if is_literal("near") and not (fields["near"] > 0):
        raise DslError("near must be greater than zero", loc_of("near"))
    if is_literal("far") and not (fields["far"] > 0):
        raise DslError("far must be greater than zero", loc_of("far"))
    if is_literal("near") and is_literal("far") and not (fields["far"] > fields["near"]):
        raise DslError("far must be greater than near", loc_of("far" if "far" in kwargs else "near"))
    if is_literal("pos") and is_literal("target") and all(
        f32(fields["pos"][i]) == f32(fields["target"][i]) for i in range(3)
    ):
        raise DslError(
            "camera() pos must not equal its target",
            loc_of("pos" if "pos" in kwargs else "target"),
        )
    return {"source": "statement", "fields": fields, "bound": bound}


def _assign_plan_media_steps(chains, effects):
    """Assign upstream-ordered stepIndex, mediaTextureId, mediaSteps, and
    elementKeys across compiled chains, mirroring noisemaker-for-cpu
    src/runtime/state-scope.js:144-303."""
    element_keys = {}
    media_steps = []
    next_step_index = 0

    def visit_chain(chain):
        nonlocal next_step_index
        for step in chain["steps"]:
            for inline in step.get("inlineChains") or ():
                visit_chain(inline["chain"])
            step_index = next_step_index
            next_step_index += 1
            if step.get("kind") != "effect":
                continue
            step["stepIndex"] = step_index
            effect_id = step["effect_id"]
            spec = effects.get(effect_id) or {}
            op = effect_id.replace("/", ".")
            element_id = step.get("element_id")
            state_key = step.get("state_key")
            ext_tex = spec.get("externalTexture")
            media_texture_id = None
            if ext_tex:
                media_texture_id = (
                    f"{state_key}_{ext_tex}"
                    if state_key is not None
                    else f"{ext_tex}_step_{step_index}"
                )
                step["mediaTextureId"] = media_texture_id
                entry = {
                    "stepIndex": step_index,
                    "op": op,
                    "textureId": media_texture_id,
                    "externalTexture": ext_tex,
                }
                if state_key is not None:
                    entry["stateKey"] = state_key
                    entry["id"] = element_id
                media_steps.append(entry)
            if state_key is not None and element_id is not None:
                ek = {"op": op, "key": state_key}
                if media_texture_id is not None:
                    ek["mediaTextureId"] = media_texture_id
                element_keys[element_id] = ek

    for chain in chains:
        visit_chain(chain)
    return element_keys, media_steps


def compile_dsl(source, effects, options=None):
    opts = options or {}
    ast = parse_dsl(source, opts)
    if len(ast["search"]) == 0:
        raise DslError("Missing required search directive", ast["loc"])

    shaders = ast.get("shaders")
    legacy_1x = bool(shaders and shaders["version"].split(".")[0] == "1")
    active_effects = effects
    shaders_edition = None
    if shaders is not None:
        ver = shaders["version"] if isinstance(shaders, dict) else shaders
        provider = opts["legacy_shaders_provider"] if "legacy_shaders_provider" in opts else _legacy_1x._DEFAULT
        edition = _legacy_1x.resolve(ver, provider=provider)
        if edition is None:
            raise DslError(
                f"Legacy 1.x shader edition '{ver}' is unavailable; supply a bundled or custom 1.x provider",
                ast["loc"],
            )
        active_effects = _overlay_user_effects(edition["effects"], effects)
        shaders_edition = {
            "requested_version": edition["requested_version"],
            "resolved_version": edition["resolved_version"],
            "revision": edition["revision"],
            "source_manifest_digest": edition["source_manifest_digest"],
            "precision": edition["precision"],
        }

    bindings = _CompileScope(active_effects, ast["search"], legacy_1x=legacy_1x)
    camera_statements = ast.get("cameraStatements") or []
    next_binding = 0
    next_camera = 0
    compiled_camera = None
    first_camera_loc = None

    def declare_bindings_count(count):
        nonlocal next_binding
        while next_binding < len(ast["bindings"]) and next_binding < count:
            _declare_binding(ast["bindings"][next_binding], bindings)
            next_binding += 1

    def declare_through(chain_index):
        nonlocal next_binding
        while next_binding < len(ast["bindings"]) and getattr(ast["bindings"][next_binding], "planIndex", 0) <= chain_index:
            _declare_binding(ast["bindings"][next_binding], bindings)
            next_binding += 1

    def declare_cameras_before(chain_index):
        nonlocal next_camera, compiled_camera, first_camera_loc
        while next_camera < len(camera_statements) and getattr(camera_statements[next_camera], "planIndex", 0) <= chain_index:
            stmt = camera_statements[next_camera]
            next_camera += 1
            declare_bindings_count(getattr(stmt, "varsBefore", 0))
            bindings.pending_names = {binding["name"] for binding in ast["bindings"][next_binding:]}
            try:
                call = stmt["calls"][0]
                if first_camera_loc is not None:
                    where = f" (line {first_camera_loc['line']}, column {first_camera_loc['column']})"
                    raise DslError(
                        f"A program has one camera: this camera() is a second declaration; the first is earlier{where}",
                        call.get("loc"),
                    )
                first_camera_loc = call.get("loc")
                compiled_camera = _compile_program_camera_call(call, bindings)
            finally:
                bindings.pending_names = None

    chains = []
    for chain_index, chain in enumerate(ast["chains"]):
        declare_cameras_before(chain_index)
        declare_through(chain_index)
        # pendingNames covers the whole chain compile, including inline chains:
        # every argument position reports a pending read, as upstream does.
        bindings.pending_names = {binding["name"] for binding in ast["bindings"][next_binding:]}
        try:
            chains.append(_compile_chain(chain, bindings, ast["search"], active_effects, legacy_1x=legacy_1x))
        finally:
            bindings.pending_names = None
    declare_cameras_before(float("inf"))
    declare_through(float("inf"))

    last_written = None
    for chain in chains:
        for step in chain["steps"]:
            if step["kind"] == "write":
                last_written = step["surface"]
    render_surface = ast["render"]["name"] if ast["render"] else last_written
    if not render_surface:
        raise DslError("No render surface specified and no write() found - add render(oN) or write(oN)", ast["loc"])

    element_keys, media_steps = _assign_plan_media_steps(chains, active_effects)

    plan = {
        "search": list(ast["search"]),
        "shaders": shaders,
        "migration": ast["migration"]["value"] if ast.get("migration") else None,
        "camera": compiled_camera if compiled_camera is not None else _default_compiled_camera(),
        "legacy_1x": legacy_1x,
        "chains": chains,
        "render_surface": render_surface,
        "diagnostics": list(bindings.diagnostics),
        "mediaSteps": media_steps,
    }
    if element_keys:
        plan["elementKeys"] = element_keys
    if shaders_edition is not None:
        plan["shaders_edition"] = shaders_edition
    return plan
