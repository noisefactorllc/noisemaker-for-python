"""String escape sequences inside 2.x DSL literals (stdlib unittest, offline).

The canonical Noisemaker 2.x lexer (``shaders/src/lang/lexer.js``) is not
vendored in this checkout (that submodule directory is empty), so a direct
side-by-side comparison against it is *not checked* here. Pinned instead is the
contract this port already ships and its neighbour suites assert: a backslash
and the character after it stay verbatim in the token value, so standard
escapes survive lexing, parsing and compilation losslessly and denote exactly
the canonical character after one standard decode step. Raw (unescaped)
newlines still end a quoted string with a located diagnostic.

The classes appended below pin the rest of the canonical 2.x contract: a
``\"\"\"`` body may hold a bare LF, CR or CRLF and its span advances a row per
LF (no LF, no row), a backslash + LF and a backslash + CRLF are line
continuations inside an ordinary literal, a bare break of any spelling ends an
ordinary literal at the opening quote (the ``L002``/``Unterminated string``
message), and an unclosed ``\"\"\"`` names the triple form instead. That last
message is the one lexer divergence this patch corrects; the neighbouring
suites never asserted it, so it was free to drift.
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


class EscapedQuoteTest(unittest.TestCase):
    def test_escaped_quote_does_not_end_the_literal_early(self):
        body = "a" + BS + Q + "b"
        self.assertEqual(located(Q + body + Q + " k"),
                         [("string", body, 1, 1), ("identifier", None, 1, 8)])

    def test_escaped_apostrophe_keeps_a_single_quoted_literal_open(self):
        body = "it" + BS + SQ + "s"
        self.assertEqual(located(SQ + body + SQ + " k"),
                         [("string", body, 1, 1), ("identifier", None, 1, 9)])


class MultilineTripleQuoteTest(unittest.TestCase):
    def test_body_is_one_token_and_the_next_token_lands_past_the_break(self):
        found = located(Q * 3 + "line1\nline2" + Q * 3 + " k")
        self.assertEqual(found[0], ("string", "line1\nline2", 1, 1))
        self.assertEqual(found[1], ("identifier", None, 2, 10))

    def test_each_lf_advances_one_row(self):
        found = located(Q * 3 + "a\nb\nc" + Q * 3 + " z")
        self.assertEqual((found[1][2], found[1][3]), (3, 6))

    def test_bare_break_of_every_spelling_stays_in_the_body(self):
        # Only LF counts a row: a lone or CRLF pair carries the CR as one
        # column of body text, never as an unterminated-literal error.
        for body in ("a\nb", "a\r\nb", "a\rb"):
            with self.subTest(body=body):
                self.assertEqual(located(Q * 3 + body + Q * 3), [("string", body, 1, 1)])

    def test_multiline_body_reaches_the_parser_value(self):
        body = "line1\nline2"
        source = "search synth\nlet s = solid().text(text: " + Q * 3 + body + Q * 3 + ")\nrender(o0)"
        arg = parse_dsl(source)["bindings"][0]["value"]["calls"][1]["args"][0]
        self.assertEqual((arg["name"], arg["value"]), ("text", body))
        self.assertEqual((arg["loc"]["line"], arg["loc"]["column"]), (2, 28))


class LineContinuationTest(unittest.TestCase):
    def test_backslash_lf_continues_on_the_next_row(self):
        body = "a" + BS + "\nb"
        self.assertEqual(located(Q + body + Q + " k"),
                         [("string", body, 1, 1), ("identifier", None, 2, 4)])

    def test_backslash_crlf_keeps_all_three_characters_and_one_row(self):
        body = "a" + BS + "\r\nb"
        self.assertEqual(located(Q + body + Q + " k"),
                         [("string", body, 1, 1), ("identifier", None, 2, 4)])

    def test_backslash_crlf_continues_a_single_quoted_literal_too(self):
        body = "a" + BS + "\r\nb"
        self.assertEqual(located(SQ + body + SQ), [("string", body, 1, 1)])

    def test_continued_literal_value_reaches_a_binding(self):
        body = "l1" + BS + "\r\nl2"
        value = parse_dsl("search synth\nlet s = " + Q + body + Q + "\nrender(o0)")["bindings"][0]["value"]
        self.assertEqual(value, body)


class BareBreakTest(unittest.TestCase):
    def test_bare_break_rejects_at_the_opening_quote(self):
        # L002: the opening quote of `"a...` sits at column 9 of row 2.
        for quote in (Q, SQ):
            for break_text in ("\n", "\r", "\r\n"):
                with self.subTest(quote=quote, break_text=break_text):
                    error = unterminated("search synth\nlet s = " + quote + "a" + break_text + "b" + quote)
                    self.assertEqual((error.line, error.column), (2, 9))
                    self.assertEqual(str(error), "<dsl>:2:9: Unterminated string")

    def test_caret_points_at_the_opening_quote(self):
        source = "search synth\nlet s = " + Q + "a\rb" + Q
        rendered = format_diagnostic(source, unterminated(source)).splitlines()
        self.assertEqual(rendered[0], "<dsl>:2:9: Unterminated string")
        self.assertEqual(rendered[2], " " * 8 + "^")

    def test_bare_break_in_a_chain_argument_string(self):
        # No arrow token exists in this port, so the chain argument is the
        # statement-body position analogous to a canonical arrow-body string.
        for break_text in ("\n", "\r", "\r\n"):
            with self.subTest(break_text=break_text):
                source = ("search synth\nlet s = solid().text(text: "
                          + Q + "a" + break_text + "b" + Q + ")")
                error = unterminated(source)
                self.assertEqual((error.line, error.column), (2, 28))
                self.assertEqual(str(error), "<dsl>:2:28: Unterminated string")

    def test_escaped_cr_survives_where_a_bare_cr_does_not(self):
        body = "a" + BS + "\rb"
        self.assertEqual(located(Q + body + Q), [("string", body, 1, 1)])


class UnterminatedAtEofTest(unittest.TestCase):
    def test_double_quoted_at_eof(self):
        self.assertEqual(str(unterminated(Q + "abc")), "<dsl>:1:1: Unterminated string")

    def test_single_quoted_at_eof(self):
        self.assertEqual(str(unterminated(SQ + "abc")), "<dsl>:1:1: Unterminated string")

    def test_indented_opener_after_crlf_reports_its_own_row_and_column(self):
        error = unterminated("x\r\n\t  " + Q + "abc")
        self.assertEqual((error.line, error.column), (2, 4))

    def test_triple_quoted_at_eof_names_the_triple_form(self):
        error = unterminated(Q * 3 + "abc")
        self.assertEqual((error.line, error.column), (1, 1))
        self.assertEqual(str(error), "<dsl>:1:1: Unterminated triple-quoted string")

    def test_triple_quoted_after_breaks_reports_the_opener(self):
        error = unterminated("x\r\n\t  " + Q * 3 + "abc\ndef")
        self.assertEqual((error.line, error.column), (2, 4))
        self.assertEqual(str(error), "<dsl>:2:4: Unterminated triple-quoted string")

    def test_trailing_backslash_in_a_triple_quote_names_the_triple_form(self):
        for count in (1, 2, 3):
            with self.subTest(count=count):
                self.assertEqual(str(unterminated(Q * 3 + "abc" + BS * count)),
                                 "<dsl>:1:1: Unterminated triple-quoted string")

    def test_ordinary_literal_at_eof_keeps_the_plain_message(self):
        self.assertEqual(str(unterminated(Q + "abc" + BS)), "<dsl>:1:1: Unterminated string")


if __name__ == "__main__":
    unittest.main()
