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
from ..portable import normalize_passes
from ..runtime import f32
from ..shared_enums import SHARED_ENUMS
from .error import DslError
from .migration_entries import draw_key_effect_name, draw_key_param_name, is_valid_draw_origin
from .parser import _HexColor, parse_dsl

# `\Z`, not `$`: `$` also matches just before a trailing newline, so a
# triple-quoted `_id: """hero\n"""` would pass as "hero\n" and key history
# under a name that no single-line spelling can ever reproduce.
_ELEMENT_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*\Z")
ELEMENT_IDENTITY = r"[A-Za-z][A-Za-z0-9_]*'*(?:/[A-Za-z][A-Za-z0-9_]*'*)*"
_ELEMENT_IDENTITY_RE = re.compile(f"^{ELEMENT_IDENTITY}$")
_SANITIZE_ENUM_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class _VectorValue(list):
    """Vector constructor value carrying its declared width and per-component let provenance."""

    def __init__(self, items, *, width: int, cloned_components: list[bool] | None = None):
        super().__init__(items)
        self.width = width
        self.cloned_components = list(cloned_components) if cloned_components is not None else [False] * len(items)


def _sanitize_enum_name(name: str) -> str | None:
    camel = re.sub(r"\s+(.)", lambda m: m.group(1).upper(), name)
    compact = re.sub(r"\s+", "", camel)
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "", compact)
    return cleaned if _SANITIZE_ENUM_RE.match(cleaned) else None


def _binding_name(name: str) -> str:
    """Format a binding name for a diagnostic.

    A let's arguments capture their bound names under a private alias that adds
    trailing apostrophes (`let c = blendMode(blendTex: c())` reads `c'`). Those
    apostrophes are generated, so user diagnostics drop them; lookups keep the
    raw name.
    """
    return name.rstrip("'") or name


def _inline_key_label(key):
    """Recover the binding name an active inline key was expanded under."""
    if not key:
        return None
    for segment in key.split("/"):
        # A `use()` scope prefixes the key with `use@...`, so the binding is not
        # the head segment. Its `let:` segment still names the binding, and the
        # reported cycle must use that name rather than the internal draw key.
        if segment.startswith("let:"):
            return segment[len("let:"):].split("#", 1)[0]
    return None


def _binding_cycle(names) -> str:
    """Format a resolution cycle starting at the first repeated name."""
    stripped = [_binding_name(name) for name in names]
    for index, name in enumerate(stripped):
        if name in stripped[index + 1:]:
            end = stripped.index(name, index + 1)
            stripped = stripped[index:end + 1]
            break
    return " -> ".join(stripped)


def _condition_enums_for(effects: dict) -> tuple[dict, dict]:
    registered: dict = {}
    palette: dict = {}
    palette_choices = ((effects.get("filter/palette") or {}).get("params") or {}).get("index", {}).get("choices")
    if isinstance(palette_choices, dict):
        for cname, cval in palette_choices.items():
            if not cname.endswith(":") and cval is not None:
                palette[cname] = cval
    if not palette:
        palette = dict(SHARED_ENUMS.get("palette") or {})
    for effect_id, spec in effects.items():
        if not isinstance(spec, dict) or "/" not in effect_id:
            continue
        ns_name, func_name = effect_id.split("/", 1)
        for param_name, pspec in (spec.get("params") or {}).items():
            if not isinstance(pspec, dict):
                continue
            choices = pspec.get("choices")
            if not isinstance(choices, dict) or pspec.get("enum") or pspec.get("enumPath"):
                continue
            table = registered.setdefault(ns_name, {}).setdefault(func_name, {}).setdefault(param_name, {})
            for choice_name, val in choices.items():
                if choice_name.endswith(":") or val is None:
                    continue
                table[choice_name] = val
                sanitized = _sanitize_enum_name(choice_name)
                if sanitized and sanitized != choice_name:
                    table[sanitized] = val
    standard = {**_STATIC_STD_ENUMS, "palette": palette}
    return registered, standard


def _resolve_condition_enum(segments: list[str], bindings, effects: dict, seen: set[str] | None = None):
    if not segments:
        return None
    head, *rest = segments
    registered, standard = _condition_enums_for(effects)
    seen_set = set(seen or ())
    if bindings is not None and head in bindings:
        binding = bindings[head]
        if binding["kind"] != "value" or head in seen_set:
            return None
        seen_set.add(head)
        target = binding["value"] if binding["resolved"] else binding["expr"]
        if isinstance(target, dict) and target.get("kind") == "identifier":
            if "." in target["name"]:
                cur = _resolve_condition_enum(target["name"].split("."), bindings, effects, seen_set)
            else:
                cur = _resolve_condition_enum([target["name"]], bindings, effects, seen_set)
        else:
            cur = target
    elif head in registered:
        cur = registered[head]
    elif head in standard:
        cur = standard[head]
    else:
        return None
    for part in rest:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def element_identity(step):
    """Return the instance identity of a step with an element_id (ELEMENT_IDENTITY)."""
    element_id = step.get("element_id")
    if element_id is None:
        return None
    id_scope = step.get("idScope")
    return f"{id_scope}/{element_id}" if id_scope else element_id


def element_state_key(identity, op):
    """Return the upstream state key for a keyed element: id_<identity>@<op>."""
    return f"id_{identity}@{op}"


def _mark_let_ids(value):
    """Mark every `_id:` written inside a `let` value so reuse raises S011."""
    if isinstance(value, list):
        for item in value:
            _mark_let_ids(item)
        return
    if not isinstance(value, dict):
        return
    kind = value.get("kind")
    if kind == "Chain":
        for call in value.get("calls") or ():
            _mark_let_ids(call["body"] if call.get("kind") == "Subchain" else call)
    elif kind == "Call":
        for arg in value.get("args") or ():
            if arg.get("name") == "_id" and "_id_origin" not in arg:
                arg["_id_origin"] = {"taken": False}
            _mark_let_ids(arg.get("value"))
    elif kind == "binary":
        _mark_let_ids(value.get("left"))
        _mark_let_ids(value.get("right"))
    elif kind == "unary":
        _mark_let_ids(value.get("argument"))
    elif kind == "vector":
        _mark_let_ids(value.get("values"))


def _collect_ids(node, out):
    """Collect every written `_id:` literal in a naming body."""
    if isinstance(node, list):
        for item in node:
            _collect_ids(item, out)
        return
    if not isinstance(node, dict):
        return
    kind = node.get("kind")
    if kind in {"Chain", "ChainTail"}:
        _collect_ids(node.get("calls"), out)
    elif kind == "Subchain":
        _collect_ids(node.get("body"), out)
    elif kind in {"Call", "Use"}:
        for arg in node.get("args") or ():
            if arg.get("name") == "_id" and isinstance(arg.get("value"), str) and _ELEMENT_ID_RE.match(arg["value"]):
                out.add(arg["value"])
            else:
                _collect_ids(arg.get("value"), out)
    elif kind == "Binding":
        _collect_ids(node.get("value"), out)
    elif kind == "vector":
        _collect_ids(node.get("values"), out)
    elif kind == "binary":
        _collect_ids(node.get("left"), out)
        _collect_ids(node.get("right"), out)
    elif kind == "unary":
        _collect_ids(node.get("argument"), out)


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


def _terminal_surface_name(value):
    """Surface name a `write(...)` target binds, or None if it is not one.

    Canonical 2.x write targets are the o0..o7 surface tokens plus `none`, the
    discard target: `write(none)` parses `none` as a plain identifier and
    writes nowhere, so it never lands in the surface map.
    """
    if isinstance(value, dict):
        if value.get("kind") == "identifier" and value.get("name") == "none":
            return "none"
        if _is_surface(value) and _IMAGE_SURFACE_RE.match(value.get("name") or ""):
            return value["name"]
    elif value == "none":
        return "none"
    return None


# Mirrors upstream std_enums.js (single source of truth in shared_enums.py).
_OSC_KINDS = SHARED_ENUMS["oscKind"]
_STATIC_STD_ENUMS = {k: v for k, v in SHARED_ENUMS.items() if k != "palette"}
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


def _mix32(value):
    value = (value + 0x9E3779B9) & 0xFFFFFFFF
    value = ((value ^ (value >> 16)) * 0x21F0AAAD) & 0xFFFFFFFF
    value = ((value ^ (value >> 15)) * 0x735A2D97) & 0xFFFFFFFF
    return value ^ (value >> 15)


def _draw_u32(seed, key):
    """Match the CPU compiler's UTF-8 FNV-1a draw for this parameter."""
    h = 0x811C9DC5
    for byte in key.encode("utf-8"):
        h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return _mix32(_mix32(seed) ^ h)


def _inherit_seeds(seed, key, op, spec, params, provided):
    for name, param in spec["params"].items():
        if name in provided or not param.get("inheritsSeed", name == "seed"):
            continue
        lo, hi = param.get("min"), param.get("max")
        if not all(_is_number(n) and math.isfinite(n) for n in (lo, hi)):
            continue
        lo, hi = sorted((math.ceil(lo), math.floor(hi)))
        field = draw_key_param_name(op, name)
        params[name] = lo + _draw_u32(seed, f"{key}/{field}/inherit") % (hi - lo + 1)


def _literal_arg(call, name):
    return next((arg["value"] for arg in reversed(call["args"])
                 if arg["name"] == name and isinstance(arg["value"], str)), None)


