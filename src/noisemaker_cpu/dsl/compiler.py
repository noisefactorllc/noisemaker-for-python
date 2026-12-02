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

from ..automation import MAX_AUTOMATION_DEPTH, is_automation_value
from .error import DslError
from .parser import _HexColor, parse_dsl


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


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
    def __init__(self, effects, search):
        super().__init__()
        self.effects = effects
        self.search = search
        self.pending = None
        self.inline_count = 0
        # Names of the program's lets that a later statement declares. Reading one
        # before its let reports S003, as upstream's validator does.
        self.pending_names = None

    def compile_inline_chain(self, chain):
        compiled = _compile_chain(chain, self, self.search, self.effects, inline=True)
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
        if len(components) != value["width"] or any(not _is_number(item) for item in components):
            raise DslError(f"vec{value['width']} requires {value['width']} numeric values", value.get("loc"))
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
        if right == 0:
            # Upstream numbers are IEEE doubles: x/0 is +/-Infinity and 0/0 is
            # NaN, with -0 keeping the divisor's sign. Python raises instead.
            if left == 0 or (isinstance(left, float) and math.isnan(left)):
                return math.nan
            return math.copysign(math.inf, math.copysign(1.0, left) * math.copysign(1.0, right))
        return left / right
    if kind == "Chain" and bindings.pending is not None:
        return bindings.compile_inline_chain(value)
    raise DslError(f"Unsupported DSL value {kind}", value.get("loc"))


def _bound_expression(value, bindings):
    """Follow value aliases without evaluating unused values or compiling chains."""
    seen = set()
    while isinstance(value, dict) and value.get("kind") == "identifier":
        name = value["name"]
        binding = bindings.get(name)
        if name in seen or not binding or binding["kind"] != "value":
            break
        seen.add(name)
        value = binding["expr"]
    return value


def _json_clone_number(value):
    if value == 0:
        return 0.0
    if not math.isfinite(value):
        return None
    return value


def _resolve_arg_value(node, bindings, value):
    if not _is_number(value):
        return value
    if math.isfinite(value) and not (value == 0 and math.copysign(1.0, value) < 0):
        return value
    if not isinstance(node, dict) or node.get("kind") != "identifier":
        return value
    binding = bindings.get(node["name"])
    if binding is None or binding["kind"] != "value":
        return value
    return _json_clone_number(value)


def _resolve_args(args, bindings, call, spec):
    resolved = []
    for index, arg in enumerate(args):
        value = _bound_expression(arg["value"], bindings)
        if (
            spec and isinstance(value, dict) and value.get("kind") == "Chain"
            and any(entry["kind"] != "Call" or entry["name"] in {"read", "read3d"} for entry in value["calls"])
        ):
            name = arg["name"] or list(spec["params"])[index]
            name = (spec.get("paramAliases") or {}).get(name, name)
            raise DslError(
                f"Chain for argument '{name}' in {call['name']}() may contain only effect calls",
                value["loc"], "S001",
            )
        resolved.append(
            {**arg, "value": _resolve_arg_value(arg["value"], bindings, _evaluate_value(arg["value"], bindings))}
        )
    return resolved


def _merge_args(stored, call):
    if not stored["argMode"]:
        return {**call, "name": stored["name"]}
    if not call["argMode"]:
        return {**stored, "loc": call["loc"]}
    args = [*stored["args"], *call["args"]]
    if stored["argMode"] == call["argMode"] == "positional":
        return {**call, "name": stored["name"], "args": args}
    positional = [arg for arg in args if arg["name"] is None]
    named = {arg["name"]: arg for arg in args if arg["name"] is not None}
    merged = {**call, "name": stored["name"], "args": [*positional, *named.values()],
              "argMode": "merged" if positional else "named"}
    # A keyword in the partial limits hex expansion to its earlier positional
    # slots. Metadata has no parameter slot and imposes no such limit.
    if positional and any(arg["name"] not in {None, "_id", "_skip"} for arg in stored["args"]):
        merged["colorSplatLimit"] = stored.get("colorSplatLimit", sum(arg["name"] is None for arg in stored["args"]))
    return merged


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


def _call_metadata(call):
    metadata = {}
    parameters = []
    for arg in call["args"]:
        name, value = arg["name"], arg["value"]
        if name == "_id":
            if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value):
                metadata["_id"] = value
            else:
                metadata.pop("_id", None)
        elif name == "_skip" and call["name"] in {"read", "read3d"}:
            if value is True:
                metadata["_skip"] = True
            else:
                metadata.pop("_skip", None)
        elif name != "_skip" or value is not False:
            parameters.append(arg)
    return {**call, "args": parameters}, metadata


