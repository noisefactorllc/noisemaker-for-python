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

    def scan_string(location):
        """Consume one quoted literal and return its raw contents.

        Shared by the top-level loop and the arrow-body scanner so both read a
        literal exactly the same way: ``\"\"\"`` may span newlines and treats a
        backslash plus the next character verbatim; ``"``/``'`` may not cross a
        bare break (a backslash + CRLF is a continuation), and a backslash keeps
        the character after it verbatim. ``location`` is the opener, where an
        unterminated literal is reported.
        """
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
                    return value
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
        quote = advance()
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
        return value

    def scan_arrow():
        """Consume ``=>`` and its body as one opaque FUNC token.

        The body is raw source text, not re-lexed: it runs to a comma,
        semicolon, newline, unmatched closing bracket or end of input that sits
        at nesting depth zero. ``(``/``[``/``{`` open a level and their own
        closer closes it, so balanced delimiters -- and the commas and parens
        inside them -- stay in the body. Quoted literals and comments are
        copied verbatim, so a comma or paren inside one never ends the body.
        A body that is empty (only whitespace and comments), or that leaves a
        delimiter open or mismatched, is an unexpected-character (L001) error
        at the arrow's ``>``.
        """
        location = start()  # the "=" the lexeme starts at
        advance()  # "="
        arrow = start()  # the ">" the L001 diagnostic names
        advance()  # ">"
        while state["index"] < length and _WS.match(source[state["index"]]):
            advance()
        body_start = state["index"]
        # Closers still owed by the openers inside the body.
        open_closers = []
        # Comments and whitespace cannot carry an expression on their own.
        has_code = False
        while state["index"] < length:
            char = source[state["index"]]
            if char in "([{":
                open_closers.append({"(": ")", "[": "]", "{": "}"}[char])
                has_code = True
                advance()
                continue
            if char in ")]}":
                if not open_closers:
                    break  # depth 0: the body ends at this bracket
                if open_closers.pop() != char:
                    raise DslError(f"Unexpected character {json.dumps('>')}", arrow)
                advance()
                continue
            if not open_closers and char in ",;\n":
                break
            if not open_closers and char == "\r" and at(1) == "\n":
                break  # CRLF ends the body, leaving no stray CR in its text
            if char in ('"', "'"):
                scan_string(start())
                has_code = True
                continue
            if char == "/" and at(1) == "*":
                comment = start()
                advance()
                advance()
                while state["index"] < length and not (
                    source[state["index"]] == "*" and at(1) == "/"
                ):
                    advance()
                if state["index"] >= length:
                    raise DslError("Unterminated block comment", comment, code="L003")
                advance()
                advance()
                continue
            if char == "/" and at(1) == "/":
                # Stop before a CRLF terminator, not after its CR: the line
                # break is not body text, so no stray CR reaches the body.
                while state["index"] < length and source[state["index"]] != "\n" and not (
                    source[state["index"]] == "\r" and at(1) == "\n"
                ):
                    advance()
                continue
            if not _WS.match(char):
                has_code = True
            advance()
        body = source[body_start:state["index"]]
        if open_closers or not has_code:
            raise DslError(f"Unexpected character {json.dumps('>')}", arrow)
        push("FUNC", source[location["index"]:state["index"]], location, body)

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
        if char == "=" and at(1) == ">":
            scan_arrow()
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
        if source.startswith('"""', state["index"]) or char in ('"', "'"):
            value = scan_string(location)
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