class _CompileScope(dict):
    def __init__(self, effects, search, *, legacy_1x=False):
        super().__init__()
        self.effects = effects
        self.search = search
        self.legacy_1x = legacy_1x
        self.pending = None
        self.inline_count = 0
        # One entry per inline argument chain being expanded, innermost last:
        # (chain, key or None, bare, label). A chain that is entered again while
        # it is still expanding is a cycle; the cut is at that entry so every
        # recursive name is listed once. Identity is the chain object, which is
        # scoped to the active expansion, or — for a bare identifier argument —
        # the draw key it expands under, which names the binding being read.
        self.inline_active = []
        self.program_seed = None
        self.let_counts = {}
        self.seen_ids = set()
        self.diagnostics = []
        # Names of the program's lets that a later statement declares. Reading one
        # before its let reports S003, as upstream's validator does.
        self.pending_names = None
        self.parts = {}
        self.part_stack = []
        self.use_path = []
        self.statement_index = 0
        self.occurrences = {}
        self.body_ids = set()
        self.claimed_ids = set()
        self.given_names = set()

    def draw_scope(self):
        return "/".join("use@" + entry["name"] for entry in self.use_path)

    def let_key(self, name):
        base = "/".join(filter(None, (self.draw_scope(), f"let:{name}")))
        count = self.let_counts.get(base, 0) + 1
        self.let_counts[base] = count
        return base if count == 1 else f"{base}#{count}"

    def element_key(self, call, op, *, held=None, inline_key=None):
        scope = self.draw_scope()
        effect = draw_key_effect_name(op)
        label = _literal_arg(call, "_id")
        if held:
            key = held["key"]
            if label and "_held_draw" not in call and not call.get("_counted") and label not in self.claimed_ids:
                self.claimed_ids.add(label)
                while label in held["names"]:
                    label += "'"
                key = f"{held['let_key']}/{effect}@{label}"
            if scope and scope != held["scope"]:
                key = f"{scope}/outer/{key}"
            return key
        name = None
        if not call.get("_counted"):
            name = self.key_name_for(self.next_occurrence(effect.rsplit(".", 1)[-1]), label)
        if inline_key is not None:
            return f"{inline_key}/e:{effect}"
        return "/".join(filter(None, (scope, f"{effect}@{name}")))

    def hold_draws(self, calls, let_key=None):
        """Count a let's elements in source order, reserving explicit names locally first."""
        names = set()
        elements = []
        for call in calls:
            if call.get("kind") != "Call":
                continue
            binding = self.get(call["name"], {})
            partial = binding.get("draw")
            target = binding.get("call", call)
            func = binding["name"] if binding.get("kind") == "alias" else target["name"]
            namespace = call.get("namespace") or target.get("namespace")
            effect_id = _resolve_effect(func, [namespace] if namespace else self.search, self.effects)
            deferred = call.get("_resolved_deferred") if let_key is not None else None
            saved = target.get("_deferred_draw") if binding.get("kind") == "partial" else None
            if effect_id:
                op = draw_key_effect_name(_literal_arg(target, "_drawOp") or effect_id.replace("/", "."))
                if deferred:
                    # Resolve the deferred call against the occurrence and let
                    # key saved when its callee still named a chain.
                    occurrence, base_key = deferred["name"], deferred["let_key"]
                else:
                    occurrence = partial["name"] if partial else self.next_occurrence(op.rsplit(".", 1)[-1])
                    base_key = let_key
                if let_key is None:
                    # An argument chain draws under its parameter key at each use.
                    call["_counted"] = True
                else:
                    label = _literal_arg(call, "_id")
                    if label in names:
                        label = None
                    if label:
                        names.add(label)
                    elements.append((call, op, occurrence, label, base_key))
            elif (
                let_key is not None
                and not call.get("namespace")
                and not call.get("_deferred_draw")
                and (binding.get("kind") == "chain" or saved)
            ):
                # The callee is a bound chain or a partial whose declaration
                # saved a stamp, so its effect is not known from the call text
                # here. Save the occurrence without drawing; a later copy
                # resolves the effect against it. A stamp already saved by an
                # earlier declaration survives an extra copy.
                call["_deferred_draw"] = {
                    "let_key": let_key,
                    "name": saved["name"] if saved else self.next_occurrence(call["name"]),
                    "scope": self.draw_scope(),
                    "names": set(),
                }
            args = call["args"]
            if call.get("argMode") == "named":
                args = {arg["name"]: arg for arg in args}.values()
            for arg in args:
                self.count_let_value(arg["value"])

        for call, op, occurrence, label, base_key in elements:
            name = label or occurrence
            if not label:
                while name in names:
                    name += "'"
                names.add(name)
            call["_held_draw"] = {
                # A call resolving a saved stamp keeps the scope its
                # declaration drew under, so element_key still applies the
                # use's outer prefix.
                "key": f"{base_key}/{op}@{name}",
                "scope": deferred["scope"] if deferred else self.draw_scope(),
                "name": name, "names": names, "let_key": base_key,
            }

    def count_let_value(self, value):
        if isinstance(value, list):
            for item in value:
                self.count_let_value(item)
        elif isinstance(value, dict) and value.get("kind") == "Chain":
            self.hold_draws(value["calls"])

    def id_scope(self):
        return "/".join(entry["name"] for entry in self.use_path)

    def take_id(self, arg, loc):
        origin = arg.get("_id_origin") if isinstance(arg, dict) else None
        if origin is None:
            return
        if origin["taken"]:
            raise DslError(
                f'_id: "{arg["value"]}" is in a \'let\' value used more than once, so its uses would share one id',
                loc,
            )
        origin["taken"] = True

    def next_occurrence(self, kind):
        count = self.occurrences.get(kind, 0) + 1
        self.occurrences[kind] = count
        return f"{kind}_{count}"

    def key_name_for(self, occurrence, id_val):
        if id_val is not None and id_val not in self.claimed_ids:
            self.claimed_ids.add(id_val)
            self.given_names.add(id_val)
            return id_val
        name = occurrence
        while name in self.body_ids or name in self.given_names:
            name += "'"
        self.given_names.add(name)
        if name != occurrence:
            self.diagnostics.append(
                {
                    "code": "S014",
                    "severity": "warning",
                    "message": f"'{occurrence}' is another element's _id:, so this element draws as '{name}'",
                }
            )
        return name

    def resolve_part(self, use):
        arg_names = [arg["name"] for arg in use["args"] if not arg["name"].startswith("_")]
        target = use.get("target")
        if not isinstance(target, dict) or target.get("kind") != "identifier":
            raise DslError("use() takes a part name", use["loc"])
        name = target["name"]
        part = self.parts.get(name)
        if part is None:
            known = ", ".join(self.parts.keys()) or "none"
            raise DslError(f"No part named '{name}'. Parts: {known}", use["loc"])
        if getattr(part, "planIndex", 0) > self.statement_index:
            raise DslError(f"part '{name}' is used before it is declared", use["loc"])
        lets = {item["name"] for item in part["body"] if item.get("kind") == "Binding"}
        for arg_name in arg_names:
            if arg_name not in lets:
                raise DslError(f"part '{name}' has no let '{arg_name}'", use["loc"])
        if part["name"] in self.part_stack:
            cycle = " -> ".join([*self.part_stack, part["name"]])
            raise DslError(f"part nesting is circular: {cycle}", use["loc"])
        return part

    def with_use(self, use, body_fn):
        id_args = [arg for arg in use["args"] if arg["name"] == "_id"]
        id_arg = id_args[-1] if id_args else None
        id_val = None
        if id_arg is not None:
            val = id_arg["value"]
            if not isinstance(val, str) or not _ELEMENT_ID_RE.match(val):
                raise DslError(
                    "_id: takes a string literal of letters, digits and '_' that starts with a letter",
                    use["loc"],
                    "S001",
                )
            self.take_id(id_arg, use["loc"])
            id_val = val
        use_name = self.key_name_for(self.next_occurrence("use"), id_val)
        part = self.resolve_part(use)

        overrides = {}
        non_meta = [arg for arg in use["args"] if not arg["name"].startswith("_")]
        last_by_name = {}
        for arg in non_meta:
            last_by_name[arg["name"]] = arg
        for arg_name, arg in last_by_name.items():
            val_node = arg["value"]
            if isinstance(val_node, dict) and val_node.get("kind") == "identifier" and val_node["name"] in self:
                named = self[val_node["name"]]
                if named["kind"] in {"partial", "alias", "chain"}:
                    overrides[arg_name] = {"binding": named}
                    continue
            override_meta = {"from_string": False, "from_bare_ident": False, "from_let": False}
            overrides[arg_name] = {
                "value": _evaluate_value(val_node, self, meta=override_meta),
                "from_string": override_meta["from_string"],
                "from_bare_ident": override_meta["from_bare_ident"],
            }

        saved = (self.occurrences, self.body_ids, self.claimed_ids, self.given_names)
        self.occurrences = {}
        self.body_ids = set()
        _collect_ids(part["body"], self.body_ids)
        self.claimed_ids = set()
        self.given_names = set()
        shadowed = {}
        for item in part["body"]:
            if item.get("kind") == "Binding" and item["name"] not in shadowed:
                shadowed[item["name"]] = (True, self[item["name"]]) if item["name"] in self else (False, None)
        self.part_stack.append(part["name"])
        self.use_path.append({"name": use_name, "has_id": id_val is not None})
        try:
            def declare_item(item):
                _declare_binding(item, self)
                if item["name"] in overrides:
                    override = overrides[item["name"]]
                    if "binding" in override:
                        self[item["name"]] = override["binding"]
                    else:
                        self[item["name"]] = {
                            "kind": "value",
                            "expr": override["value"],
                            "resolved": True,
                            "value": override["value"],
                            "from_string": override["from_string"],
                            "from_bare_ident": override["from_bare_ident"],
                        }

            return body_fn(part, declare_item)
        finally:
            self.part_stack.pop()
            self.use_path.pop()
            for name, (had_prev, prev_val) in shadowed.items():
                if had_prev:
                    self[name] = prev_val
                else:
                    self.pop(name, None)
            self.occurrences, self.body_ids, self.claimed_ids, self.given_names = saved

    def compile_inline_chain(self, chain, draw_key=None, *, bare=False, name=None):
        # An argument chain can name the let being declared (`let c =
        # blendMode(blendTex: c)`), which would expand that same chain forever.
        # Detect the repeat here, before recursing: a bare identifier argument
        # takes the automation cycle path (S001), an explicit call the texture
        # one (S005). A repeat is the same chain object entering twice, or the
        # same draw key for a bare name (no chain object of its own); the cycle
        # starts at that entry.
        inline_key = draw_key or f"inline:{self.inline_count}"
        label = name if name is not None else _inline_key_label(inline_key)
        for index, (entry_chain, entry_key, entry_bare, entry_label) in enumerate(self.inline_active):
            same = entry_chain is chain if not bare else (entry_key == inline_key and entry_bare)
            if not same:
                continue
            cycle_names = [entry_label or entry_key]
            for _, key, _, inner_label in self.inline_active[index + 1:]:
                cycle_names.append(inner_label or key)
            cycle_names.append(label or inline_key)
            cycle = _binding_cycle(cycle_names)
            if bare:
                raise DslError(f"Automation cycle detected: {cycle}", chain["loc"], "S001")
            raise DslError(f"Texture argument cycle detected: {cycle}", chain["loc"], "S005")
        self.inline_active.append((chain, inline_key, bare, label))
        try:
            compiled = _compile_chain(
                chain, self, self.search, self.effects, inline=True, legacy_1x=self.legacy_1x, inline_key=draw_key
            )
        finally:
            self.inline_active.pop()
        if not compiled["steps"]:
            # Every starter in the argument chain was skipped, so the chain
            # lowers to nothing. An empty inline surface would still be bound
            # to the parameter (and later reported "has not been written"),
            # which is not the omission: typing the call out of the chain
            # supplies no value at all.
            return _UNSUPPORTED_INPUT
        surface = f"inline:{self.inline_count}"
        self.inline_count += 1
        self.pending.append({"surface": surface, "chain": compiled})
        return {"kind": "surface", "name": surface, "loc": chain["loc"]}


