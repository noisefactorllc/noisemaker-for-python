"""Parse the DSL token stream into an AST — port of noisemaker-cpu src/dsl/parser.js.

Produces the same node shapes the JS parser does: a DslProgram with search
namespaces, `let` bindings, effect chains, and an optional render surface.
Value expressions carry precedence-correct arithmetic, vectors, arrays, colors,
enum-member identifiers, and canonical `read(oN)` surface references.
"""

from __future__ import annotations

import json
import math
import re
import sys

from .error import DslError
from .tokenizer import _WS, tokenize_dsl

_SHADERS_VERSION_RE = re.compile(r"^1(?:\.(?:0|[1-9][0-9]*)){0,2}$")
_MIGRATION_REV_RE = re.compile(r"^[0-9]+$")
_MAX_MIGRATION_REV = 4294967295
# Longest decimal rendering of any integer this parser converts back from
# digits: `_MAX_MIGRATION_REV` has 10 digits. A run with more significant
# digits than this is out of range for every caller, so the guard never needs
# int(): the host's string-conversion budget (sys.get_int_max_str_digits, which
# a host may lower below the 4300 default) cannot be tripped.
_MAX_SIGNIFICANT_DIGITS = len(str(_MAX_MIGRATION_REV))
# Longest digit run a surface reference may carry at all. This is the existing
# contract, not a conversion detail: a padded run longer than this is rejected
# like any other non-canonical target (tests/test_expander_target_validation.py
# pins `o0` + 4998 zeros as invalid), so it is checked before the value is.
_MAX_SURFACE_REF_DIGITS = 4300
# Canonical 2.x parser value-nesting budget. Parenthesised groups, array
# literals and chained unary operators all recurse through the value grammar,
# so a hostile program could otherwise drive the interpreter into an
# uncatchable RecursionError instead of a located syntax error.
_MAX_NESTING_DEPTH = 512
# Each value-nesting level costs several interpreter frames in this
# recursive-descent port, so the depth guard above can only do its job if the
# interpreter allows that many frames. Parsing temporarily raises the limit to
# this value and restores the previous one afterwards.
_PARSE_RECURSION_LIMIT = _MAX_NESTING_DEPTH * 6 + 1000


def is_program_camera_statement(chain):
    return (
        isinstance(chain, dict)
        and chain.get("kind") == "Chain"
        and len(chain.get("calls") or ()) == 1
        and chain["calls"][0].get("kind") == "Call"
        and chain["calls"][0].get("name") == "camera"
        and not chain["calls"][0].get("namespace")
    )


class _CameraChainNode(dict):
    """A top-level camera(...) statement stamped with planIndex and varsBefore."""


class _BindingNode(dict):
    """A `let` binding AST node.

    Upstream 9cc041d0: statement order matters. The parser stamps each binding
    with planIndex (the number of chain statements written before it); a chain
    sees only the lets declared at or before its own index. The stamp lives as
    an attribute, mirroring upstream's non-enumerable Object.defineProperty so
    the node's dict content (and its JSON form) stays unchanged."""


class _PartNode(dict):
    """A top-level `part <name> { ... }` declaration stamped with planIndex."""


def _location(token):
    return {
        "sourceName": token["sourceName"],
        "line": token["line"],
        "column": token["column"],
        "index": token["index"],
    }


def _string_token_end(body, token):
    """Index just past a string token's raw source text.

    A string token's ``lexeme`` is its *decoded* value, so the raw span cannot
    be measured from it. Only the termination rules matter here, and they are
    the tokenizer's: a backslash keeps the next character verbatim (so an
    escaped quote does not close the literal), and a triple quote closes only
    on its own three characters. The token was already accepted, so a
    terminator always exists.
    """
    index = token["index"]
    quote = body[index]
    if body.startswith(quote * 3, index):
        index += 3
        while index < len(body) and not body.startswith(quote * 3, index):
            index += 2 if body[index] == "\\" else 1
        return min(index + 3, len(body))
    index += 1
    while index < len(body) and body[index] != quote:
        index += 2 if body[index] == "\\" else 1
    return min(index + 1, len(body))


def _digits_to_int(digits):
    """Convert an all-ASCII-digit run, or return None when it cannot be in range.

    Strips leading zeros first, so a padded run of any length shrinks to its
    significant digits and stays cheap. A run with more than
    ``_MAX_SIGNIFICANT_DIGITS`` significant digits is larger than every value
    this module converts, so ``None`` is returned without calling ``int()``:
    that keeps the guard independent of sys.get_int_max_str_digits().
    """
    significant = digits.lstrip("0")
    if not significant:
        return 0
    if len(significant) > _MAX_SIGNIFICANT_DIGITS:
        return None
    return int(significant)


