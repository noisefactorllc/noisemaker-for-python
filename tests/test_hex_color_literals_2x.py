"""Alignment of ``#hex`` color literals in the 2.x DSL tokenizer.

A ``#`` literal is the longest run of ``[0-9a-fA-F]`` after the ``#``. That run,
including the ``#``, must be 4, 7 or 9 characters long and must not be followed
by an identifier character ``[A-Za-z0-9_]``. Every other shape is the
unexpected-character diagnostic at the ``#`` itself, with no partial color token
emitted first. These cases pin the canonical 2.x lexer behavior.

Stdlib unittest only; pytest is not installed.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.error import DslError  # noqa: E402
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl  # noqa: E402

L001 = 'Unexpected character "#"'
L001_LINE_ONE = "<dsl>:1:1: " + L001

VALID = ["#fff", "#123456", "#12345678", "#aBc", "#AbCdEf09"]
INVALID = [
    "#", "#1", "#12", "#1234", "#12345", "#1234567", "#123456789",
    "#ggg", "#123g", "#123456z", "#123_",
]
# Full-length runs whose very next character is an identifier character: the
# length is acceptable, so only the ``[A-Za-z0-9_]`` follower rule rejects them.
INVALID_IDENT_FOLLOWER = ["#12345678z", "#12345678Z", "#12345678_"]


def _tokens(source):
    return [(token["type"], token["lexeme"]) for token in tokenize_dsl(source)
            if token["type"] != "eof"]


def _error(source):
    try:
        tokenize_dsl(source)
    except DslError as error:
        return error
    except Exception as error:  # wrong type is a failure, reported below
        raise AssertionError("expected DslError for %r, got %r" % (source, error))
    raise AssertionError("expected a tokenizer error for %r" % (source,))


class ValidHexColorLiteralTest(unittest.TestCase):
    def test_valid_forms_lex_as_one_color_token(self):
        self.assertEqual(len(VALID), 5)
        for text in VALID:
            with self.subTest(color=text):
                self.assertEqual(_tokens(text), [("color", text)])

    def test_valid_forms_have_length_four_seven_or_nine(self):
        for text in VALID:
            with self.subTest(color=text):
                self.assertIn(len(text), (4, 7, 9))

    def test_valid_forms_keep_their_exact_case(self):
        for text in VALID:
            with self.subTest(color=text):
                token = [t for t in tokenize_dsl(text) if t["type"] == "color"][0]
                self.assertEqual(token["lexeme"], text)

    def test_valid_forms_start_at_line_one_column_one(self):
        for text in VALID:
            with self.subTest(color=text):
                token = [t for t in tokenize_dsl(text) if t["type"] == "color"][0]
                self.assertEqual((token["line"], token["column"], token["index"]),
                                 (1, 1, 0))

    def test_valid_forms_end_at_a_non_identifier_character(self):
        self.assertEqual(_tokens("#fff)"), [("color", "#fff"), ("punctuation", ")")])
        self.assertEqual(_tokens("#123456 "), [("color", "#123456")])
        self.assertEqual(_tokens("x = #aBc\n"),
                         [("identifier", "x"), ("punctuation", "="),
                          ("color", "#aBc")])


class InvalidHexColorLiteralTest(unittest.TestCase):
    def test_every_invalid_form_raises_l001_at_line_one_column_one(self):
        self.assertEqual(len(INVALID), 11)
        for text in INVALID:
            with self.subTest(color=text):
                error = _error(text)
                self.assertEqual(str(error), L001_LINE_ONE)
                self.assertEqual((error.line, error.column), (1, 1))

    def test_identifier_follower_rejects_otherwise_valid_lengths(self):
        for text in INVALID_IDENT_FOLLOWER:
            with self.subTest(color=text):
                error = _error(text)
                self.assertEqual(str(error), L001_LINE_ONE)
                self.assertEqual((error.line, error.column), (1, 1))

    def test_invalid_form_reports_its_offset_inside_a_statement(self):
        source = "solid(color: #123g).write(o0)"
        error = _error(source)
        self.assertEqual(str(error), "<dsl>:1:14: " + L001)
        self.assertEqual((error.line, error.column), (1, 14))
        self.assertEqual(source[13], "#")

    def test_invalid_form_on_a_later_line_reports_that_line(self):
        error = _error("search synth\n#ggg\nrender(o0)\n")
        self.assertEqual(str(error), "<dsl>:2:1: " + L001)


if __name__ == "__main__":
    unittest.main()