def _effect_arguments(call, spec, bindings):
    """Assign positional slots before resolving expressions or compiling chains."""
    names = list(spec["params"])
    positional = [arg for arg in call["args"] if arg["name"] is None]
    named = [arg for arg in call["args"] if arg["name"] is not None]
    if len(positional) > len(names):
        func = call["name"]
        print(f"Too many positional arguments for {func}(): '{func}' takes {len(names)}", file=sys.stderr)
        positional = positional[:len(names)]
    if "r" in names:
        index = names.index("r")
        if (index < len(positional) and index < call.get("colorSplatLimit", math.inf)
                and spec["params"]["r"]["type"] != "color" and names[index:index + 3] == ["r", "g", "b"]):
            arg = positional[index]
            color = _bound_expression(arg["value"], bindings)
            if isinstance(color, _HexColor):
                # g and b consume their own indexed slots, even with a fourth argument.
                positional[index:index + 3] = [{**arg, "value": value} for value in color[:3]]
    if call["argMode"] == "merged":
        aliases = spec.get("paramAliases") or {}
        overridden = {aliases.get(arg["name"], arg["name"]) for arg in named}
        positional = [
            {**arg, "name": name} for name, arg in zip(names, positional, strict=False) if name not in overridden
        ]
    return [*positional, *named]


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


def _normalize_effect(effect_id, spec, args):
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
    if named:
        canonical_supplied = {arg["name"] for arg in args if arg["value"] is not _UNSUPPORTED_INPUT and arg["name"] is not None}
    for index, arg in enumerate(args):
        supplied = arg["name"] if named else (param_names[index] if index < len(param_names) else None)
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
            print(f"param '{supplied}' is deprecated, use '{name}' instead. Aliases will be removed on 2027-06-01.", file=sys.stderr)
            if name in canonical_supplied:
                continue
        if arg["value"] is _UNSUPPORTED_INPUT:
            continue
        provided.add(name)
        pspec = param_specs[name]
        if name == "r" and pspec.get("type") == "float" and isinstance(arg["value"], list):
            index_r = param_names.index("r")
            if param_names[index_r:index_r + 3] == ["r", "g", "b"]:
                raise DslError('Parameter "r" must be a finite number', arg["loc"])
        if pspec.get("type") == "surface":
            marker = _surface_marker(arg["value"], name, arg["loc"])
            if marker is not None:
                surfaces[name] = marker
        else:
            value = arg["value"]
            ptype = pspec.get("type")
            if ptype in ("bool", "boolean") and (value is None or _is_number(value)):
                value = value != 0
            elif ptype in ("member", "palette") and (
                value is None or (_is_number(value) and not math.isfinite(value))
            ):
                pass
            params[name] = value
    for name, pspec in param_specs.items():
        if pspec.get("type") == "surface" and name not in provided and "default" in pspec:
            marker = _surface_marker(pspec["default"], name, None)
            if marker is not None:
                surfaces[name] = marker
    return params, surfaces