def _evaluate_value(value, bindings, osc_depth=0, resolving=None, meta=None, draw_key=None):
    if resolving is None:
        resolving = []
    if isinstance(value, _HexColor):
        if meta is not None:
            meta["from_string"] = False
            meta["from_bare_ident"] = False
            meta["from_let"] = False
        return value
    if isinstance(value, list):
        if meta is not None:
            meta["from_string"] = False
            meta["from_bare_ident"] = False
            meta["from_let"] = False
        return [_evaluate_value(item, bindings, osc_depth, resolving) for item in value]
    if not isinstance(value, dict):
        if meta is not None:
            meta["from_string"] = isinstance(value, str)
            meta["from_bare_ident"] = False
            meta["from_let"] = False
        return value
    kind = value.get("kind")
    if kind == "surface":
        if meta is not None:
            meta["from_string"] = False
            meta["from_bare_ident"] = False
            meta["from_let"] = False
        return value
    if kind == "Call":
        if meta is not None:
            meta["from_string"] = False
            meta["from_bare_ident"] = False
            meta["from_let"] = False
        if value["name"] in {"midi", "audio"}:
            print(f"Warning: {value['name']}() is unsupported in CPU ports; real-time input is unavailable. Ignoring this unsupported input value.", file=sys.stderr)
            return _UNSUPPORTED_INPUT
        if value["name"] == "osc":
            return _compile_oscillator(value, bindings, osc_depth, resolving)
        raise DslError(f'Unsupported DSL value {kind} "{_binding_name(value["name"])}"', value.get("loc"))
    if kind == "identifier":
        name = value["name"]
        if name in bindings:
            binding = bindings[name]
            if binding["kind"] == "partial":
                if bindings.pending is not None:
                    chain = {
                        "kind": "Chain",
                        "calls": [{"kind": "Call", "name": name, "args": [], "argMode": None, "loc": value.get("loc")}],
                        "loc": value.get("loc"),
                    }
                    return bindings.compile_inline_chain(chain, draw_key, bare=True, name=name)
                raise DslError(f'Effect partial "{_binding_name(name)}" cannot be used as a value', value.get("loc"))
            if binding["kind"] == "chain":
                if bindings.pending is not None:
                    return bindings.compile_inline_chain(binding["chain"], draw_key, bare=True, name=name)
                raise DslError(f'Effect partial "{_binding_name(name)}" cannot be used as a value', value.get("loc"))
            if binding["kind"] == "alias":
                if meta is not None:
                    meta["from_string"] = False
                    meta["from_bare_ident"] = False
                    meta["from_let"] = False
                return binding["name"]
            # A value binding resolves lazily at its first use. Statement order
            # (upstream 9cc041d0) makes a chain see only lets declared at or before
            # its own index, so a name declared by a later let is pending here and
            # reading it reports S003, as upstream does.
            if binding["resolved"]:
                if meta is not None:
                    meta["from_string"] = bool(binding.get("from_string"))
                    meta["from_bare_ident"] = bool(binding.get("from_bare_ident"))
                    meta["from_let"] = True
                return binding["value"]
            if name in resolving:
                raise DslError(f"Automation cycle detected: {_binding_cycle([*resolving, name])}", value.get("loc"))
            inner_meta = {"from_string": False, "from_bare_ident": False, "from_let": False}
            binding["value"] = _evaluate_value(binding["expr"], bindings, osc_depth, [*resolving, name], inner_meta)
            binding["from_string"] = inner_meta["from_string"]
            binding["from_bare_ident"] = inner_meta["from_bare_ident"]
            binding["resolved"] = True
            if meta is not None:
                meta["from_string"] = binding["from_string"]
                meta["from_bare_ident"] = binding["from_bare_ident"]
                meta["from_let"] = True
            return binding["value"]
        if bindings.pending_names is not None and name in bindings.pending_names:
            raise DslError(f"Variable used before assignment: '{_binding_name(name)}'", value.get("loc"))
        if meta is not None:
            meta["from_string"] = False
            meta["from_bare_ident"] = "." not in name
            meta["from_let"] = False
        return name
    if kind == "vector":
        cloned_components = []
        components = []
        for item in value["values"]:
            comp_meta = {"from_string": False, "from_bare_ident": False, "from_let": False}
            components.append(_evaluate_value(item, bindings, 0, resolving, comp_meta))
            cloned_components.append(comp_meta["from_let"])
        if meta is not None:
            meta["from_string"] = False
            meta["from_bare_ident"] = False
            meta["from_let"] = False
        return _VectorValue(components, width=value["width"], cloned_components=cloned_components)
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
        if operator == "%":
            # Truncating remainder, as JS/runtime._js_scalar_binary: the only
            # way a `%` node reaches here is the deferred `x % 0` the parser
            # keeps unfolded, and JS answers NaN for that.
            try:
                return math.fmod(float(left), float(right))
            except ValueError:
                return float("nan")
        return _ieee_divide(left, right)
    if kind == "Chain" and bindings.pending is not None:
        return bindings.compile_inline_chain(value, draw_key)
    raise DslError(f"Unsupported DSL value {kind}", value.get("loc"))


_RANDOM_CALLS = frozenset({"random", "randInt", "randFloat", "randBool", "pick"})


def _resolve_args(args, bindings, key, op, spec):
    resolved = []
    for index, arg in enumerate(args):
        if arg["name"] in {"_id", "_drawOp"}:
            meta = {"from_string": isinstance(arg["value"], str), "from_bare_ident": False, "from_let": False}
            resolved.append({**arg, "_meta": meta})
            continue
        if arg["name"] == "_seed" and not getattr(bindings, "legacy_1x", False):
            # 2.x step metadata, not an effect parameter. A random draw cannot
            # name a fixed element seed, so it is reported before the value is
            # expanded (which would otherwise fail as an unknown effect).
            value = arg["value"]
            if isinstance(value, dict) and value.get("kind") == "Chain":
                for inner in value.get("calls") or ():
                    if inner.get("name") in _RANDOM_CALLS:
                        raise DslError(
                            f"S013: _seed must be a fixed seed, not the random call '{_binding_name(inner['name'])}'",
                            inner.get("loc") or arg["loc"],
                            "S013",
                        )
        meta = {"from_string": False, "from_bare_ident": False, "from_let": False}
        draw_key = None
        if key is not None:
            name = arg["name"]
            if name is None and index < len(spec["params"]):
                name = list(spec["params"])[index]
            if name:
                name = (spec.get("paramAliases") or {}).get(name, name)
                draw_key = f"{key}/{draw_key_param_name(op, name)}"
        value = _evaluate_value(arg["value"], bindings, meta=meta, draw_key=draw_key)
        resolved.append({**arg, "value": value, "_meta": meta})
    return resolved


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