def _index_location(body, index):
    """Line/column of ``index``, with the tokenizer's line and column duties.

    Columns are one-based and count every character since the last LF, so a
    bare CR advances the column instead of resetting it, exactly as the lexer
    reports token columns.
    """
    return {
        "line": body.count("\n", 0, index) + 1,
        "column": index - body.rfind("\n", 0, index),
        "index": index,
    }


def _comment_tail_location(source, token):
    """Where ``Expected ")"`` lands when only comments follow ``token``.

    The tokenizer drops comments, so the token stream cannot point at them and
    the tail is rescanned with the lexer's own trivia rules: ``\\s`` is
    whitespace, ``//`` runs to the next LF (a bare CR does not end it), and
    ``/*`` runs to its ``*/``. The scan starts at the raw end of the last token
    the parser consumed, so no literal text is ever re-read as a comment.
    Returns the *first* comment opener's location, or ``None`` when the tail is
    only whitespace (the caller then keeps the ``eof`` location).
    """
    body = source[1:] if source[:1] == "\ufeff" else source
    index = _string_token_end(body, token) if token["type"] == "string" else token["index"] + len(token["lexeme"])
    length = len(body)
    first = None
    while index < length:
        char = body[index]
        if _WS.match(char):
            index += 1
            continue
        if body.startswith("//", index):
            if first is None:
                first = index
            while index < length and body[index] != "\n":
                index += 1
            continue
        if body.startswith("/*", index):
            if first is None:
                first = index
            close = body.find("*/", index + 2)
            index = length if close < 0 else close + 2
            continue
        return _index_location(body, index)
    return None if first is None else _index_location(body, first)


def _to_number(node, loc):
    if not isinstance(node, (int, float)) or isinstance(node, bool):
        raise DslError("Expected number", node.get("loc", loc) if isinstance(node, dict) else loc)
    return node


def _divide(left, right):
    # Upstream numbers are IEEE doubles: x/0 is +/-Infinity and 0/0 is
    # NaN, with -0 keeping the divisor's sign. Python raises instead.
    if right == 0:
        if left == 0 or (isinstance(left, float) and math.isnan(left)):
            return math.nan
        return math.copysign(math.inf, math.copysign(1.0, left) * math.copysign(1.0, right))
    return left / right


class _HexColor(list):
    """Hex literal with the public list representation of an RGB(A) value."""


def _parse_color(lexeme):
    hexit = lexeme[1:]
    if len(hexit) == 3:
        hexit = "".join(char + char for char in hexit)
    values = [int(hexit[offset : offset + 2], 16) / 255 for offset in (0, 2, 4)]
    if len(hexit) == 8:
        values.append(int(hexit[6:8], 16) / 255)
    return _HexColor(values)


_PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2, "%": 2}


def _deferred_binary(lexeme, left, right, loc):
    """A binary node kept unfolded until compile time."""
    return {"kind": "binary", "operator": lexeme, "left": left, "right": right, "loc": loc}


def _is_deferred(node):
    """True for a node the parser must keep unfolded for the compiler.

    A deferred `x % 0` stays deferred through negation too, so a unary node
    is deferred exactly when the node it wraps is.
    """
    if not isinstance(node, dict):
        return False
    if node.get("kind") == "unary":
        return _is_deferred(node.get("argument"))
    return node.get("kind") == "binary"


def _modulo(left, right):
    """Truncating remainder, as the JS `%` the oracle runs.

    JS (and GLSL/Rust) keep the dividend's sign: -7 % 3 is -1, not Python's 2.
    math.fmod has exactly those IEEE-754 semantics, except that it raises for
    an infinite dividend where JS answers NaN (`1e999 % 2`), which the fold
    below turns back into NaN. A zero divisor never reaches here: the caller
    keeps that expression deferred.
    """
    try:
        return math.fmod(left, right)
    except ValueError:
        # `Infinity % 2` is NaN in JS, and NaN is what the fold must produce.
        return math.nan