def _compile_chain(chain, bindings, search, effects, inline=False):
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
                raise DslError(f'Binding "{call["name"]}" is not callable', call["loc"])
        call, metadata = _call_metadata(call)
        namespaces = [call["namespace"]] if call.get("namespace") else search
        effect_id = _resolve_effect(call["name"], namespaces, effects)
        spec = effects.get(effect_id)
        raw_args = _effect_arguments(call, spec, bindings) if spec else call["args"]
        outer_pending = bindings.pending
        bindings.pending = []
        try:
            args = _resolve_args(raw_args, bindings, call, spec)
        finally:
            inline_chains = bindings.pending
            bindings.pending = outer_pending
        if call["name"] == "read":
            if index != 0 or len(args) != 1 or not _is_surface(args[0]["value"]):
                raise DslError("read(surface) must begin a chain", call["loc"])
            steps.append({"kind": "read", **metadata, "surface": args[0]["value"]["name"], "loc": call["loc"]})
            has_image = True
            continue
        if call["name"] == "write":
            if open_loop is not None:
                raise DslError("loopBegin must be closed by loopEnd before write", call["loc"])
            if not has_image or len(args) != 1 or not _is_surface(args[0]["value"]):
                raise DslError("write(surface) requires a current image", call["loc"])
            steps.append({"kind": "write", **metadata, "surface": args[0]["value"]["name"], "loc": call["loc"]})
            continue
        if call["name"] == "write3d":
            if index == 0:
                raise DslError("Expected effect or IO function name", call["loc"])
            if open_loop is not None:
                raise DslError("loopBegin must be closed by loopEnd before write", call["loc"])
            references = _volume_references(call)
            if not references:
                raise DslError("Expected surface reference", call["loc"])
            steps.append({
                "kind": "write3d", **metadata, "volume": references[0], "geometry": references[1], "loc": call["loc"],
            })
            continue
        references = _read3d_references(call) if call["name"] == "read3d" and index == 0 else None
        if references:
            steps.append({
                "kind": "read3d", **metadata, "volume": references[0], "geometry": references[1], "loc": call["loc"],
            })
            has_volume = True
            continue
        if effect_id is None:
            raise DslError(f'Unknown effect "{call["name"]}" in search namespaces {", ".join(namespaces)}', call["loc"])
        domain = spec.get("domain", "image")
        if domain == "volume-generator":
            if index != 0 and not (spec.get("iterated") and has_volume):
                raise DslError(f"Generator {effect_id} must begin a chain", call["loc"])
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
        elif spec["kind"] == "generator":
            if index != 0:
                raise DslError(f"Generator {effect_id} must begin a chain", call["loc"])
            starts_with_generator = True
            has_image = True
        elif not has_image:
            requires_input_tex = any("inputTex" in (p.get("inputs") or {}).values() for p in spec["passes"])
            if requires_input_tex:
                raise DslError(
                    f"{spec['kind']} {effect_id} requires an input; begin with a generator or read(oN)",
                    call["loc"],
                )
            has_image = True
        params, surfaces = _normalize_effect(effect_id, spec, args)
        step = {
            "kind": "effect", **metadata, "effect_id": effect_id, "params": params,
            "surfaces": surfaces, "loc": call["loc"],
        }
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


def _capture_hex_colors(value, bindings):
    if isinstance(value, dict):
        if value.get("kind") == "Call":
            return {**value, "args": [
                {**arg, "value": _capture_hex_colors(arg["value"], bindings)} for arg in value["args"]
            ]}
        if value.get("kind") == "Chain":
            return {**value, "calls": [_capture_hex_colors(call, bindings) for call in value["calls"]]}
    resolved = _bound_expression(value, bindings)
    return resolved if isinstance(resolved, _HexColor) else value


def _call_args_by_slot(args):
    positional = []
    named = {}
    for arg in args:
        if arg["name"] is None:
            positional.append(arg)
        else:
            named[arg["name"]] = arg
    return positional, named


def _add_unique_ref(refs, ref):
    if not any(item["name"] == ref["name"] for item in refs):
        refs.append(ref)


# Tracks the unbound identifiers that survive declaration-time substitution,
# mirroring upstream validator.js substitute(clone(v.expr), [v.name]) so
# partial and call lets refuse direct and indirect cycles at declaration time.
def _collect_unbound_refs(node, bindings, resolving, throw_on_cycle, out):
    if not isinstance(node, dict):
        return out
    kind = node.get("kind")
    if kind == "identifier":
        name = node["name"]
        if name in resolving:
            if throw_on_cycle:
                start = resolving.index(name)
                cycle = [*resolving[start:], name]
                raise DslError(f"Automation cycle detected: {' -> '.join(cycle)}", node.get("loc"), "S001")
            return out
        bound = bindings.get(name)
        if bound is not None:
            next_resolving = [*resolving, name]
            for ref in bound.get("unboundRefs") or []:
                _collect_unbound_refs(
                    {"kind": "identifier", "name": ref["name"], "loc": ref["loc"]},
                    bindings, next_resolving, throw_on_cycle, out,
                )
        else:
            _add_unique_ref(out, {"name": name, "loc": node.get("loc")})
        return out
    if kind == "Call":
        positional, named = _call_args_by_slot(node["args"])
        for arg in positional:
            _collect_unbound_refs(arg["value"], bindings, resolving, throw_on_cycle, out)
        for arg in named.values():
            _collect_unbound_refs(arg["value"], bindings, resolving, throw_on_cycle, out)
        return out
    if kind == "Chain":
        for entry in node["calls"]:
            _collect_unbound_refs(entry, bindings, resolving, throw_on_cycle, out)
        return out
    if kind == "vector":
        for item in node["values"]:
            _collect_unbound_refs(item, bindings, resolving, throw_on_cycle, out)
        return out
    if kind == "unary":
        _collect_unbound_refs(node["argument"], bindings, resolving, throw_on_cycle, out)
        return out
    if kind == "binary":
        _collect_unbound_refs(node["left"], bindings, resolving, throw_on_cycle, out)
        _collect_unbound_refs(node["right"], bindings, resolving, throw_on_cycle, out)
    return out