_SURFACE_TARGET_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# An image surface token usable as a read/write target: o0..o7 only. The parser
# keeps zero-padded spellings verbatim (o00, o007 are valid 2.x refs), so the
# pattern allows any run of zeros before the index. An inline argument chain
# lowers to an internal "inline:N" surface, which is a value, not a name a
# program may read or write.
_IMAGE_SURFACE_RE = re.compile(r"^o0*[0-7]$")

# Names that belong to the object model rather than to a surface. A target with
# one of these names would shadow (or be shadowed by) `__proto__`,
# `Object.prototype.toString` and friends on the JS backends, and the Python
# dunders on this one, so it can never name a surface: reject it instead of
# binding a volume/geometry key that silently collides.
_RESERVED_SURFACE_TARGETS = frozenset(
    {
        "__proto__",
        "prototype",
        "constructor",
        "toString",
        "toLocaleString",
        "valueOf",
        "hasOwnProperty",
        "isPrototypeOf",
        "propertyIsEnumerable",
        "__defineGetter__",
        "__defineSetter__",
        "__lookupGetter__",
        "__lookupSetter__",
    }
)


def _is_reserved_surface_target(name):
    if not isinstance(name, str):
        return False
    if name in _RESERVED_SURFACE_TARGETS:
        return True
    # Python dunders (`__class__`, `__dict__`, `__bases__`, ...): anything
    # bounded by double underscores is attribute machinery, not a surface.
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def _surface_target_name(node):
    """The surface name a target node refers to, or None when it cannot name
    one (wrong shape, dotted path, or a reserved prototype/dunder key)."""
    if not isinstance(node, dict):
        return None
    kind = node.get("kind")
    if kind not in {"surface", "identifier"}:
        return None
    name = node.get("name")
    if not isinstance(name, str) or not _SURFACE_TARGET_RE.match(name):
        return None
    if _is_reserved_surface_target(name):
        return None
    return name


def _reserved_surface_target(call):
    for arg in call.get("args") or ():
        value = arg.get("value")
        if isinstance(value, dict) and value.get("kind") in {"surface", "identifier"}:
            if _is_reserved_surface_target(value.get("name")):
                return value["name"]
    return None


def _surface_token_target(call):
    """An `oN` image-surface token used where a volume/geometry name belongs."""
    for arg in call.get("args") or ():
        value = arg.get("value")
        if isinstance(value, dict) and value.get("kind") == "surface":
            return value.get("name")
    return None


def _reject_bad_volume_target(call):
    reserved = _reserved_surface_target(call)
    if reserved is not None:
        raise DslError(
            f'Surface target "{reserved}" is a reserved prototype/dunder name and cannot name a surface',
            call["loc"],
            "S001",
        )
    token = _surface_token_target(call)
    if token is not None:
        # write3d/read3d store volumes and geometries in the same surface map as
        # images, so an image token here would alias (and be overwritten by) the
        # image surface of the same name.
        raise DslError(
            f'Volume/geometry target "{token}" is an image surface; write3d/read3d take a volume or geometry name',
            call["loc"],
            "S001",
        )


