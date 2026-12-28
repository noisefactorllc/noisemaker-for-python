"""String escape sequences inside 2.x DSL literals (stdlib unittest, offline).

The canonical Noisemaker 2.x lexer (``shaders/src/lang/lexer.js``) is not
vendored in this checkout (that submodule directory is empty), so a direct
side-by-side comparison against it is *not checked* here. Pinned instead is the
contract this port already ships and its neighbour suites assert: a backslash
and the character after it stay verbatim in the token value, so standard
escapes survive lexing, parsing and compilation losslessly and denote exactly
the canonical character after one standard decode step. Raw (unescaped)
newlines still end a quoted string with a located diagnostic.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import compile_dsl, parse_dsl
from noisemaker_cpu.dsl.error import DslError, format_diagnostic
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl
from noisemaker_cpu.renderer import _meta

BS = "\\"  # one literal backslash in DSL source
Q = '"'
SQ = "'"


def tokens(source):
    return [t for t in tokenize_dsl(source) if t["type"] != "eof"]


def located(source):
    return [(t["type"], t["value"], t["line"], t["column"]) for t in tokens(source)]


def decode(value):
    """Decode an ASCII escape payload the way a consumer would."""
    return value.encode("latin-1").decode("unicode_escape")


def unterminated(source):
    try:
        tokenize_dsl(source)
    except DslError as error:
        return error
    raise AssertionError("expected DslError for %r" % (source,))


class StandardEscapeTest(unittest.TestCase):
    ESCAPES = (("n", "\n"), ("t", "\t"), ("r", "\r"), ("\\", "\\"), ('"', '"'), ("'", "'"))

    def test_escapes_stay_verbatim_and_denote_the_canonical_character(self):
        for mark, canonical in self.ESCAPES:
            with self.subTest(escape=BS + mark):
                raw = "a" + BS + mark + "b"
                found = located(Q + raw + Q)
                self.assertEqual(found, [("string", raw, 1, 1)])
                self.assertEqual(decode(raw), "a" + canonical + "b")

    def test_escaped_backslash_denotes_one_real_backslash(self):
        self.assertEqual(decode(BS + BS), BS)
        self.assertEqual(len(decode(BS + BS)), 1)

    def test_single_quoted_escapes_keep_the_same_pairs(self):
        canonical = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"'}
        for mark, expected in canonical.items():
            with self.subTest(escape=BS + mark):
                raw = "x" + BS + mark + "y"
                self.assertEqual(located(SQ + raw + SQ), [("string", raw, 1, 1)])
                self.assertEqual(decode(raw), "x" + expected + "y")

    def test_escape_does_not_raise_a_line_break(self):
        # `\n` is two source characters, so the following token stays on row 1.
        self.assertEqual(located(Q + "a" + BS + "n" + Q + " k"),
                         [("string", "a" + BS + "n", 1, 1), ("identifier", None, 1, 7)])

    def test_escapes_reach_the_ast_intact(self):
        raw = "l1" + BS + "nl2" + BS + "t" + BS + BS + "c" + BS + Q + "q"
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q + raw + Q + ").write(o0)\n"
            "render(o0)"
        )
        arg = parse_dsl(source)["chains"][0]["calls"][1]["args"][0]
        self.assertEqual((arg["name"], arg["value"]), ("text", raw))
        self.assertEqual((arg["loc"]["line"], arg["loc"]["column"]), (2, 34))
        self.assertEqual(decode(arg["value"]), "l1\nl2\t\\c\"q")

    def test_escapes_reach_the_compiled_plan_intact(self):
        raw = "a" + BS + "tb" + BS + BS + "c"
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q + raw + Q + ").write(o0)\n"
            "render(o0)"
        )
        plan = compile_dsl(source, _meta()["effects"])
        self.assertEqual(plan["chains"][0]["steps"][1]["params"]["text"], raw)


class EscapedBackslashBeforeClosingQuoteTest(unittest.TestCase):
    def test_double_backslash_terminates_the_string_cleanly(self):
        body = "foo" + BS + BS
        self.assertEqual(located(Q + body + Q + " k"),
                         [("string", body, 1, 1), ("identifier", None, 1, 9)])

    def test_next_token_keeps_its_type_and_column(self):
        found = located(Q + "c:" + BS + BS + "tmp" + Q + " " + Q + "z" + Q)
        self.assertEqual(found[0], ("string", "c:" + BS + BS + "tmp", 1, 1))
        self.assertEqual(found[1], ("string", "z", 1, 11))

    def test_single_backslash_still_swallows_the_quote(self):
        error = unterminated(Q + "foo" + BS + Q)
        self.assertEqual((error.line, error.column), (1, 1))
        self.assertIn("Unterminated string", str(error))


class UnicodeLiteralTest(unittest.TestCase):
    TEXT = "héllo→世界"

    def test_utf8_literal_survives_with_accurate_positions(self):
        self.assertEqual(located(Q + self.TEXT + Q + " k"),
                         [("string", self.TEXT, 1, 1), ("identifier", None, 1, 12)])

    def test_astral_character_is_one_token_column(self):
        # Columns count code points here; the JS engine's UTF-16 code-unit
        # counting was not checked (lexer.js is absent).
        self.assertEqual(located(Q + "😀" + Q + " y"),
                         [("string", "😀", 1, 1), ("identifier", None, 1, 5)])

    def test_multiline_unicode_triple_quote_keeps_line_and_column(self):
        source = Q * 3 + "café\n日本語" + Q * 3 + " k"
        self.assertEqual(located(source),
                         [("string", "café\n日本語", 1, 1), ("identifier", None, 2, 8)])

    def test_unicode_with_escapes_reaches_the_ast(self):
        raw = "café" + BS + Q + "日本" + BS + "t"
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q + raw + Q + ").write(o0)\n"
            "render(o0)"
        )
        arg = parse_dsl(source)["chains"][0]["calls"][1]["args"][0]
        self.assertEqual(arg["value"], raw)
        self.assertEqual((arg["loc"]["line"], arg["loc"]["column"]), (2, 34))


class UnterminatedTrailingBackslashTest(unittest.TestCase):
    def test_plain_literal_at_eof_is_a_located_diagnostic(self):
        error = unterminated('"abc' + BS)
        self.assertEqual(str(error), "<dsl>:1:1: Unterminated string")
        self.assertIsInstance(error, SyntaxError)

    def test_single_quoted_literal_at_eof(self):
        self.assertEqual(str(unterminated("'abc" + BS)), "<dsl>:1:1: Unterminated string")

    def test_indented_literal_points_at_its_opening_quote(self):
        source = "x\n  " + Q + "abc" + BS
        error = unterminated(source)
        self.assertEqual((error.line, error.column), (2, 3))
        self.assertEqual(format_diagnostic(source, error).splitlines(),
                         [str(error), "  " + Q + "abc" + BS, "  ^"])

    def test_trailing_backslash_inside_a_chain(self):
        error = unterminated("search synth\nsolid().text(text: " + Q + "abc" + BS)
        self.assertEqual((error.line, error.column), (2, 20))
        self.assertIn("Unterminated string", str(error))

    def test_trailing_backslash_in_a_triple_quoted_literal(self):
        error = unterminated("x\n  " + Q * 3 + "abc" + BS)
        self.assertEqual((error.line, error.column), (2, 3))

    def test_escaped_backslash_at_eof_is_still_unterminated(self):
        self.assertEqual(unterminated(Q + "abc" + BS * 2).column, 1)


if __name__ == "__main__":
    unittest.main()
