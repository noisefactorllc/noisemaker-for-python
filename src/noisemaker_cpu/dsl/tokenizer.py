"""Tokenize a Polymorphic DSL program — port of noisemaker-cpu src/dsl/tokenize.js.

Emits the same token stream (numbers, colors, strings, surfaces oN, keywords,
identifiers, punctuation, operators) so the Python parser can consume it exactly
as the JS parser does. Each token is a dict with type/lexeme/value plus its
source location (sourceName/line/column/index).
"""

from __future__ import annotations

import json
import re

from .error import DslError

KEYWORDS = {"search", "let", "render", "true", "false", "subchain"}
PUNCTUATION = set("()[]{},.:=;")
OPERATORS = set("+-*/%")

_WS = re.compile(r"\s")
_HEX = re.compile(r"[0-9a-fA-F]")
# ASCII digits only: `\d` also matches non-ASCII digits (U+0662, U+FF18), which
# the JS lexer treats as unexpected characters, not as numbers or surface refs.
_DIGIT = re.compile(r"[0-9]")
_IDENT_START = re.compile(r"[A-Za-z_]")
_IDENT_CONT = re.compile(r"[A-Za-z0-9_]")
_SURFACE = re.compile(r"^o[0-9]+$")


def tokenize_dsl(source, options=None):
    options = options or {}
    if not isinstance(source, str):
        raise TypeError("DSL source must be a string")
    source_name = options.get("sourceName", "<dsl>")
    # A leading byte-order mark is an encoding signature, not source text:
    # drop exactly one so the first token still reports line 1 column 1. A
    # U+FEFF anywhere else stays an ordinary (and therefore invalid) byte.
    if source[:1] == "\ufeff":
        source = source[1:]
    tokens = []
    length = len(source)
    state = {"index": 0, "line": 1, "column": 1}

    def at(offset):
        pos = state["index"] + offset
        return source[pos] if 0 <= pos < length else ""

    def start():
        return {
            "sourceName": source_name,
            "line": state["line"],
            "column": state["column"],
            "index": state["index"],
        }

    def advance():
        char = source[state["index"]]
        state["index"] += 1
        if char == "\n":
            state["line"] += 1
            state["column"] = 1
        else:
            state["column"] += 1
        return char

    def push(ttype, lexeme, location, value=None):
        tokens.append({"type": ttype, "lexeme": lexeme, "value": value, **location})

    while state["index"] < length:
        char = source[state["index"]]
        if _WS.match(char):
            advance()
            continue
        if char == "/" and at(1) == "/":
            while state["index"] < length and source[state["index"]] != "\n":
                advance()
            continue
        if char == "/" and at(1) == "*":
            location = start()
            advance()
            advance()
            while state["index"] < length and not (source[state["index"]] == "*" and at(1) == "/"):
                advance()
            if state["index"] >= length:
                raise DslError("Unterminated block comment", location, code="L003")
            advance()
            advance()
            continue

        location = start()
        if char == "#":
            lexeme = advance()
            while _HEX.match(at(0)):
                lexeme += advance()
            # Canonical 2.x takes the whole [0-9a-fA-F] run as the literal and
            # accepts only #RGB, #RRGGBB and #RRGGBBAA. A run of another length
            # is invalid, and so is one that stops against an identifier
            # character: `#123g` must not lex as "#123" + "g". Both are the
            # unexpected-character diagnostic at the '#'.
            if len(lexeme) not in (4, 7, 9) or _IDENT_CONT.match(at(0)):
                raise DslError(f"Unexpected character {json.dumps(char)}", location)
            push("color", lexeme, location)
            continue
        if source.startswith('"""', state["index"]):
            advance()
            advance()
            advance()
            value = ""
            while True:
                if state["index"] >= length:
                    raise DslError("Unterminated triple-quoted string", location, code="L002")
                if source.startswith('"""', state["index"]):
                    advance()
                    advance()
                    advance()
                    break
                if source[state["index"]] == "\\":
                    # Same rule as the single-quoted form: a backslash and the
                    # character after it stay verbatim, so `\"""` keeps the
                    # quote inside the string instead of closing it early.
                    value += advance()
                    if state["index"] >= length:
                        raise DslError("Unterminated triple-quoted string", location, code="L002")
                    value += advance()
                else:
                    value += advance()
            push("string", value, location, value)
            continue
        if char in ('"', "'"):
            quote = char
            advance()
            value = ""
            while state["index"] < length and source[state["index"]] != quote:
                # A bare break of any spelling ends the literal: CRLF must not
                # slip through as "CR is one column, LF is the line break".
                if source[state["index"]] in ("\n", "\r"):
                    raise DslError("Unterminated string", location, code="L002")
                if source[state["index"]] == "\\":
                    # A backslash plus a CRLF terminator is a line continuation:
                    # all three characters stay verbatim and the literal keeps
                    # going on the next row.
                    if source.startswith("\\\r\n", state["index"]):
                        value += advance()
                        value += advance()
                        value += advance()
                        continue
                    # Backslash and the character it precedes stay verbatim:
                    # no escape decoding, no backslash removal.
                    value += advance()
                    if state["index"] >= length:
                        raise DslError("Unterminated string", location, code="L002")
                    value += advance()
                else:
                    value += advance()
            if state["index"] >= length:
                raise DslError("Unterminated string", location, code="L002")
            advance()
            push("string", value, location, value)
            continue
        if _DIGIT.match(char) or (char == "." and _DIGIT.match(at(1))):
            lexeme = ""
            while _DIGIT.match(at(0)):
                lexeme += advance()
            if at(0) == ".":
                lexeme += advance()
                while _DIGIT.match(at(0)):
                    lexeme += advance()
            if at(0) in ("e", "E"):
                lexeme += advance()
                if at(0) in ("+", "-"):
                    lexeme += advance()
                while _DIGIT.match(at(0)):
                    lexeme += advance()
            try:
                number = float(lexeme)
            except ValueError:
                # A truncated exponent like "1e" — keep every DSL failure a
                # located DslError rather than leaking a bare ValueError.
                raise DslError(f"Invalid numeric literal {json.dumps(lexeme)}", location) from None
            push("number", lexeme, location, number)
            continue
        if _IDENT_START.match(char):
            lexeme = advance()
            while _IDENT_CONT.match(at(0)):
                lexeme += advance()
            if _SURFACE.match(lexeme):
                ttype = "surface"
            elif lexeme in KEYWORDS:
                ttype = "keyword"
            else:
                ttype = "identifier"
            push(ttype, lexeme, location)
            continue
        if char in PUNCTUATION:
            advance()
            push("punctuation", char, location)
            continue
        if char in OPERATORS:
            advance()
            push("operator", char, location)
            continue
        raise DslError(f"Unexpected character {json.dumps(char)}", location)

    tokens.append(
        {
            "type": "eof",
            "lexeme": "",
            "value": None,
            "sourceName": source_name,
            "line": state["line"],
            "column": state["column"],
            "index": state["index"],
        }
    )
    return tokens
