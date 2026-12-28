"""Identifier, surface-ref and unexpected-character lexing in the 2.x DSL.

Pins the tokenizer boundary rules of ``noisemaker_cpu.dsl.tokenizer``:

* a surface reference is only the whole token ``o<digits>``; any identifier
  character after the digits (and the volume/geometry/xyz/vel/rgba/mesh slot
  names the engine spells as plain identifiers) keeps the token an IDENT;
* ``o8``..``o10`` lex as a surface token but the parser rejects them with the
  o0..o7 range diagnostic; ``o8_custom`` never becomes a surface token, and a
  ``.oN`` member access after DOT is not an output reference;
* ``_``-leading and uppercase-initial words are identifiers: keywords and
  surface refs are case-sensitive lowercase;
* any other ASCII/non-ASCII character outside a string or comment is a located
  lexical error.

The canonical JS engine (``shaders/src/lang/lexer.js``) is not vendored in this
checkout, so parity with that source is not executed here.

Rule labels: the engine's L001 (unexpected character) and L004 (surface
reference out of range) are lexical/parse diagnostics. This port reports both
with ``DslError.code is None`` and a located message instead of a rule code;
the tests pin that shipped shape and the message text.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu import renderer  # noqa: E402
from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl, tokenize_dsl  # noqa: E402

SEARCH = "search synth\n"


def _effects():
    return renderer._meta()["effects"]


def _tokens(source):
    return [(token["type"], token["lexeme"]) for token in tokenize_dsl(source) if token["type"] != "eof"]


def _only(source):
    tokens = _tokens(source)
    assert len(tokens) == 1, tokens
    return tokens[0]


class SurfaceBoundaryTest(unittest.TestCase):
    """A surface ref must not be a prefix of a longer identifier."""

    def test_bare_output_refs_are_surface_tokens(self):
        for slot in range(8):
            with self.subTest(slot=slot):
                self.assertEqual(_only("o%d" % slot), ("surface", "o%d" % slot))

    def test_trailing_identifier_character_keeps_ident(self):
        for text in (
            "o0_foo", "o0a", "s1_copy", "vol0_tmp",
            "geo1x", "xyz0_pos", "vel2_in", "rgba0_bg", "mesh0_hi",
        ):
            with self.subTest(text=text):
                self.assertEqual(_only(text), ("identifier", text))

    def test_slot_names_without_digits_are_identifiers(self):
        # Only oN is a surface token in this port; the volume/geometry/xyz/
        # velocity/rgba/mesh slot spellings stay free identifiers.
        for text in ("s0", "vol0", "geo0", "xyz0", "vel0", "rgba0", "mesh0", "read3d"):
            with self.subTest(text=text):
                self.assertEqual(_only(text), ("identifier", text))

    def test_out_of_range_ref_lexes_as_surface_and_parser_rejects_it(self):
        for slot in ("o8", "o9", "o10"):
            with self.subTest(slot=slot):
                self.assertEqual(_only(slot), ("surface", slot))
                with self.assertRaises(DslError) as caught:
                    parse_dsl(SEARCH + "noise().write(%s)" % slot)
                error = caught.exception
                self.assertIn("Surface reference must be o0 through o7", str(error))
                self.assertIsNone(error.code)
                self.assertEqual((error.line, error.column), (2, 15))

    def test_out_of_range_ref_in_read_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            parse_dsl(SEARCH + "read(o9)")
        self.assertIn("Surface reference must be o0 through o7", str(caught.exception))
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 6))

    def test_out_of_range_prefix_is_just_an_identifier(self):
        self.assertEqual(_only("o8_custom"), ("identifier", "o8_custom"))
        # `write` accepts only an o0..o7 surface token, so o8_custom is refused
        # by the surface shape check, never by the o0..o7 range check.
        with self.assertRaises(DslError) as caught:
            compile_dsl(SEARCH + "noise().write(o8_custom)\nrender(o0)\n", _effects())
        self.assertNotIn("o0 through o7", str(caught.exception))

    def test_member_access_after_dot_is_not_an_output_ref(self):
        tokens = _tokens("c.o8")
        self.assertEqual(tokens, [("identifier", "c"), ("punctuation", "."), ("surface", "o8")])
        with self.assertRaises(DslError) as caught:
            parse_dsl(SEARCH + "let a = c.o8")
        self.assertNotIn("o0 through o7", str(caught.exception))


class CaseAndUnderscoreTest(unittest.TestCase):
    """Keywords and surface refs are lowercase; case never folds."""

    def test_underscore_leading_words_are_identifiers(self):
        for text in ("_", "_a", "_0"):
            with self.subTest(text=text):
                self.assertEqual(_only(text), ("identifier", text))

    def test_uppercase_initial_words_are_identifiers(self):
        for text in ("O0", "S0", "Let", "True", "Render"):
            with self.subTest(text=text):
                self.assertEqual(_only(text), ("identifier", text))

    def test_lowercase_keywords_still_lex_as_keywords(self):
        for text in ("let", "true", "render"):
            with self.subTest(text=text):
                self.assertEqual(_only(text), ("keyword", text))


class UnexpectedCharacterTest(unittest.TestCase):
    """Characters outside strings and comments are located lexical errors."""

    def _error(self, source):
        with self.assertRaises(DslError) as caught:
            tokenize_dsl(source)
        return caught.exception

    def test_symbols_are_reported_with_message_and_code_shape(self):
        for char in ("@", "$", "~"):
            with self.subTest(char=char):
                error = self._error(char)
                self.assertEqual(str(error), '<dsl>:1:1: Unexpected character "%s"' % char)
                self.assertEqual((error.line, error.column), (1, 1))
                self.assertIsNone(error.code)

    def test_column_is_exact_after_code_and_semicolons(self):
        error = self._error(SEARCH + "\n;;;  @")
        self.assertEqual((error.line, error.column), (3, 6))
        self.assertIn('Unexpected character "@"', str(error))

    def test_non_ascii_symbol_is_reported(self):
        error = self._error("\u00e9")
        self.assertEqual((error.line, error.column), (1, 1))
        self.assertIn("Unexpected character", str(error))
        self.assertIsNone(error.code)

    def test_characters_inside_strings_and_comments_are_not_errors(self):
        self.assertEqual(_only('"@$~"'), ("string", "@$~"))
        self.assertEqual(_tokens("// @\n"), [])
        self.assertEqual(_tokens("/* $~ */"), [])


class AsciiDigitTest(unittest.TestCase):
    """Non-ASCII digits are not numeric literals or surface refs."""

    def test_non_ascii_digit_is_not_a_number(self):
        for char in ("\u0662", "\uff18"):
            with self.subTest(char=char):
                with self.assertRaises(DslError) as caught:
                    tokenize_dsl("1" + char)
                self.assertIn("Unexpected character", str(caught.exception))
                self.assertEqual((caught.exception.line, caught.exception.column), (1, 2))

    def test_non_ascii_digit_does_not_extend_a_surface_ref(self):
        with self.assertRaises(DslError) as caught:
            tokenize_dsl("o\u0668")
        self.assertIn("Unexpected character", str(caught.exception))
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 2))
        self.assertEqual(_only("o8"), ("surface", "o8"))


if __name__ == "__main__":
    unittest.main()
