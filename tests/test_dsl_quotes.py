"""String-quote lexing tests for the DSL tokenizer (stdlib unittest, offline)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl


def strings(source):
    return [t for t in tokenize_dsl(source) if t["type"] == "string"]


def values(source):
    return [t["value"] for t in strings(source)]


class SingleQuotedTest(unittest.TestCase):
    def test_single_quoted_string(self):
        self.assertEqual(values("'hello'"), ["hello"])

    def test_single_quote_holds_apostrophe(self):
        token = strings("'it\\'s'")[0]
        self.assertEqual((token["lexeme"], token["value"]), ("it\\'s", "it\\'s"))

    def test_single_quote_holds_double_quote(self):
        self.assertEqual(values("'say \"hi\"'"), ['say "hi"'])

    def test_empty_single_quoted(self):
        tokens = strings("''")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0]["value"], "")

    def test_no_triple_single_strings(self):
        # Only triple DOUBLE quotes form a multiline string; '''x''' is three
        # separate tokens: empty, x, empty.
        self.assertEqual(values("'''x'''"), ["", "x", ""])


class DoubleQuotedTest(unittest.TestCase):
    def test_apostrophe_in_double_quoted(self):
        self.assertEqual(values('"it\'s"'), ["it's"])

    def test_triple_double_still_multiline(self):
        self.assertEqual(values('"""a\nb"""'), ["a\nb"])

    def test_escapes_preserved_in_single(self):
        token = strings("'a\\nb\\tc\\\\'")[0]
        self.assertEqual((token["lexeme"], token["value"]), ("a\\nb\\tc\\\\", "a\\nb\\tc\\\\"))

    def test_escapes_preserved_in_double(self):
        token = strings('"a\\"b\\\\c\\\\"')[0]
        self.assertEqual((token["lexeme"], token["value"]), ('a\\"b\\\\c\\\\', 'a\\"b\\\\c\\\\'))

    def test_trailing_backslash_unterminated(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("  'abc\\")
        self.assertIn("Unterminated string", str(ctx.exception))
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 3))


class TripleQuotedTest(unittest.TestCase):
    def test_empty_triple_quoted(self):
        self.assertEqual(values('""""""'), [""])

    def test_triple_quoted_keeps_an_escaped_quote_inside(self):
        # A backslash plus the next character stay verbatim, so the first `"""`
        # never closes the literal ahead of its real terminator.
        token = strings('"""a\\"""b"""')[0]
        self.assertEqual(token["value"], 'a\\"""b')

    def test_unterminated_triple_quoted(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('"""abc')
        self.assertIn("Unterminated triple-quoted string", str(ctx.exception))
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 1))

    def test_unterminated_triple_quoted_after_a_trailing_backslash(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('"""ab\\')
        self.assertIn("Unterminated triple-quoted string", str(ctx.exception))
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 1))


class ErrorTest(unittest.TestCase):
    def assertUnterminated(self, source):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl(source)
        self.assertIn("Unterminated string", str(ctx.exception))

    def test_raw_newline_in_single(self):
        self.assertUnterminated("'a\nb'")
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("'a\nb'")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 1))

    def test_raw_newline_in_double(self):
        self.assertUnterminated('"a\nb"')

    def test_mixed_delimiters(self):
        self.assertUnterminated("\"abc'")
        self.assertUnterminated("'abc\"")

    def test_unterminated_single(self):
        self.assertUnterminated("let a = 'abc")

    def test_error_points_at_opening_quote(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("  'abc")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 3))


class AdjacentLiteralTest(unittest.TestCase):
    def test_an_empty_pair_does_not_open_a_triple_quote(self):
        # `""` then a bare `a` then `"`: only triple DOUBLE quotes are special,
        # and two quotes followed by a non-quote must not swallow what follows.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('""a"')
        self.assertEqual(str(ctx.exception), "<dsl>:1:4: Unterminated string")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 4))

    def test_five_quotes_are_an_unterminated_triple(self):
        # Four quotes close an empty triple-quoted literal; the fifth opens a
        # new triple literal that never closes, reported at the fifth quote.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('"""""')
        self.assertEqual(str(ctx.exception), "<dsl>:1:1: Unterminated triple-quoted string")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 1))

    def test_two_single_quoted_literals_stay_separate(self):
        found = [t for t in tokenize_dsl("'a''b'") if t["type"] == "string"]
        self.assertEqual([(t["value"], t["column"]) for t in found], [("a", 1), ("b", 4)])

    def test_a_single_quoted_literal_holds_a_triple_double_quote(self):
        # Triple quotes only matter at a double-quote opener; inside a
        # single-quoted literal they are ordinary characters.
        found = strings('\'"""\'')
        self.assertEqual([(t["value"], t["lexeme"]) for t in found], [('"""', '"""')])

    def test_four_single_quotes_are_two_empty_literals(self):
        # No triple single-quote form exists, so each pair is its own empty
        # literal and neither swallows the other.
        self.assertEqual(
            [(t["value"], t["column"]) for t in strings("''''")], [("", 1), ("", 3)]
        )

    def test_a_fourth_double_quote_belongs_to_the_triple_literal(self):
        # `""""a"""` is one literal: the opener is `"""`, so the fourth quote is
        # content, and the closing `"""` ends it.
        token = strings('""""a"""')[0]
        self.assertEqual((token["value"], token["column"]), ('"a', 1))

    def test_a_triple_literal_holds_a_lone_cr(self):
        found = [t for t in tokenize_dsl('"""a\rb""" k') if t["type"] == "string"]
        self.assertEqual(found[0]["value"], "a\rb")
        after = [t for t in tokenize_dsl('"""a\rb""" k') if t["type"] == "identifier"]
        # A lone CR never advances the line, so the next token stays on line 1.
        self.assertEqual((after[0]["lexeme"], after[0]["line"], after[0]["column"]), ("k", 1, 11))


