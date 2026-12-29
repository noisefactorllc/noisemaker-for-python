"""Hex color literal lengths and L001 diagnostics in the 2.x DSL tokenizer.

Pins the canonical noisemaker 2.x behavior (``shaders/src/lang/lexer.js``): a
``#`` literal is the longest run of ``[0-9a-fA-F]`` after the ``#``. That run,
with the ``#``, must be 4, 7 or 9 characters long and must not be followed by an
identifier character ``[A-Za-z0-9_]``. Anything else is the unexpected-character
diagnostic (rule L001) located at the ``#``.

The port reports L001 with ``DslError.code is None`` and the message
``Unexpected character "#"``; this module pins that shipped shape together with
the exact line/column and the reported source row, and pins that no partial
color token is emitted before the failure.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.error import format_diagnostic  # noqa: E402
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl  # noqa: E402

L001 = 'Unexpected character "#"'

VALID = ["#fff", "#123456", "#12345678", "#aBc", "#AbCdEf09"]
INVALID = [
    "#", "#1", "#12", "#1234", "#12345", "#1234567", "#123456789",
    "#ggg", "#123g", "#123456z", "#123_",
]


def _tokens(source):
    return [(token["type"], token["lexeme"]) for token in tokenize_dsl(source)
            if token["type"] != "eof"]


def _lex(source):
    return [token for token in tokenize_dsl(source) if token["type"] != "eof"]


class HexColorLiteralLengthTest(unittest.TestCase):
    def test_valid_literals_are_one_color_token(self):
        for text in VALID:
            with self.subTest(color=text):
                tokens = _lex(text)
                self.assertEqual([(t["type"], t["lexeme"]) for t in tokens],
                                 [("color", text)])
                self.assertEqual(len(text), len(tokens[0]["lexeme"]))

    def test_valid_literal_lengths_are_four_seven_or_nine(self):
        for text in VALID:
            with self.subTest(color=text):
                self.assertIn(len(text), (4, 7, 9))

    def test_valid_literal_location_is_the_hash(self):
        for text in VALID:
            with self.subTest(color=text):
                token = _lex(text)[0]
                self.assertEqual((token["line"], token["column"], token["index"]),
                                 (1, 1, 0))

    def test_valid_literal_terminates_at_a_non_identifier_character(self):
        self.assertEqual(_tokens("#fff)"), [("color", "#fff"), ("punctuation", ")")])
        self.assertEqual(_tokens("#AbCdEf09 "), [("color", "#AbCdEf09")])
        self.assertEqual(_tokens("x = #123456\n"),
                         [("identifier", "x"), ("punctuation", "="),
                          ("color", "#123456")])
        # Two literals in a row: the second '#' separates them, so neither run
        # swallows the other and both keep their own column.
        self.assertEqual([(t["type"], t["lexeme"], t["column"])
                          for t in _lex("#fff#123456")],
                         [("color", "#fff", 1), ("color", "#123456", 5)])

    def test_valid_literal_inside_effect_call_arguments(self):
        for text in ("#a1b2c3", "#11223344"):
            with self.subTest(color=text):
                source = "solid(color: %s)" % text
                tokens = _lex(source)
                self.assertEqual(tokens[4]["type"], "color")
                self.assertEqual(tokens[4]["lexeme"], text)
                self.assertEqual((tokens[4]["line"], tokens[4]["column"],
                                  tokens[4]["index"]), (1, 14, 13))
                # Surrounding punctuation still lexes around the literal.
                self.assertEqual(
                    [(t["type"], t["lexeme"]) for t in tokens],
                    [("identifier", "solid"), ("punctuation", "("),
                     ("identifier", "color"), ("punctuation", ":"),
                     ("color", text), ("punctuation", ")")])
                self.assertEqual((tokens[5]["line"], tokens[5]["column"]),
                                 (1, 14 + len(text)))


class InvalidHexColorLiteralTest(unittest.TestCase):
    def _error(self, source):
        try:
            tokenize_dsl(source)
        except Exception as error:  # narrowed by the assertions below
            return error
        raise AssertionError("expected a tokenizer error for %r" % (source,))

    def test_invalid_forms_raise_l001_at_line_1_column_1(self):
        for text in INVALID:
            with self.subTest(color=text):
                error = self._error(text)
                self.assertEqual(type(error).__name__, "DslError")
                self.assertEqual(str(error), "<dsl>:1:1: " + L001)
                self.assertEqual((error.line, error.column), (1, 1))
                self.assertIsNone(error.code)

    def test_invalid_forms_never_emit_a_partial_color_token(self):
        for text in INVALID:
            with self.subTest(color=text):
                error = self._error(text)
                self.assertEqual(error.line, 1)
                self.assertEqual(error.column, 1)

    def test_invalid_forms_report_the_offending_row(self):
        for text in INVALID:
            with self.subTest(color=text):
                error = self._error("solid(color: %s).write(o0)" % text)
                self.assertEqual((error.line, error.column), (1, 14))
                self.assertEqual(str(error), "<dsl>:1:14: " + L001)
                rendered = format_diagnostic("solid(color: %s).write(o0)" % text, error)
                self.assertEqual(rendered.splitlines()[1],
                                 "solid(color: %s).write(o0)" % text)

    def test_invalid_form_on_a_later_line_keeps_its_location(self):
        source = "search synth\r\n\t#123g\r\nrender(o0)\r\n"
        error = self._error(source)
        self.assertEqual((error.line, error.column), (2, 2))
        self.assertEqual(str(error), "<dsl>:2:2: " + L001)


if __name__ == "__main__":
    unittest.main()