def _resolve_ref_group(group, bindings, resolving, throw_on_cycle):
    out = []
    for ref in group:
        _collect_unbound_refs(
            {"kind": "identifier", "name": ref["name"], "loc": ref["loc"]},
            bindings, resolving, throw_on_cycle, out,
        )
    return out


def _flatten_partial_refs(partial_args):
    refs = []
    for group in partial_args["positional"]:
        for ref in group:
            _add_unique_ref(refs, ref)
    for group in partial_args["named"].values():
        for ref in group:
            _add_unique_ref(refs, ref)
    return refs


def _declare_binding(binding, bindings):
    """Declares one let. Statement order (upstream 9cc041d0): a chain sees only the
    lets declared at or before its own statement index; a later `let` of the same
    name reassigns it for later statements; reading a pending name reports S003.
    A bare identifier value must name something resolvable now (an earlier
    binding, an alias, or an effect), as upstream's declareVar requires."""
    value = binding["value"]
    if isinstance(value, dict) and value.get("kind") == "Call" and value.get("name") not in _VALUE_CALLS:
        positional, named = _call_args_by_slot(value["args"])
        resolving = [binding["name"]]
        own_positional = [_collect_unbound_refs(arg["value"], bindings, resolving, True, []) for arg in positional]
        own_named = {
            name: _collect_unbound_refs(arg["value"], bindings, resolving, True, [])
            for name, arg in named.items()
        }
        # Other partial arguments keep their existing use-site resolution.
        call = _capture_hex_colors(value, bindings)
        previous = bindings.get(call["name"])
        partial_args = {"positional": own_positional, "named": own_named}
        if previous is not None and previous["kind"] == "partial":
            call = _merge_partial(previous["call"], call)
            partial_args = {
                "positional": [*previous["partialArgs"]["positional"], *own_positional],
                "named": {**previous["partialArgs"]["named"], **own_named},
            }
        elif previous is not None and previous["kind"] == "alias":
            call = {**call, "name": previous["name"]}
        bindings[binding["name"]] = {
            "kind": "partial", "call": call, "partialArgs": partial_args,
            "unboundRefs": _flatten_partial_refs(partial_args),
        }
        return
    alias = _alias_binding(value, bindings)
    if alias is not None:
        if alias["kind"] == "partial":
            resolving = [binding["name"], value["name"]]
            partial_args = {
                "positional": [
                    _resolve_ref_group(group, bindings, resolving, True)
                    for group in alias["partialArgs"]["positional"]
                ],
                "named": {
                    name: _resolve_ref_group(group, bindings, resolving, True)
                    for name, group in alias["partialArgs"]["named"].items()
                },
            }
            bindings[binding["name"]] = {
                **alias, "partialArgs": partial_args,
                "unboundRefs": _flatten_partial_refs(partial_args),
            }
            return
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
    unbound_refs = _collect_unbound_refs(value, bindings, [binding["name"]], False, [])
    bindings[binding["name"]] = {
        "kind": "value", "expr": _capture_hex_colors(value, bindings),
        "resolved": False, "value": None, "unboundRefs": unbound_refs,
    }


def compile_dsl(source, effects, options=None):
    ast = parse_dsl(source, options or {})
    if len(ast["search"]) == 0:
        raise DslError("Missing required search directive", ast["loc"])

    bindings = _CompileScope(effects, ast["search"])
    next_binding = 0

    def declare_through(chain_index):
        nonlocal next_binding
        while next_binding < len(ast["bindings"]) and getattr(ast["bindings"][next_binding], "planIndex", 0) <= chain_index:
            _declare_binding(ast["bindings"][next_binding], bindings)
            next_binding += 1

    chains = []
    for chain_index, chain in enumerate(ast["chains"]):
        declare_through(chain_index)
        # pendingNames covers the whole chain compile, including inline chains:
        # every argument position reports a pending read, as upstream does.
        bindings.pending_names = {binding["name"] for binding in ast["bindings"][next_binding:]}
        try:
            chains.append(_compile_chain(chain, bindings, ast["search"], effects))
        finally:
            bindings.pending_names = None
    declare_through(float("inf"))

    last_written = None
    for chain in chains:
        for step in chain["steps"]:
            if step["kind"] == "write":
                last_written = step["surface"]
    render_surface = ast["render"]["name"] if ast["render"] else last_written
    if not render_surface:
        raise DslError("No render surface specified and no write() found - add render(oN) or write(oN)", ast["loc"])

    return {"search": list(ast["search"]), "chains": chains, "render_surface": render_surface}