class _Parser:
    def __init__(self, tokens, source=""):
        self.tokens = tokens
        self.source = source
        self.current = 0
        self._nesting_depth = 0

    def _enter_nesting(self):
        """Count one value-nesting level, rejecting past the canonical budget."""
        self._nesting_depth += 1
        if self._nesting_depth > _MAX_NESTING_DEPTH:
            raise DslError(
                f"Expression nesting exceeds the maximum depth of {_MAX_NESTING_DEPTH}",
                _location(self.peek()),
            )

    def peek(self, offset=0):
        return self.tokens[min(self.current + offset, len(self.tokens) - 1)]

    def previous(self):
        return self.tokens[self.current - 1]

    def at_end(self):
        return self.peek()["type"] == "eof"

    def check(self, lexeme):
        return self.peek()["type"] != "string" and self.peek()["lexeme"] == lexeme

    def match(self, *lexemes):
        if self.peek()["type"] == "string" or self.peek()["lexeme"] not in lexemes:
            return False
        self.current += 1
        return True

    def consume(self, lexeme, message=None, blame_trailing_comment=False):
        if not self.check(lexeme):
            token = self.peek()
            location = _location(token)
            if blame_trailing_comment and token["type"] == "eof":
                # A tail of only comments reports where the first one starts;
                # any real token after them blames that token, as always.
                blamed = _comment_tail_location(self.source, self.previous())
                if blamed is not None:
                    location = {"sourceName": token["sourceName"], **blamed}
            raise DslError(message or f'Expected "{lexeme}"', location)
        token = self.tokens[self.current]
        self.current += 1
        return token

    def identifier(self, message="Expected identifier"):
        token = self.peek()
        if token["type"] != "identifier":
            raise DslError(message, _location(token))
        self.current += 1
        return token

    def _is_shaders_directive_start(self):
        start = self.peek()
        if start["type"] != "identifier" or start["lexeme"] != "shaders":
            return False
        nxt = self.peek(1)
        return not (nxt["type"] == "punctuation" and nxt["lexeme"] in ("(", "."))

    def _is_migration_directive_start(self):
        start = self.peek()
        if start["type"] != "identifier" or start["lexeme"] != "migration":
            return False
        nxt = self.peek(1)
        return not (nxt["type"] == "punctuation" and nxt["lexeme"] in ("(", "."))

    def _is_seed_directive_start(self):
        start = self.peek()
        if start["type"] != "identifier" or start["lexeme"] != "seed":
            return False
        nxt = self.peek(1)
        return not (nxt["type"] == "punctuation" and nxt["lexeme"] in ("(", "."))

    def parse_seed_directive(self, ast):
        start = self.peek()
        self.current += 1
        if ast["seed"] is not None:
            raise DslError("Only one seed directive is allowed per program", _location(start), "P011")
        if ast["chains"] or ast["bindings"] or ast["parts"] or ast["cameraStatements"] or ast["render"] is not None:
            raise DslError("'seed' directive must appear before other statements", _location(start), "P011")
        if not ast["search"]:
            raise DslError("'seed' directive must follow the search directive", _location(start), "P011")
        token = self.peek()
        digits = token["lexeme"].lstrip("0") or "0"
        if (token["type"] != "number" or not re.fullmatch(r"[0-9]+", token["lexeme"])
                or len(digits) > 10 or int(digits) > 0xFFFFFFFF):
            raise DslError("The seed must be a whole number from 0 to 4294967295", _location(token), "P011")
        self.current += 1
        return {"value": int(digits), "loc": _location(start)}

    def _is_gamut_directive_start(self):
        start = self.peek()
        if start["type"] != "identifier" or start["lexeme"] != "gamut":
            return False
        nxt = self.peek(1)
        return not (nxt["type"] == "punctuation" and nxt["lexeme"] in ("(", "."))

    def parse_gamut_directive(self, ast):
        start = self.peek()
        if not self._is_gamut_directive_start():
            return None
        self.current += 1
        if ast["gamut"] is not None:
            raise DslError("Only one gamut directive is allowed per program", _location(start), "P012")
        if ast["chains"] or ast["bindings"] or ast["parts"] or ast["cameraStatements"] or ast["render"] is not None:
            raise DslError("'gamut' directive must appear before other statements", _location(start), "P012")
        if not ast["search"]:
            raise DslError("'gamut' directive must follow the search directive", _location(start), "P012")
        value = self.peek()
        if value["type"] != "identifier" or value["lexeme"] != "p3":
            raise DslError("The gamut must be p3", _location(value), "P012")
        self.current += 1
        while self.match(";"):
            continue
        return {"value": "p3", "loc": _location(start)}

    def parse_migration_directive(self, ast):
        start = self.peek()
        if not self._is_migration_directive_start():
            return None
        self.current += 1
        # Guard order is part of the contract: duplicate, then placement, then
        # the search requirement, then the revision value. All four carry P013.
        if ast["migration"] is not None:
            raise DslError(
                "Only one migration directive is allowed per program",
                _location(start),
                "P013",
            )
        if ast["chains"] or ast["bindings"] or ast["parts"] or ast["cameraStatements"] or ast["render"] is not None:
            raise DslError(
                "'migration' directive must appear before other statements",
                _location(start),
                "P013",
            )
        if not ast["search"]:
            raise DslError(
                "'migration' directive must follow the search directive",
                _location(start),
                "P013",
            )
        value = self.peek()
        revision = (
            _digits_to_int(value["lexeme"])
            if value["type"] == "number" and _MIGRATION_REV_RE.match(value["lexeme"])
            else None
        )
        if revision is None or not (1 <= revision <= _MAX_MIGRATION_REV):
            raise DslError(
                "The migration revision must be a whole number from 1 to 4294967295",
                _location(value),
                "P013",
            )
        self.current += 1
        while self.match(";"):
            continue
        return {"value": revision, "loc": _location(start)}

    def parse_shaders_pragma(self, ast):
        start = self.peek()
        if not self._is_shaders_directive_start():
            return None
        self.current += 1
        if ast["shaders"] is not None:
            raise DslError("Only one shaders directive is allowed per program", _location(start), "P014")
        if ast["chains"] or ast["bindings"] or ast["parts"] or ast["cameraStatements"] or ast["render"] is not None:
            raise DslError("'shaders' directive must appear before other statements", _location(start), "P014")
        if not ast["search"]:
            raise DslError("'shaders' directive must follow the search directive", _location(start), "P014")
        first = self.peek()
        if first["type"] != "number" or first["line"] != start["line"]:
            raise DslError(
                "The shaders version must be a 1.x version (1, 1.0, or 1.0.353)",
                _location(first),
                "P014",
            )
        prev = self.tokens[self.current]
        self.current += 1
        version = prev["lexeme"]
        while (
            self.peek()["type"] == "number"
            and self.peek()["lexeme"].startswith(".")
            and self.peek()["line"] == prev["line"]
            and self.peek()["column"] == prev["column"] + len(prev["lexeme"])
        ):
            prev = self.tokens[self.current]
            self.current += 1
            version = f"{version}{prev['lexeme']}"
        trailing = self.peek()
        if (
            trailing["line"] == start["line"]
            and trailing["type"] != "eof"
            and not (trailing["type"] == "punctuation" and trailing["lexeme"] == ";")
        ):
            raise DslError(
                f"Unexpected token '{trailing['lexeme']}' in shaders directive",
                _location(trailing),
                "P014",
            )
        if not _SHADERS_VERSION_RE.match(version):
            raise DslError(
                f"The shaders version '{version}' must be a 1.x version (1, 1.0, or 1.0.353)",
                _location(first),
                "P014",
            )
        parts = version.split(".")
        precision = "major" if len(parts) == 1 else ("minor" if len(parts) == 2 else "patch")
        while self.match(";"):
            continue
        return {"version": version, "precision": precision, "loc": _location(start)}

    def parse_program(self):
        ast = {
            "kind": "DslProgram",
            "search": [],
            "shaders": None,
            "gamut": None,
            "seed": None,
            "migration": None,
            "bindings": [],
            "cameraStatements": [],
            "chains": [],
            "parts": [],
            "render": None,
            "loc": _location(self.peek()),
        }
        if self._is_shaders_directive_start():
            self.parse_shaders_pragma(ast)
        if self._is_gamut_directive_start():
            self.parse_gamut_directive(ast)
        if self._is_migration_directive_start():
            self.parse_migration_directive(ast)
        if self._is_seed_directive_start():
            self.parse_seed_directive(ast)
        if self.match("search"):
            while True:
                namespace = self.peek()
                if namespace["type"] != "identifier" and not (
                    namespace["type"] == "keyword" and namespace["lexeme"] == "render"
                ):
                    raise DslError("Expected namespace after search", _location(namespace), "P004")
                if ast["search"] and namespace["line"] != self.previous()["line"]:
                    # A comma must be followed by another namespace on the same
                    # line. Without this the list swallowed the next statement's
                    # head ("noise", "render", "filter") as a namespace.
                    raise DslError("Expected namespace after search", _location(namespace), "P004")
                self.current += 1
                ast["search"].append(namespace["lexeme"])
                if not self.match(","):
                    break
            self.match(";")
        while not self.at_end():
            if self.match(";"):
                continue
            if self._is_shaders_directive_start():
                ast["shaders"] = self.parse_shaders_pragma(ast)
                continue
            if self._is_seed_directive_start():
                ast["seed"] = self.parse_seed_directive(ast)
                continue
            if self._is_gamut_directive_start():
                ast["gamut"] = self.parse_gamut_directive(ast)
                continue
            if self._is_migration_directive_start():
                ast["migration"] = self.parse_migration_directive(ast)
                continue
            if self.match("search"):
                # A second `search`, or one written after any other statement,
                # is a directive placement error — not a chain. Without this it
                # fell through to parse_chain and reported the misleading
                # "Expected effect or IO function name" at the keyword.
                if ast["search"]:
                    raise DslError(
                        "Only one search directive is allowed per program",
                        _location(self.previous()),
                        "P004",
                    )
                raise DslError(
                    "'search' directive must appear before other statements",
                    _location(self.previous()),
                    "P004",
                )
            if self.at_part_decl():
                part = self.parse_part_decl()
                part.planIndex = len(ast["chains"])
                ast["parts"].append(part)
            elif self.match("let"):
                binding = self.parse_binding(self.previous())
                binding.planIndex = len(ast["chains"])
                ast["bindings"].append(binding)
            elif self.match("render"):
                if ast["render"]:
                    raise DslError("Program may only declare one render surface", _location(self.previous()))
                start = self.previous()
                self.consume("(")
                ast["render"] = self.parse_surface()
                ast["render"]["loc"] = _location(start)
                self.consume(")")
                self.match(";")
            else:
                chain = self.parse_chain()
                self.match(";")
                if is_program_camera_statement(chain):
                    cam_node = _CameraChainNode(chain)
                    cam_node.planIndex = len(ast["chains"])
                    cam_node.varsBefore = len(ast["bindings"])
                    ast["cameraStatements"].append(cam_node)
                else:
                    ast["chains"].append(chain)
        return ast

    def parse_binding(self, start, in_part_body=False):
        name = self.identifier("Expected binding name after let")
        self.consume("=")
        expression_start = self.peek()
        if (
            self.at_end()
            or self.check("}")
            or (
                expression_start["type"] == "keyword"
                and expression_start["lexeme"] not in ("true", "false")
            )
        ):
            # The canonical 2.x engine names this case explicitly and reports it
            # at the token that would have started the right-hand side (EOF,
            # `}`, or a keyword statement such as `render`/`let`/`search`),
            # never at the `=`. `true`/`false` are values, not statements, so a
            # boolean may sit on the line after the `=`.
            raise DslError("Expected expression after '='", _location(expression_start))
        value_call_start = self.peek()["lexeme"] in ("vec2", "vec3", "vec4")
        if self.peek()["type"] == "identifier" and self.peek(1)["lexeme"] == "(" and not value_call_start:
            value = self.to_use(self.parse_call())
            is_part_tail_dot = in_part_body and self.peek()["line"] > self.previous()["line"]
            if self.is_punctuation(".") and not is_part_tail_dot:
                value = self.parse_expression_chain(value, in_part_body=in_part_body)
        else:
            value = self.parse_value_expression()
        self.match(";")
        return _BindingNode({"kind": "Binding", "name": name["lexeme"], "value": value, "loc": _location(start)})

    def at_part_decl(self):
        return (
            self.peek()["type"] == "identifier"
            and self.peek()["lexeme"] == "part"
            and self.peek(1)["type"] == "identifier"
            and self.peek(2)["type"] == "punctuation"
            and self.peek(2)["lexeme"] == "{"
        )

    def parse_part_decl(self):
        start = self.tokens[self.current]
        self.current += 1
        name = self.identifier("Expected part name")
        body = self.parse_block(part=True)
        return _PartNode({"kind": "PartDecl", "name": name["lexeme"], "body": body, "loc": _location(start)})

    def parse_block(self, part=False):
        self.consume("{")
        body = []
        while not self.check("}"):
            if self.at_end():
                raise DslError("Expect '}'", _location(self.peek()))
            if self.match(";"):
                continue
            if part and self.is_punctuation("."):
                start = self.peek()
                body.append({"kind": "ChainTail", "calls": self.parse_chain_tail(), "loc": _location(start)})
            elif self.match("let"):
                body.append(self.parse_binding(self.previous(), in_part_body=part))
            else:
                body.append(self.parse_chain())
            self.match(";")
        self.consume("}")
        return body

    def to_use(self, call):
        if call["kind"] != "Call" or call["name"] != "use":
            return call
        positional = [arg for arg in call["args"] if arg["name"] is None]
        if len(positional) != 1:
            raise DslError("use() takes one part, and its other arguments by name", call["loc"])
        return {
            "kind": "Use",
            "target": positional[0]["value"],
            "args": [arg for arg in call["args"] if arg["name"] is not None],
            "loc": call["loc"],
        }

    def parse_chain_tail(self):
        calls = []
        while self.match("."):
            if self.at_subchain():
                calls.append(self.parse_subchain())
            elif self.peek()["type"] == "identifier" and self.check("write3d"):
                calls.append(self.parse_write3d())
            else:
                calls.append(self.to_use(self.parse_call()))
        return calls

    def parse_chain(self):
        first = self.to_use(self.parse_call())
        calls = [first, *self.parse_chain_tail()]
        return {"kind": "Chain", "calls": calls, "loc": first["loc"]}

    def is_punctuation(self, lexeme):
        return self.peek()["type"] == "punctuation" and self.check(lexeme)

    def at_subchain(self):
        return self.peek()["type"] == "keyword" and self.check("subchain")

    def parse_write3d(self):
        name = self.identifier()
        self.consume("(")

        def reference():
            token = self.peek()
            if token["type"] == "surface":
                return self.parse_surface()
            if token["type"] != "identifier":
                raise DslError("Expected surface reference", _location(token))
            self.current += 1
            return {"kind": "identifier", "name": token["lexeme"], "loc": _location(token)}

        volume = reference()
        self.consume(",")
        geometry = reference()
        self.consume(")")
        return {
            "kind": "Call",
            "name": "write3d",
            "args": [{"name": None, "value": value, "loc": value["loc"]} for value in (volume, geometry)],
            "argMode": "positional",
            "loc": _location(name),
        }

    def parse_expression_chain(self, first, in_part_body=False):
        calls = [first]
        while self.is_punctuation(".") and not (in_part_body and self.peek()["line"] > self.previous()["line"]):
            self.current += 1
            if self.at_subchain():
                calls.append(self.parse_subchain())
                continue
            call = self.parse_call()
            if call["name"] in {"write", "write3d"}:
                raise DslError("Expected effect or IO function name", call["loc"])
            calls.append(call)
        return {"kind": "Chain", "calls": calls, "loc": first["loc"]}

    def parse_subchain(self):
        start = self.peek()
        self.current += 1
        self.consume("(")
        meta = {"name": None, "id": None}
        if self.peek()["type"] == "string":
            meta["name"] = self.peek()["value"]
            self.current += 1
        else:
            while self.peek()["type"] == "identifier" and self.peek(1)["lexeme"] == ":":
                key_token = self.identifier()
                self.consume(":")
                value_token = self.peek()
                if value_token["type"] != "string":
                    # Only `name` and `id` take strings; any other value is a
                    # hard error reported at the value, not at the key.
                    raise DslError("Subchain name and id must be strings", _location(value_token))
                value = value_token["value"]
                self.current += 1
                if key_token["lexeme"] in meta:
                    # Last value wins; unknown keys are discarded.
                    meta[key_token["lexeme"]] = value
                # A trailing comma is allowed and a missing one only warns
                # upstream, so both keep the argument loop going.
                self.match(",")
        # A `)` missing at the end of the argument list is blamed on the first
        # trailing comment when nothing but comments follows it, and on the
        # first non-comment token otherwise.
        self.consume(")", blame_trailing_comment=True)
        self.consume("{")
        body = []
        # An empty body is rejected: the token after `{` must be the `.` that
        # starts a body call, so `subchain("n") {}` reports at the `}`.
        while True:
            self.consume(".")
            call = self.parse_call()
            if call["name"] in {"write", "write3d"}:
                raise DslError("Expected effect or IO function name", call["loc"])
            body.append(call)
            if self.check("}"):
                break
        self.consume("}")
        return {
            "kind": "Subchain",
            "name": meta["name"] or None,
            "id": meta["id"] or None,
            "body": body,
            "loc": _location(start),
        }

    def from_call(self, call):
        if call["argMode"] != "positional" or len(call["args"]) != 2:
            return call
        namespace, target = (arg["value"] for arg in call["args"])
        inner = (
            target["calls"][0]
            if isinstance(target, dict) and target.get("kind") == "Chain" and len(target["calls"]) == 1
            else None
        )
        if (
            not isinstance(namespace, dict)
            or namespace.get("kind") != "identifier"
            or not inner
            or inner.get("kind") != "Call"
            or inner["name"] in {"read", "read3d", "write", "write3d"}
        ):
            return call
        return {**inner, "namespace": namespace["name"]}

    def parse_call(self):
        name = self.identifier("Expected effect or IO function name")
        self.consume("(")
        # A call is a value-nesting level too: its arguments recurse through the
        # value grammar (and `noise(noise(...))` recurses through parse_call
        # itself), so the enclosing call must draw on the same budget as a
        # group, an array literal or a unary sign. Flat chains stay unbounded
        # because each call leaves the level before the next sibling starts.
        self._enter_nesting()
        try:
            args, mode = self._parse_call_args(name)
        finally:
            self._nesting_depth -= 1
        call = {"kind": "Call", "name": name["lexeme"], "args": args, "argMode": mode, "loc": _location(name)}
        return self.from_call(call) if call["name"] == "from" else call

    def _parse_call_args(self, name):
        args = []
        mode = None
        if not self.check(")"):
            while True:
                # A comma here is an empty slot (leading, doubled, or trailing
                # before `)`). It cannot start an argument, so report the empty
                # slot itself rather than letting it fall through as a
                # positional one — which would misreport `a: 1,,` as a
                # positional/named mix.
                if self.check(","):
                    raise DslError("Expected DSL value", _location(self.peek()))
                is_named = self.peek()["type"] == "identifier" and self.peek(1)["lexeme"] == ":"
                next_mode = "named" if is_named else "positional"
                if mode and mode != next_mode and name["lexeme"] not in ("midi", "audio", "use"):
                    raise DslError("Cannot mix positional and named arguments", _location(self.peek()))
                mode = next_mode
                arg_name = None
                if is_named:
                    arg_name = self.identifier()["lexeme"]
                    self.consume(":")
                start = self.peek()
                args.append({"name": arg_name, "value": self.parse_value_expression(), "loc": _location(start)})
                if not self.match(","):
                    break
                # A trailing comma before the closing paren is allowed, exactly
                # as in the canonical 2.x parser: leave the loop for `)`
                # instead of reading the paren as the next argument. At EOF the
                # same exit keeps the unclosed `(` reported as `Expected ")"`
                # rather than as a bogus argument-mode conflict.
                if self.check(")") or self.at_end():
                    break
        self.consume(")")
        return args, mode

    def parse_value_expression(self, min_precedence=0):
        left = self.parse_value_unary()
        while self.peek()["type"] == "operator" and _PRECEDENCE.get(self.peek()["lexeme"], -1) >= min_precedence:
            operator = self.tokens[self.current]
            self.current += 1
            op_loc = _location(operator)
            right = self.parse_value_expression(_PRECEDENCE[operator["lexeme"]] + 1)
            lexeme = operator["lexeme"]
            if _is_deferred(left) or _is_deferred(right):
                # A deferred `x % 0` and anything built on it stay nodes for
                # the compiler instead of failing the numeric coercion.
                left = _deferred_binary(lexeme, left, right, op_loc)
                continue
            lhs = _to_number(left, op_loc)
            rhs = _to_number(right, op_loc)
            if lexeme == "%":
                if rhs == 0:
                    # Upstream keeps `x % 0` as a binary node: JS would yield
                    # NaN here, and folding it would also lose the expression
                    # the compiler still has to see.  Fold nothing.
                    left = _deferred_binary("%", lhs, rhs, op_loc)
                    continue
                left = _modulo(lhs, rhs)
                continue
            left = (
                lhs + rhs
                if lexeme == "+"
                else lhs - rhs
                if lexeme == "-"
                else lhs * rhs
                if lexeme == "*"
                else _divide(lhs, rhs)
            )
        return left

    def parse_value_unary(self):
        if self.match("+"):
            self._enter_nesting()
            try:
                return self.parse_value_unary()
            finally:
                self._nesting_depth -= 1
        if self.match("-"):
            operator = self.previous()
            op_loc = _location(operator)
            self._enter_nesting()
            try:
                operand = self.parse_value_unary()
            finally:
                self._nesting_depth -= 1
            if _is_deferred(operand):
                # A deferred `x % 0` keeps its node shape under negation too.
                return {"kind": "unary", "operator": "-", "argument": operand, "loc": op_loc}
            return -_to_number(operand, op_loc)
        return self.parse_value_primary()

    def _reject_split_literal(self, token):
        """Reject a value such as ``1.2.3`` as one malformed literal.

        The tokenizer deliberately splits dotted runs into ``1.2`` + ``.3`` so
        the ``shaders`` pragma can reassemble a version triple. At a value site
        that split is a silently truncated number, so report the whole run.
        """
        lexeme = token["lexeme"]
        end_line = token["line"]
        end_column = token["column"] + len(lexeme)
        while (
            self.peek()["type"] == "number"
            and self.peek()["lexeme"].startswith(".")
            and self.peek()["line"] == end_line
            and self.peek()["column"] == end_column
        ):
            following = self.tokens[self.current]
            self.current += 1
            lexeme += following["lexeme"]
            end_column += len(following["lexeme"])
        if lexeme != token["lexeme"]:
            raise DslError(f"Invalid numeric literal {json.dumps(lexeme)}", _location(token))

    def parse_value_primary(self):
        token = self.peek()
        if token["type"] == "number":
            self.current += 1
            self._reject_split_literal(token)
            return token["value"]
        if token["type"] == "string":
            self.current += 1
            return token["value"]
        if token["lexeme"] == "true" or token["lexeme"] == "false":
            self.current += 1
            return token["lexeme"] == "true"
        if token["type"] == "color":
            self.current += 1
            return _parse_color(token["lexeme"])
        if token["type"] == "surface":
            return self.parse_surface()
        if self.match("["):
            self._enter_nesting()
            try:
                values = []
                if not self.check("]"):
                    while True:
                        values.append(self.parse_value_expression())
                        if not self.match(","):
                            break
                        # A trailing comma before the closing bracket is allowed.
                        if self.check("]"):
                            break
                self.consume("]")
            finally:
                self._nesting_depth -= 1
            return values
        if self.match("("):
            self._enter_nesting()
            try:
                value = self.parse_value_expression()
                self.consume(")")
            finally:
                self._nesting_depth -= 1
            return value
        if token["type"] == "identifier":
            self.current += 1
            name = token["lexeme"]
            if (
                name == "Math"
                and self.is_punctuation(".")
                and self.peek(1)["type"] == "identifier"
                and self.peek(1)["lexeme"] == "PI"
            ):
                self.current += 2
                return math.pi
            if name == "read3d" and self.is_punctuation("("):
                self.current -= 1
                call = self.parse_call()
                if (
                    len(call["args"]) == 1
                    and isinstance(call["args"][0]["value"], dict)
                    and call["args"][0]["value"].get("kind") == "identifier"
                ):
                    return call["args"][0]["value"]
                return self.parse_expression_chain(call)
            if name == "read" and self.match("("):
                if self.peek()["type"] == "identifier" and self.peek(1)["lexeme"] == ":":
                    argument_name = self.identifier()["lexeme"]
                    if argument_name not in ("surface", "tex"):
                        raise DslError(
                            'read() surface argument must be named "surface" or "tex"',
                            _location(self.previous()),
                        )
                    self.consume(":")
                surface = self.parse_surface()
                self.consume(")")
                if self.is_punctuation("."):
                    call = {
                        "kind": "Call",
                        "name": "read",
                        "args": [{"name": None, "value": surface, "loc": surface["loc"]}],
                        "argMode": "positional",
                        "loc": _location(token),
                    }
                    return self.parse_expression_chain(call)
                return surface
            if name in ("vec2", "vec3", "vec4") and self.match("("):
                values = []
                if not self.check(")"):
                    while True:
                        values.append(self.parse_value_expression())
                        if not self.match(","):
                            break
                self.consume(")")
                return {"kind": "vector", "width": int(name[-1]), "values": values, "loc": _location(token)}
            # Parse MIDI/audio calls only to warn and omit unsupported input.
            if name in ("osc", "midi", "audio") and self.peek()["lexeme"] == "(":
                self.current -= 1
                return self.parse_call()
            if self.is_punctuation("("):
                self.current -= 1
                return self.parse_expression_chain(self.parse_call())
            path = name
            while self.match("."):
                path += f".{self.identifier('Expected enum member')['lexeme']}"
            return {"kind": "identifier", "name": path, "loc": _location(token)}
        raise DslError("Expected DSL value", _location(token))

    def parse_surface(self):
        token = self.peek()
        if token["type"] != "surface":
            raise DslError("Expected surface reference", _location(token))
        self.current += 1
        digits = token["lexeme"][1:]
        # Two separate duties share this guard. A digit run longer than the
        # interpreter's int() string-conversion limit would raise a bare
        # ValueError out of the parser, so every DSL failure stays a located
        # DslError. The same cap is the pre-existing surface-reference contract:
        # an over-long zero-padded run is a non-canonical target and is
        # rejected, never quietly canonicalised to o0.
        if len(digits) > _MAX_SURFACE_REF_DIGITS:
            raise DslError("Surface reference must be o0 through o7", _location(token))
        index = _digits_to_int(digits)
        if index is None or index < 0 or index > 7:
            raise DslError("Surface reference must be o0 through o7", _location(token))
        return {"kind": "surface", "name": token["lexeme"], "loc": _location(token)}


def parse_dsl(source, options=None):
    # The value grammar is recursive-descent, so the depth guard inside the
    # parser needs interpreter headroom to fire before CPython's own limit does
    # (the caller's limit is restored afterwards, even on failure).
    previous_limit = sys.getrecursionlimit()
    if previous_limit < _PARSE_RECURSION_LIMIT:
        sys.setrecursionlimit(_PARSE_RECURSION_LIMIT)
    try:
        return _Parser(tokenize_dsl(source, options or {}), source).parse_program()
    finally:
        if sys.getrecursionlimit() != previous_limit:
            sys.setrecursionlimit(previous_limit)