def _volume_references(call):
    if call["argMode"] != "positional" or len(call["args"]) != 2:
        return None
    names = []
    for arg in call["args"]:
        name = _surface_target_name(arg["value"])
        if name is None:
            return None
        names.append(name)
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
    last_id_index = None
    if named:
        for index, arg in enumerate(args):
            if arg["name"] == "_id":
                last_id_index = index
    for index, arg in enumerate(args):
        supplied = arg["name"] if named else (param_names[index] if index < len(param_names) else None)
        if named and supplied == "_id":
            if index != last_id_index:
                continue
            raw_val = raw_args[index]["value"] if raw_args is not None and index < len(raw_args) else arg["value"]
            if not isinstance(raw_val, str) or not _ELEMENT_ID_RE.match(raw_val):
                raise DslError(
                    'S001: _id: takes a string literal of letters, digits and \'_\' that starts with a letter',
                    arg["loc"],
                    "S001",
                )
            value = raw_val
            if bindings is not None and hasattr(bindings, "take_id"):
                bindings.take_id(arg, arg["loc"])
            use_path = getattr(bindings, "use_path", ()) if bindings is not None else ()
            if any(not entry["has_id"] for entry in use_path):
                raise DslError(
                    f"an _id: inside a part needs an _id: on every use of that part: '{effect_id.split('/')[-1]}'",
                    arg["loc"],
                )
            id_scope = bindings.id_scope() if bindings is not None and hasattr(bindings, "id_scope") else ""
            scope_key = (id_scope, value)
            seen_ids = getattr(bindings, "seen_ids", None)
            if seen_ids is not None and scope_key in seen_ids:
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
                seen_ids.add(scope_key)
            element_id = value
            continue
        if named and supplied == "_seed" and not getattr(bindings, "legacy_1x", False):
            # 2.x per-element seed: a whole number in the full uint32 range.
            # It replaces this element's inherited seed draw (it does not
            # combine with the program seed); an explicit `seed:` still wins
            # because the draw below skips a provided param.
            raw_val = raw_args[index]["value"] if raw_args is not None and index < len(raw_args) else arg["value"]
            if not _is_number(raw_val) or not math.isfinite(raw_val) or not float(raw_val).is_integer() or not (0 <= raw_val <= 0xFFFFFFFF):
                raise DslError(
                    "S012: _seed must be a whole number from 0 to 4294967295",
                    arg["loc"],
                    "S012",
                )
            element_seed = int(raw_val)
            params["_seed"] = element_seed
            provided.add("_seed")
            continue
        if named and supplied == "_skip" and not getattr(bindings, "legacy_1x", False) and isinstance(arg["value"], bool):
            # 2.x step metadata, not an effect parameter. A true marker is
            # intercepted in process_call, which omits the whole step; a false
            # one is consumed here so the step stays in place unchanged.
            continue
        if named and supplied == "_drawOp":
            origin = raw_args[index]["value"] if raw_args is not None and index < len(raw_args) else arg["value"]
            if not isinstance(origin, str) or not origin:
                raise DslError("S001: _drawOp must be a literal string naming a migrated effect op", arg["loc"], "S001")
            if not is_valid_draw_origin(origin, effect_id.replace("/", ".")):
                raise DslError(
                    f"S001: _drawOp '{origin}' is not a recorded migration origin for '{effect_id.replace('/', '.')}'",
                    arg["loc"],
                    "S001",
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
        ptype = pspec.get("type")
        vmeta = arg.get("_meta") or {}
        from_string = bool(vmeta.get("from_string"))
        from_bare_ident = bool(vmeta.get("from_bare_ident"))
        from_let = bool(vmeta.get("from_let"))
        call_name = effect_id.split("/", 1)[-1]
        diagnostics = getattr(bindings, "diagnostics", None) if bindings is not None else None

        def _push_s002(message: str, _diags=diagnostics) -> None:
            if isinstance(_diags, list):
                _diags.append({"code": "S002", "severity": "warning", "message": message})

        if ptype == "vec3" and isinstance(arg["value"], (list, _VectorValue)) and any(
            _is_number(item) and not math.isfinite(item) for item in arg["value"]
        ):
            # A nonfinite (Infinity/NaN) vec3 component must never reach the
            # plan as a usable vector. This runs before array/constructor
            # normalization, which would otherwise zero the component and hide
            # the fault. A value bound through ``let`` cannot be repaired in
            # place, so the parameter compiles to null instead of a default.
            _push_s002(f"Argument out of range for '{name}' in {call_name}()")
            if from_let:
                params[name] = None
            else:
                default_val = pspec.get("default")
                params[name] = (
                    list(default_val) if isinstance(default_val, (list, tuple)) else default_val
                )
            continue

        if (
            ptype in {"mat3", "color"}
            and not from_let
            and isinstance(arg["value"], (list, _VectorValue))
            and not isinstance(arg["value"], _HexColor)
        ):
            # Inline array literals for mat3 (e.g. renderCubemap3d.cubeBasis)
            # and color (e.g. solid.color) must be repaired here, before the
            # array normalization below would keep the raw Infinity/NaN. One
            # S002 per offending element, then the parameter falls back to its
            # whole identity/neutral declared default. A value bound through
            # ``let`` keeps its existing normalization (zeroed components).
            bad_items = [
                item for item in arg["value"] if _is_number(item) and not math.isfinite(item)
            ]
            if bad_items:
                for item in bad_items:
                    label = "nan" if math.isnan(item) else ("inf" if item > 0 else "-inf")
                    _push_s002(
                        f"Array element {label} must be finite for '{name}' in {call_name}()"
                    )
                default_val = pspec.get("default")
                params[name] = (
                    list(default_val) if isinstance(default_val, (list, tuple)) else default_val
                )
                continue

        if ptype == "surface":
            if isinstance(arg["value"], str) and from_string:
                raise DslError(f"String literal not allowed for surface parameter '{name}'", arg["loc"], "S001")
            bare = arg["value"]
            if from_bare_ident and isinstance(bare, str) and bare not in ("none", "inputTex"):
                # An unresolved bare token names a surface the chain may never
                # write, so it is left unset like the CPU compiler and pre.27 do.
                # s0..s7 stay rejected as before.
                if not re.fullmatch(r"s[0-7]", bare):
                    continue
            marker = _surface_marker(arg["value"], name, arg["loc"])
            if marker is not None:
                surfaces[name] = marker
        else:
            value = arg["value"]
            is_array_literal = isinstance(value, list) and not isinstance(value, (_HexColor, _VectorValue))
            matching_vector = (
                isinstance(value, _VectorValue)
                and len(value) == value.width
                and (
                    (ptype == "vec2" and value.width == 2)
                    or (ptype == "vec3" and value.width == 3)
                    or (ptype == "vec4" and value.width == 4)
                    or (ptype == "color" and value.width in (3, 4))
                )
            )
            if is_array_literal:
                normalized_items = []
                for item in value:
                    if _is_number(item):
                        normalized_items.append(0 if (from_let and not math.isfinite(item)) else item)
                    else:
                        _push_s002(f"Array element must be a number for '{name}' in {call_name}()")
                        normalized_items.append(0)
                value = normalized_items
            elif (
                matching_vector
                and ptype == "color"
                and (value.width != 4 or len(pspec.get("default") or ()) != 4)
                and any(_is_number(item) and not math.isfinite(item) for item in value)
            ):
                _push_s002(f"Argument out of range for '{name}' in {call_name}()")
                default_val = pspec.get("default")
                value = list(default_val) if isinstance(default_val, (list, tuple)) else default_val
            elif matching_vector:
                default_vec = pspec.get("default")
                normalized_items = []
                for idx, item in enumerate(value):
                    if _is_number(item):
                        cloned = from_let or (idx < len(value.cloned_components) and value.cloned_components[idx])
                        normalized_items.append(0 if (cloned and not math.isfinite(item)) else item)
                    elif ptype == "vec3" and is_automation_value(item):
                        normalized_items.append(item)
                    elif ptype == "vec3" and item is _UNSUPPORTED_INPUT:
                        normalized_items.append(
                            default_vec[idx]
                            if isinstance(default_vec, (list, tuple)) and idx < len(default_vec)
                            else 0
                        )
                    else:
                        _push_s002(f"Argument out of range for '{name}' in {call_name}()")
                        normalized_items.append(0)
                value = normalized_items

            if not is_array_literal:
                if ptype in {"float", "int", "palette"}:
                    if isinstance(value, str) and from_string:
                        raise DslError(
                            f"String literal not allowed for numeric parameter '{name}' "
                            '- strings are only valid for type: "string" parameters',
                            arg["loc"],
                            "S001",
                        )
                    if isinstance(value, str) and "." in value and not from_string:
                        effects_map = getattr(bindings, "effects", None) if bindings is not None else None
                        resolved_enum = (
                            _resolve_condition_enum(value.split("."), bindings, effects_map)
                            if isinstance(effects_map, dict)
                            else None
                        )
                        if _is_number(resolved_enum):
                            value = resolved_enum
                        elif isinstance(resolved_enum, bool):
                            value = 1 if resolved_enum else 0
                        else:
                            raise DslError(f"Cannot resolve enum value for '{name}': '{value}'", arg["loc"], "S001")
                elif ptype in {"member", "enum"}:
                    if isinstance(value, str) and from_string:
                        raise DslError(
                            f"String literal not allowed for member/enum parameter '{name}'",
                            arg["loc"],
                            "S001",
                        )
                elif ptype in {"bool", "boolean"}:
                    if isinstance(value, str) and from_string:
                        raise DslError(
                            f"String literal not allowed for boolean parameter '{name}'",
                            arg["loc"],
                            "S001",
                        )
                elif ptype in {"color", "vec4"}:
                    if isinstance(value, str) and from_string:
                        raise DslError(
                            f"String literal not allowed for color parameter '{name}'",
                            arg["loc"],
                            "S001",
                        )
                    if ptype == "vec4" and isinstance(value, _HexColor) and len(value) == 3:
                        value = [*value, 1]
                    elif isinstance(value, str) and from_bare_ident:
                        if "default" in pspec:
                            value = (
                                list(pspec["default"])
                                if isinstance(pspec["default"], (list, tuple))
                                else pspec["default"]
                            )
                    elif not is_automation_value(value):
                        if isinstance(value, list):
                            valid_len = (len(value) == 4) if ptype == "vec4" else (len(value) in (3, 4))
                        else:
                            valid_len = False
                        valid_vec = (
                            not isinstance(value, _VectorValue)
                            or (
                                len(value) == value.width
                                and (value.width == 4 if ptype == "vec4" else value.width in (3, 4))
                            )
                        )
                        if not (
                            isinstance(value, list)
                            and valid_len
                            and valid_vec
                            and all(_is_number(item) for item in value)
                        ):
                            _push_s002(f"Argument out of range for '{name}' in {call_name}()")
                            if "default" in pspec:
                                value = (
                                    list(pspec["default"])
                                    if isinstance(pspec["default"], (list, tuple))
                                    else pspec["default"]
                                )
                elif ptype == "vec3":
                    if isinstance(value, str) and from_string:
                        raise DslError(
                            f"String literal not allowed for vec3 parameter '{name}'",
                            arg["loc"],
                            "S001",
                        )
                    if isinstance(value, _HexColor) and len(value) >= 3:
                        value = list(value[:3])
                    elif isinstance(value, str) and from_bare_ident:
                        if "default" in pspec:
                            value = (
                                list(pspec["default"])
                                if isinstance(pspec["default"], (list, tuple))
                                else pspec["default"]
                            )
                    elif not is_automation_value(value):
                        valid_vec = not isinstance(value, _VectorValue) or value.width == 3
                        if not (
                            isinstance(value, list)
                            and len(value) == 3
                            and valid_vec
                            and all(_is_number(item) or is_automation_value(item) for item in value)
                        ):
                            _push_s002(f"Argument out of range for '{name}' in {call_name}()")
                            if "default" in pspec:
                                value = (
                                    list(pspec["default"])
                                    if isinstance(pspec["default"], (list, tuple))
                                    else pspec["default"]
                                )
                elif ptype in {"vec2", "mat3"} and isinstance(value, str) and from_string:
                    raise DslError(
                        f"String literal not allowed for numeric parameter '{name}' "
                        '- strings are only valid for type: "string" parameters',
                        arg["loc"],
                        "S001",
                    )

            if ptype == "vec3" and isinstance(value, list) and any(
                item is _UNSUPPORTED_INPUT for item in value
            ):
                default_vec = pspec.get("default")
                value = [
                    (default_vec[idx] if isinstance(default_vec, (list, tuple)) and idx < len(default_vec) else 0)
                    if item is _UNSUPPORTED_INPUT
                    else item
                    for idx, item in enumerate(value)
                ]
            if ptype == "member" and bindings is not None and isinstance(value, str):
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


_STARTER_PIPELINE_INPUTS = frozenset({
    "inputTex", "inputTex3d", "inputGeo", "inputXyz", "inputVel", "inputRgba", "src",
    "o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7",
})


def _is_starter(spec):
    # A mixer that reads only its parameters and local textures can supply
    # its own image. Check the source routes, not the shader uniform names.
    if spec["kind"] == "generator":
        return True
    if isinstance(spec.get("starter"), bool):
        return spec["starter"]
    if spec["kind"] != "mixer":
        return False
    textures = spec.get("textures") or {}
    for render_pass in normalize_passes(spec.get("passes")):
        for route in (render_pass.get("inputs") or {}).values():
            if isinstance(route, str) and (
                route in _STARTER_PIPELINE_INPUTS or (route.startswith("global_") and route not in textures)
            ):
                return False
    return True


def _skip_literal(call):
    """The `_skip` marker's literal value on this call, or None.

    Only a literal boolean carries the 2.x step metadata. Any other spelling
    of the name (a number, a let) is left to the parameter check, which is
    what reports it, so a mistyped marker is never a silent omission.
    """
    for arg in reversed(call.get("args") or ()):
        if arg.get("name") == "_skip":
            return arg["value"] if isinstance(arg["value"], bool) else None
    return None


def _check_skipped_args(effect_id, spec, call):
    """Validate a skipped call's argument names without compiling a value.

    The step is omitted, so nothing it would have drawn is consumed: no
    occurrence, no seed draw, no inline chain expansion. The names are still
    checked against the effect's parameters, so a misspelt argument is a
    compile error on a skipped call exactly as on a live one.
    """
    param_specs = spec["params"]
    param_names = list(param_specs)
    aliases = spec.get("paramAliases") or {}
    args = call.get("args") or ()
    named = len(args) > 0 and args[0]["name"] is not None
    for index, arg in enumerate(args):
        supplied = arg["name"] if named else (param_names[index] if index < len(param_names) else None)
        if named and supplied in {"_id", "_drawOp"}:
            continue
        if named and supplied == "_skip" and isinstance(arg["value"], bool):
            continue
        name = aliases.get(supplied, supplied) if named else supplied
        if not name or name not in param_specs:
            bad = supplied if supplied else f"argument {index + 1}"
            raise DslError(f'Unknown parameter "{bad}" for {effect_id}; accepted: {", ".join(param_names)}', arg["loc"])


def _first_unset_input(spec, provided, kinds):
    for pname, pspec in (spec.get("params") or {}).items():
        if pspec.get("type") in kinds and pname not in provided:
            return pname
    return None


def _writes(chain_node):
    calls = chain_node.get("calls") or ()
    return bool(calls) and calls[-1].get("kind") == "Call" and calls[-1].get("name") in {"write", "write3d"}


def _compile_chain(chain, bindings, search, effects, inline=False, legacy_1x=False, inline_key=None):
    steps = []
    has_image = False
    has_volume = False
    starts_with_generator = False
    open_loop = None

    def process_call(raw_call):
        nonlocal has_image, has_volume, starts_with_generator, open_loop
        if raw_call.get("kind") == "Subchain":
            for entry in raw_call["body"]:
                process_call(entry)
            return
        if raw_call.get("kind") == "Use":
            outer_pending = bindings.pending_names

            def expand_in_chain(part, declare_item):
                body = part["body"]
                for index, item in enumerate(body):
                    kind = item.get("kind")
                    if kind == "Binding":
                        declare_item(item)
                    elif kind == "ChainTail" or (kind == "Chain" and not _writes(item)):
                        # A body chain sees the body's remaining lets as pending,
                        # on top of the program's, so reading either reports S003.
                        bindings.pending_names = (outer_pending or set()) | {
                            later["name"]
                            for later in body[index + 1:]
                            if later.get("kind") == "Binding"
                        }
                        for sub in item["calls"]:
                            process_call(sub)
                    else:
                        raise DslError(
                            f"part '{part['name']}' holds statements; use it on its own, as use({part['name']})",
                            raw_call["loc"],
                        )

            try:
                bindings.with_use(raw_call, expand_in_chain)
            finally:
                bindings.pending_names = outer_pending
            return
        at_start = len(steps) == 0
        call = raw_call
        binding = bindings.get(call["name"])
        if binding is not None:
            if binding["kind"] == "alias":
                call = {**call, "name": binding["name"]}
            elif binding["kind"] == "partial":
                stored = binding["call"]
                merged = _merge_partial(stored, call)
                captured = stored.get("_deferred_draw")
                if inline and captured is not None and not merged.get("namespace"):
                    # A partial declared while its callee still named a chain
                    # saved no draw but did stamp the occurrence its declaration
                    # would resolve under. If a later let rebound that callee to
                    # an effect alias, the saved call is the texture the
                    # declaration captured: resolve it now against the saved
                    # source and occurrence instead of reporting an unknown
                    # effect under the old chain name.
                    named = bindings.get(merged["name"])
                    if isinstance(named, dict) and named.get("kind") == "alias":
                        merged = {**merged, "name": named["name"], "_captured_draw": captured}
                call = merged
                if inline:
                    # A saved call supplied to a texture parameter resolves its
                    # callee at the point of use: the merged arguments stay as
                    # the declaration wrote them, but the draw belongs to the
                    # partial the callee name holds now. Only a bare-argument
                    # partial qualifies: a rebound callee that itself takes
                    # arguments (a mixer such as `blendMode(blendTex: c)`) is
                    # expanded as written, so its own input diagnostics stand.
                    used = bindings.get(call["name"])
                    target = (used or {}).get("call") if isinstance(used, dict) else None
                    if (
                        isinstance(used, dict)
                        and used.get("kind") == "partial"
                        and used.get("draw") is not None
                        and isinstance(target, dict)
                        and not target.get("namespace")
                        and target.get("name")
                        and not target.get("args")
                    ):
                        call = {**call, "name": target["name"], "_use_draw": used["draw"]}
                else:
                    call = merged
            else:
                namespaces = [call["namespace"]] if call.get("namespace") else search
                is_builtin = not call.get("namespace") and call["name"] in {"read", "write", "write3d", "read3d"}
                if not is_builtin and _resolve_effect(call["name"], namespaces, effects) is None:
                    raise DslError(f'Binding "{_binding_name(call["name"])}" is not callable', call["loc"])
        namespaces = [call["namespace"]] if call.get("namespace") else search
        effect_id = _resolve_effect(call["name"], namespaces, effects)
        spec = effects.get(effect_id)
        if spec is not None and not (legacy_1x or bindings.legacy_1x) and _skip_literal(call) is True:
            # A skipped step is omitted before anything about it is compiled:
            # no draw occurrence is claimed and no argument chain is expanded,
            # so the argument chains' own draws and the following calls draw in
            # their original order. That is the same compile as typing the call
            # out of the chain, which is what the marker means.
            _check_skipped_args(effect_id, spec, call)
            return
        key = op = None
        if bindings.program_seed is not None and spec is not None:
            op = _literal_arg(call, "_drawOp") or effect_id.replace("/", ".")
            captured = call.get("_captured_draw")
            if captured is not None:
                # Only the stamp this inline site writes names a captured
                # draw; an ordinary `_resolved_deferred` still draws through
                # `element_key` as its own use.
                label = _literal_arg(call, "_id")
                if label:
                    # The first use claims its `_id`, exactly as element_key
                    # claims a held draw's; a repeat draws positionally under
                    # the saved occurrence instead of reusing the same key.
                    if label in bindings.claimed_ids:
                        label = None
                    else:
                        bindings.claimed_ids.add(label)
                occurrence = label or captured["name"]
                key = f"{captured['let_key']}/{draw_key_effect_name(op)}@{occurrence}"
                # A use inside a part draws under that use's scope, exactly as
                # element_key stamps a held draw whose scope differs.
                scope = bindings.draw_scope()
                if scope and scope != captured["scope"]:
                    key = f"{scope}/outer/{key}"
            else:
                held = (
                    raw_call.get("_held_draw")
                    or call.get("_use_draw")
                    or (binding or {}).get("draw")
                )
                key = bindings.element_key(raw_call, op, held=held, inline_key=inline_key)
        outer_pending = bindings.pending
        bindings.pending = []
        try:
            args = _resolve_args(call["args"], bindings, key, op, spec)
        finally:
            inline_chains = bindings.pending
            bindings.pending = outer_pending
        if call["name"] == "read":
            if (
                not at_start
                or len(args) != 1
                or not _is_surface(args[0]["value"])
                or not _IMAGE_SURFACE_RE.match(args[0]["value"].get("name") or "")
            ):
                raise DslError("read(surface) must begin a chain", call["loc"])
            steps.append({"kind": "read", "surface": args[0]["value"]["name"], "loc": call["loc"]})
            has_image = True
            return
        if call["name"] == "write":
            target = _terminal_surface_name(args[0]["value"]) if len(args) == 1 else None
            if open_loop is not None:
                raise DslError("loopBegin must be closed by loopEnd before write", call["loc"])
            if not has_image or target is None:
                raise DslError("write(surface) requires a current image", call["loc"])
            steps.append({"kind": "write", "surface": target, "loc": call["loc"]})
            return
        if call["name"] == "write3d":
            if at_start:
                raise DslError("Expected effect or IO function name", call["loc"])
            if open_loop is not None:
                raise DslError("loopBegin must be closed by loopEnd before write", call["loc"])
            _reject_bad_volume_target(call)
            references = _volume_references(call)
            if not references:
                raise DslError("Expected surface reference", call["loc"])
            steps.append({"kind": "write3d", "volume": references[0], "geometry": references[1], "loc": call["loc"]})
            return
        if call["name"] == "read3d":
            _reject_bad_volume_target(call)
        references = _read3d_references(call) if call["name"] == "read3d" and at_start else None
        if references:
            steps.append({"kind": "read3d", "volume": references[0], "geometry": references[1], "loc": call["loc"]})
            has_volume = True
            return
        if effect_id is None:
            raise DslError(f'Unknown effect "{_binding_name(call["name"])}" in search namespaces {", ".join(namespaces)}', call["loc"])
        domain = spec.get("domain", "image")
        inline_starter = False
        received_image = has_image
        received_volume = has_volume
        if domain == "volume-generator":
            if not at_start and not (spec.get("iterated") and has_volume):
                if legacy_1x or spec.get("starter") is False:
                    raise DslError(f"Generator {effect_id} must begin a chain", call["loc"])
                inline_starter = True
            if at_start:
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
        elif _is_starter(spec):
            if not at_start:
                if legacy_1x or spec.get("starter") is False:
                    raise DslError(f"Generator {effect_id} must begin a chain", call["loc"])
                inline_starter = True
                # An inline starter opens a new 2D segment: the runtime bundle
                # after it carries no volume/geometry (_effect_step_inputs
                # releases them, _chain_bundle reports volume None), so a later
                # volume-filter/renderer must not see the upstream volume.
                has_volume = False
            else:
                starts_with_generator = True
            has_image = True
        elif not has_image:
            passes = normalize_passes(spec.get("passes"))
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
        # A local `_seed` restarts this element's keys at the canonical op name
        # (no @occurrence and no enclosing/inline key), so the same `_seed`
        # draws the same seed for every occurrence of an effect. It is step
        # metadata either way, so it never survives into the step params.
        element_seed = params.pop("_seed", None)
        if key is not None:
            _inherit_seeds(
                bindings.program_seed if element_seed is None else element_seed,
                key if element_seed is None else draw_key_effect_name(op),
                op, spec, params, provided,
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
            id_scope = bindings.id_scope()
            step["element_id"] = element_id
            if id_scope:
                step["idScope"] = id_scope
            identity = element_identity(step)
            step["state_key"] = element_state_key(identity, effect_id.replace("/", "."))
        if inline_chains:
            step["inlineChains"] = inline_chains
        steps.append(step)

    for element in chain["calls"]:
        process_call(element)
    if open_loop is not None:
        raise DslError("loopBegin must be closed by loopEnd before the chain ends", open_loop)
    if not inline and starts_with_generator and (not steps or steps[-1]["kind"] not in {"write", "write3d"}):
        raise DslError("Generator chain must end with write(oN)", chain["loc"])
    return {"steps": steps, "loc": chain["loc"]}


def _rebinds_builtin_name(name, bindings):
    """True when `name` is bound to a let, so the built-in no longer answers to it.

    `let c = solid()` captures the callee name `solid`. If any later `let` with
    this name declares a constructed partial or a plain-name alias of one
    (`let solid = noise()`, `let solid = noise`), a copy of `c` must look the
    callee up again and use that binding rather than falling back to the
    built-in effect that still answers to `solid` — even when the rebound let
    ends up naming the same effect.
    """
    bound = bindings.get(name)
    return isinstance(bound, dict) and bound.get("kind") in {"partial", "alias"}


def _alias_binding(value, bindings):
    if not isinstance(value, dict) or value.get("kind") != "identifier" or "." in value["name"]:
        return None
    bound = bindings.get(value["name"])
    if bound is not None:
        return bound if bound["kind"] in {"partial", "alias", "chain"} else None
    if _resolve_effect(value["name"], bindings.search, bindings.effects):
        return {"kind": "alias", "name": value["name"]}
    return None


def _alias_of(name, bindings):
    """Register a copy of `name`'s current binding under a fresh private name."""
    captured = name
    pending = bindings.pending_names or ()
    while captured in bindings or captured in pending:
        captured += "'"
    bindings[captured] = bindings[name]
    return captured


def _capture_value(node, bindings, captured, in_arg=False):
    """Copy a parsed let value, capturing the bound names its arguments mention.

    `let c = blendMode(blendTex: c())` must keep the `c` that was bound when it
    was declared, so a later `let c = ...` cannot change what this let reads.
    Every bound name inside an argument is captured once per let, under a
    private alias of its current binding. A callee outside the arguments (the
    value's own call name, a chain's call names) is left to resolve where it is
    used, so `let noise = 5` plus `noise(scaleX: noise)` still calls the effect.
    A capture copies an earlier binding; it never re-reads the let being
    declared, so this cannot recurse.
    """
    if isinstance(node, list):
        return [_capture_value(item, bindings, captured, in_arg) for item in node]
    if not isinstance(node, dict):
        return node
    kind = node.get("kind")
    if kind == "identifier":
        name = node["name"]
        if in_arg and name in bindings:
            if name not in captured:
                captured[name] = _alias_of(name, bindings)
            return {**node, "name": captured[name]}
        return dict(node)
    if kind == "Call":
        out = dict(node)
        name = out["name"]
        # A bound *value* in callee position is a parameter alias, not an
        # effect being shadowed: `let noise = 5` then `noise(scaleX: noise)`
        # still calls the effect, with its arguments captured as usual.
        if in_arg and name in bindings and bindings[name]["kind"] != "value":
            if name not in captured:
                captured[name] = _alias_of(name, bindings)
            out["name"] = captured[name]
        out["args"] = _capture_value(node.get("args") or [], bindings, captured, True)
        return out
    if kind == "Chain":
        return {**node, "calls": _capture_value(node["calls"], bindings, captured, in_arg)}
    if kind == "Subchain":
        return {**node, "body": _capture_value(node.get("body") or [], bindings, captured, in_arg)}
    # An `_id:` origin marker is shared, not copied: every copy of a saved call
    # must charge the same marker, so a second use of that `_id:` raises S011
    # instead of each copy getting a fresh, unused one.
    return {
        key: (value if key == "_id_origin" else _capture_value(value, bindings, captured, in_arg))
        for key, value in node.items()
    }


def _surface_reads(value, bindings):
    """Bare surface argument reads of a let's effect partial value.

    Only a declaration that is an unresolved effect call (a partial such as
    `blendMode(blendTex: ...)`) has surface parameters; anything else, including
    an oscillator or an enum literal, contributes no reads.
    """
    if not isinstance(value, dict) or value.get("kind") != "Call" or value.get("name") in _VALUE_CALLS:
        return ()
    effect = _resolve_effect(value["name"], bindings.search, bindings.effects)
    params = ((bindings.effects.get(effect) or {}).get("params") or {}) if effect else {}
    reads = []
    for arg in value.get("args") or ():
        if not isinstance(arg, dict):
            continue
        if (params.get(arg.get("name")) or {}).get("type") != "surface":
            continue
        read = arg.get("value")
        if isinstance(read, dict) and read.get("kind") == "identifier":
            reads.append((read["name"], read.get("loc")))
    return reads


def _follow_surface_partial(name, declared, bindings, path, visited):
    """Follow one earlier partial's surface arguments, each name at most once."""
    if name in visited:
        return None
    visited.add(name)
    entry = bindings.get(name)
    if not isinstance(entry, dict) or entry.get("kind") != "partial":
        return None
    for read, _loc in _surface_reads(entry.get("call"), bindings):
        if read == declared:
            return [*path, declared]
        found = _follow_surface_partial(read, declared, bindings, [*path, read], visited)
        if found is not None:
            return found
    return None


def _follow_bare_alias(name, declared, bindings, path, visited):
    """Follow a chain of bare effect-name aliases back to the let being declared.

    `let a = noise` binds `a` to the effect itself; `let noise = a` would then
    declare `noise` as an alias of an alias of the name it is declaring, so
    expanding it never reaches an effect. Only alias bindings are followed, so a
    copy of an already-bound partial (`let a = noise()` then `let noise = a`) is
    not a cycle, and a visited set bounds the walk to one expansion per name.
    """
    if name in visited:
        return None
    visited.add(name)
    entry = bindings.get(name)
    if not isinstance(entry, dict) or entry.get("kind") != "alias":
        return None
    target = entry.get("name")
    if not isinstance(target, str) or "." in target:
        return None
    if target == declared:
        return [*path, declared]
    return _follow_bare_alias(target, declared, bindings, [*path, target], visited)


def _declaration_cycle(binding, bindings):
    """Follow a new let's bare surface arguments back to the let being declared.

    Returns `(names, loc)` for the first surface argument read that would expand
    the let being declared forever, else None. `let b = blendMode(blendTex: b)`
    reads the binding it declares, so engine pre.47 reports S001 at declaration
    even when the let is never used.

    A bare alias value is followed the same way: `let a = noise` then
    `let noise = a` declares `noise` through an alias of itself, so it reports
    S001 at the declaration even when neither let is used.

    Only a name this let is the first declaration of is checked; a redeclaration
    keeps its earlier capture (`_capture_value` aliases it), so `let b = noise()`
    then `let b = blendMode(blendTex: b)` still compiles. Only an actual bare
    surface parameter of an effect partial is followed, and only through
    partials already declared: `let a = blendMode(blendTex: b)` then
    `let b = blendMode(blendTex: a)` reports the cycle while declaring `b`,
    because `a` is by then a captured partial. A forward name that no earlier
    let declares is left alone, as is `c()` in callee position or any non-surface
    argument. A visited set bounds the walk to one expansion per name.
    """
    declared = binding["name"]
    if declared in bindings:
        return None
    value = binding["value"]
    if isinstance(value, dict) and value.get("kind") == "identifier" and "." not in value["name"]:
        # A bare effect-name alias chain back to this let: `let a = noise` then
        # `let noise = a` never reaches an effect, so report it at declaration.
        target = value["name"]
        entry = bindings.get(target)
        loc = value.get("loc")
        if isinstance(entry, dict) and entry.get("kind") == "alias":
            found = _follow_bare_alias(target, declared, bindings, [declared, target], set())
            if found is not None:
                return (found, loc)
    visited = set()
    for name, loc in _surface_reads(binding["value"], bindings):
        if name == declared:
            return ([declared, declared], loc)
        if name in bindings:
            found = _follow_surface_partial(name, declared, bindings, [declared, name], visited)
            if found is not None:
                return (found, loc)
    return None


def _direct_self_alias(binding):
    """Location of a let whose entire value is a bare read of the name it declares.

    The pinned CPU compiler refuses every such let with S001, whether or not the
    name already has a binding. A call of the name (let b = b()) and a copy of
    another name (let a = b) are valid.
    """
    value = binding.get("value")
    if not isinstance(value, dict) or value.get("kind") != "identifier":
        return None
    if value["name"] != binding["name"] or "." in value["name"]:
        return None
    return value.get("loc")


def _declare_binding(binding, bindings):
    """Declares one let. Statement order (upstream 9cc041d0): a chain sees only the
    lets declared at or before its own statement index; a later `let` of the same
    name reassigns it for later statements; reading a pending name reports S003.
    A bare identifier value must name something resolvable now (an earlier
    binding, an alias, or an effect), as upstream's declareVar requires.

    A replacement let that reads a bound name in its arguments
    (`let c = blendMode(blendTex: c())`) captures the binding that name had
    before the let, so a later `let c = ...` cannot change what this let reads.
    Every bound name in the let's arguments is captured at declaration under a
    fresh private name; callee names are left to resolve where they are used."""
    # A let whose own value reads the name it declares — bare (`let b = b`) or as
    # a surface argument (`let b = blendMode(blendTex: b)`, or a name an earlier
    # partial reads back to it) — can never resolve, so report the cycle at
    # declaration rather than only if some later chain happens to expand it.
    # This runs before capture, which would otherwise alias an earlier binding
    # of the same name.
    self_alias = _direct_self_alias(binding)
    if self_alias is not None:
        name = binding["name"]
        raise DslError(f"Automation cycle detected: {_binding_cycle([name, name])}", self_alias, "S001")
    cycle = _declaration_cycle(binding, bindings)
    if cycle is not None:
        names, loc = cycle
        raise DslError(f"Automation cycle detected: {_binding_cycle(names)}", loc, "S001")
    binding["value"] = _capture_value(binding["value"], bindings, {})
    value = binding["value"]
    _mark_let_ids(value)
    if isinstance(value, dict) and value.get("kind") == "Chain":
        if bindings.program_seed is not None:
            bindings.hold_draws(value["calls"], bindings.let_key(binding["name"]))
        bindings[binding["name"]] = {"kind": "chain", "chain": value}
        return
    if isinstance(value, dict) and value.get("kind") == "Call" and value.get("name") not in _VALUE_CALLS:
        # A partial keeps its call unresolved. Its arguments resolve where it is
        # called, as upstream's validator substitutes a symbol at each use.
        callee = value
        if not value.get("namespace"):
            # Calling a bare-name effect alias (`let a = noise` then `a()`) is a
            # call of the effect itself: upstream substitutes the symbol at each
            # use, so the partial is `noise(...)`, never an unknown effect `a`.
            named = bindings.get(value["name"])
            if isinstance(named, dict) and named.get("kind") == "alias":
                callee = {**value, "name": named["name"]}
                # The substitute resolves a bare alias, so the stamp an earlier
                # chain declaration saved becomes resolvable now. A copy through
                # a plain name keeps the seed key of the saved call: the copy
                # re-declares this call, so it must draw under the occurrence
                # and let key the original declaration reserved.
                callee["_resolved_deferred"] = value.get("_deferred_draw") or value.get("_held_draw")
        partial = {"kind": "partial", "call": callee}
        if bindings.program_seed is not None:
            bindings.hold_draws([callee], bindings.let_key(binding["name"]))
            partial["draw"] = callee.get("_held_draw")
        if not value.get("namespace"):
            target = bindings.get(value["name"])
            if isinstance(target, dict) and target.get("kind") == "partial":
                partial["call"] = _merge_partial(target["call"], callee)
                if callee.get("_deferred_draw"):
                    partial["call"]["_deferred_draw"] = callee["_deferred_draw"]
        bindings[binding["name"]] = partial
        return
    alias = _alias_binding(value, bindings)
    if alias is not None:
        if (
            alias["kind"] == "partial"
            and isinstance(alias.get("call"), dict)
            and not alias["call"].get("namespace")
            and (
                _resolve_effect(alias["call"]["name"], bindings.search, bindings.effects) is None
                or _rebinds_builtin_name(alias["call"]["name"], bindings)
            )
        ):
            # The copied capture's callee no longer names an effect (a later let
            # rebound it), so re-declare the held call under the destination name
            # to keep the captured chain reachable through the copy.
            return _declare_binding({**binding, "value": alias["call"]}, bindings)
        if bindings.program_seed is not None and alias["kind"] in {"partial", "chain"}:
            # A copy of an effect partial or chain counts as its own let draw, so
            # a later `let` draws the next index; the copy keeps the original binding.
            bindings.let_key(binding["name"])
        bindings[binding["name"]] = alias
        return
    if (
        isinstance(value, dict)
        and value.get("kind") == "identifier"
        and "." not in value["name"]
        and value["name"] in ("null", "undefined")
    ):
        # S004 is a declaration-time check at the value token, before any name
        # lookup: `null`/`undefined` are not bindable values, so a let may not
        # assign them even where nothing ever reads the name. Reporting it here
        # rather than at the later read keeps the location on the token.
        raise DslError("Cannot assign null or undefined", value.get("loc"), "S004")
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
            identity = element_identity(step)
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
                    entry["id"] = identity
                media_steps.append(entry)
            if state_key is not None and identity is not None:
                ek = {"op": op, "key": state_key}
                if media_texture_id is not None:
                    ek["mediaTextureId"] = media_texture_id
                element_keys[identity] = ek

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
    if not legacy_1x and ast.get("seed") is not None:
        bindings.program_seed = ast["seed"]["value"]
    _collect_ids([*[b["value"] for b in ast["bindings"]], *ast["chains"]], bindings.body_ids)
    for part in ast.get("parts") or ():
        if part["name"] in bindings.parts:
            raise DslError(f"part '{part['name']}' is declared twice", part["loc"])
        for item in part["body"]:
            if item.get("kind") == "Binding" and item["name"].startswith("_"):
                raise DslError(
                    f"part '{part['name']}': a let name may not start with '_': '{item['name']}'",
                    part["loc"],
                )
        bindings.parts[part["name"]] = part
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

    def _compile_statement(statement):
        calls = statement.get("calls") or ()
        if len(calls) == 1 and calls[0].get("kind") == "Use":
            return _compile_part_statement(calls[0])
        if any(call.get("kind") == "Use" for call in calls) and not _writes(statement):
            raise DslError("Chain must have explicit write()", statement["loc"])
        return [_compile_chain(statement, bindings, ast["search"], active_effects, legacy_1x=legacy_1x)]

    def _compile_part_statement(use_node):
        """Compile one `use` statement: every chain the part body expands to.

        A part body has only these statements. Its `let`s therefore declare in
        body order, and a chain sees only the lets at or before its own body
        index, exactly as a program chain sees the lets declared before it.
        Declaring the whole body up front let a body chain read a later local
        let, which left that name in the plan unresolved.
        """
        out_chains = []
        outer_pending = bindings.pending_names

        def compile_part_body(part, declare_item):
            next_item = 0
            # A body chain reports an unassigned read of a later body `let`
            # the same way a program chain does, so the pending set follows
            # the body's own declaration order on top of the program's.
            def sync_pending(after_index):
                bindings.pending_names = (outer_pending or set()) | {
                    later["name"]
                    for later in part["body"][after_index + 1:]
                    if later.get("kind") == "Binding"
                }

            def declare_through_item(index):
                nonlocal next_item
                while next_item < len(part["body"]) and next_item <= index:
                    if part["body"][next_item].get("kind") == "Binding":
                        declare_item(part["body"][next_item])
                    next_item += 1

            for index, item in enumerate(part["body"]):
                if item.get("kind") == "Binding":
                    continue
                if item.get("kind") != "Chain":
                    raise DslError(
                        f"part '{part['name']}' continues a chain; use it in a chain",
                        use_node["loc"],
                    )
                declare_through_item(index)
                sync_pending(index)
                sub_calls = item.get("calls") or ()
                if (
                    len(sub_calls) == 1
                    and sub_calls[0].get("kind") == "Call"
                    and sub_calls[0].get("name") == "camera"
                    and not sub_calls[0].get("namespace")
                ):
                    raise DslError(
                        "camera() is a program statement: write it in the program body, not inside a block",
                        sub_calls[0]["loc"],
                    )
                if _writes(item):
                    out_chains.extend(_compile_statement(item))
                else:
                    raise DslError(
                        f"part '{part['name']}' continues a chain; use it in a chain",
                        use_node["loc"],
                    )
            # Lets after the body's last chain still declare here, with the same
            # declaration-time checks a program's trailing lets get after its
            # last chain. Skipping them dropped those checks for this path.
            bindings.pending_names = outer_pending
            declare_through_item(len(part["body"]) - 1)

        try:
            bindings.with_use(use_node, compile_part_body)
        finally:
            bindings.pending_names = outer_pending
        return out_chains

    chains = []
    for chain_index, chain in enumerate(ast["chains"]):
        bindings.statement_index = chain_index
        declare_cameras_before(chain_index)
        declare_through(chain_index)
        # pendingNames covers the whole chain compile, including inline chains:
        # every argument position reports a pending read, as upstream does.
        bindings.pending_names = {binding["name"] for binding in ast["bindings"][next_binding:]}
        try:
            chains.extend(_compile_statement(chain))
        finally:
            bindings.pending_names = None
    declare_cameras_before(float("inf"))
    declare_through(float("inf"))

    last_written = None
    for chain in chains:
        for step in chain["steps"]:
            # `none` is the discard target, not a surface, so it never becomes
            # the implicit render surface.
            if step["kind"] == "write" and step["surface"] != "none":
                last_written = step["surface"]
    render_surface = ast["render"]["name"] if ast["render"] else last_written
    if not render_surface:
        raise DslError("No render surface specified and no write() found - add render(oN) or write(oN)", ast["loc"])

    element_keys, media_steps = _assign_plan_media_steps(chains, active_effects)

    plan = {
        "search": list(ast["search"]),
        "shaders": shaders,
        "gamut": ast["gamut"]["value"] if ast.get("gamut") else None,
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