class TripleEscapeBoundaryTest(unittest.TestCase):
    def test_escaped_triple_close_does_not_end_the_triple_literal(self):
        # A backslash keeps the next character verbatim, so the three quotes
        # after it are content; with no further `"""` the literal runs to end of
        # input and is reported at the opener as the triple form.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('"""\\"""')
        self.assertEqual(str(ctx.exception), "<dsl>:1:1: Unterminated triple-quoted string")

    def test_a_fourth_quote_after_a_triple_literal_opens_a_new_literal(self):
        # `"""a""""` closes at the third quote and leaves one quote, which then
        # opens (and never closes) an ordinary literal on column 8.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('"""a""""')
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 8))
        self.assertEqual(str(ctx.exception), "<dsl>:1:8: Unterminated string")


class BackslashContinuationTest(unittest.TestCase):
    def test_backslash_lf_continuation_keeps_the_following_token_located(self):
        found = [t for t in tokenize_dsl('"a\\\nb" x') if t["type"] != "eof"]
        self.assertEqual(found[0]["value"], "a\\\nb")
        # The escaped LF is one line break, so `x` lands on line 2.
        self.assertEqual((found[1]["lexeme"], found[1]["line"], found[1]["column"]), ("x", 2, 4))

    def test_backslash_crlf_continuation_is_one_break(self):
        found = [t for t in tokenize_dsl('"a\\\r\nb" x') if t["type"] != "eof"]
        self.assertEqual(found[0]["value"], "a\\\r\nb")
        self.assertEqual(found[0]["lexeme"], "a\\\r\nb")
        self.assertEqual((found[1]["lexeme"], found[1]["line"], found[1]["column"]), ("x", 2, 4))

    def test_trailing_backslash_before_the_closing_quote_is_unterminated(self):
        # The backslash keeps the closing quote verbatim, so the literal runs to
        # end of input and is reported at its opener.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('"ab\\"')
        self.assertEqual(str(ctx.exception), "<dsl>:1:1: Unterminated string")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 1))

    def test_a_bare_cr_inside_a_single_quoted_literal_is_unterminated(self):
        # CR is a bare break for a single-quoted literal even though a lone CR
        # is not a line break elsewhere in the lexer.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl('"a\rb"')
        self.assertEqual(str(ctx.exception), "<dsl>:1:1: Unterminated string")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 1))


if __name__ == "__main__":
    unittest.main()
