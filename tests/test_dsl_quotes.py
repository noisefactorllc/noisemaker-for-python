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


if __name__ == "__main__":
    unittest.main()
