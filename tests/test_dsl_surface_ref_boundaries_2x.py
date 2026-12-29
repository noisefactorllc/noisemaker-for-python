"""Surface-ref boundaries, identifier spelling and L001 lexing, 2.x DSL.

Pins the lexer rules the canonical JS engine (``shaders/src/lang/lexer.js``)
applies before the parser ever sees a token:

* A surface ref is a *whole* identifier ``o<digits>``: ``o0``..``o7`` lex as
  ``surface``. Anything that keeps the identifier going is not a surface ref —
  ``o0_foo``, ``o0foo``, ``o8x``, ``o10_foo``, ``fb0x``, ``O0``, ``_o0``,
  ``output0``, ``mesh0_positions`` all lex as ``identifier``, never ``surface``
  and never partially (``o0foo`` is one token, not ``o0`` + ``foo``).
  ``o00``/``o07`` keep the historical zero-padded spelling: the lexer emits a
  ``surface`` token verbatim, so padding is a parser concern, not a lexing one.
* The ``fb``/``geo``/``xyz``/``rgba``/``mesh`` families are plain identifiers in
  this port (``fb0``, ``geo0``, ``xyz0``, ``rgba0``, ``mesh0`` are used as 3-D
  volume/geometry names in the shipped tests); only ``oN`` is a surface token.
* Leading-underscore and mixed-case identifiers are ordinary ``identifier``
  tokens with exact line/column, including after indentation.
* ``@``, ``$``, ``~`` and ````` raise the unexpected-character diagnostic
  (engine ``L001``; this port carries ``code is None``) at the offending char;
  unclosed strings report ``code == "L002"`` and unclosed comments
  ``code == "L003"``, both at their opening quote or ``/*``.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl  # noqa: E402

UNEXPECTED_MSG = "Unexpected character"
STRING_MSG = "Unterminated string"
COMMENT_MSG = "Unterminated block comment"


def _tokens(source):
    return [token for token in tokenize_dsl(source) if token["type"] != "eof"]


def _only(source):
    tokens = _tokens(source)
    assert len(tokens) == 1, tokens
    return tokens[0]


def _tokenize_error(source):
    with unittest.TestCase().assertRaises(DslError) as caught:
        tokenize_dsl(source)
    return caught.exception


def _parse_error(source):
    with unittest.TestCase().assertRaises(DslError) as caught:
        parse_dsl(source)
    return caught.exception


class SurfaceRefBoundaryTest(unittest.TestCase):
    """A surface ref is the whole identifier, never a prefix of one."""

    def test_o0_through_o7_are_surface_tokens(self):
        for index in range(8):
            with self.subTest(index=index):
                token = _only(f"o{index}")
                self.assertEqual((token["type"], token["lexeme"]), ("surface", f"o{index}"))
                self.assertEqual((token["line"], token["column"]), (1, 1))

    def test_suffix_keeps_the_whole_identifier_plain(self):
        # One token, identifier type, spanning the entire spelling: no partial
        # `o0` surface token is emitted for any of these.
        for lexeme in ("o0_foo", "o0foo", "o8x", "o10_foo", "fb0x", "output0", "mesh0_positions", "x_o0"):
            with self.subTest(lexeme=lexeme):
                token = _only(lexeme)
                self.assertEqual((token["type"], token["lexeme"]), ("identifier", lexeme))

    def test_prefix_and_case_keep_the_identifier_plain(self):
        for lexeme in ("O0", "O7", "oX", "_o0", "__o0", "xo0"):
            with self.subTest(lexeme=lexeme):
                token = _only(lexeme)
                self.assertEqual((token["type"], token["lexeme"]), ("identifier", lexeme))

    def test_other_surface_families_are_plain_identifiers(self):
        # Shipped 2.x lexes only `o<digits>` as a surface; the rest are names.
        for lexeme in ("fb0", "fb7", "fb8", "geo0", "geo7", "xyz0", "xyz7", "rgba0", "rgba7", "mesh0", "mesh7"):
            with self.subTest(lexeme=lexeme):
                token = _only(lexeme)
                self.assertEqual((token["type"], token["lexeme"]), ("identifier", lexeme))

    def test_zero_padded_refs_stay_surface_tokens_verbatim(self):
        # Padding is accepted by the lexer and left for the parser's range check.
        for lexeme in ("o00", "o07", "o000"):
            with self.subTest(lexeme=lexeme):
                token = _only(lexeme)
                self.assertEqual((token["type"], token["lexeme"]), ("surface", lexeme))

    def test_out_of_range_refs_lex_as_surface_and_fail_in_the_parser(self):
        for lexeme in ("o8", "o9", "o10", "o99"):
            with self.subTest(lexeme=lexeme):
                self.assertEqual(_only(lexeme)["type"], "surface")
                error = _parse_error(f"search synth\nnoise().write({lexeme})\n")
                self.assertEqual((error.line, error.column), (2, 15))

    def test_boundary_identifiers_parse_as_plain_identifiers(self):
        # The parser sees `identifier`, so these are ordinary value references,
        # not surface refs: `search dsl` accepts them as bare names.
        for name in ("o0_foo", "o8x", "output0", "mesh0_positions"):
            with self.subTest(name=name):
                self.assertEqual(_only(name)["type"], "identifier")

    def test_surface_ref_is_bounded_by_a_following_delimiter(self):
        tokens = _tokens("o0.x")
        self.assertEqual(
            [(token["type"], token["lexeme"]) for token in tokens],
            [("surface", "o0"), ("punctuation", "."), ("identifier", "x")],
        )
        tokens = _tokens("o0/o0")
        self.assertEqual(
            [(token["type"], token["lexeme"], token["column"]) for token in tokens],
            [("surface", "o0", 1), ("operator", "/", 3), ("surface", "o0", 4)],
        )


class IdentifierSpellingTest(unittest.TestCase):
    """Leading underscore and mixed case lex as identifiers with exact positions."""

    def test_leading_underscore_identifiers(self):
        for lexeme in ("_foo", "_1", "_", "__x", "_Foo"):
            with self.subTest(lexeme=lexeme):
                token = _only(lexeme)
                self.assertEqual((token["type"], token["lexeme"]), ("identifier", lexeme))
                self.assertEqual((token["line"], token["column"]), (1, 1))

    def test_mixed_case_identifiers(self):
        for lexeme in ("myVar", "ColorMix", "camelCase0"):
            with self.subTest(lexeme=lexeme):
                token = _only(lexeme)
                self.assertEqual((token["type"], token["lexeme"]), ("identifier", lexeme))

    def test_indented_identifiers_report_exact_positions(self):
        source = "search dsl\n   _foo myVar\n\tColorMix\n"
        found = [
            (token["lexeme"], token["line"], token["column"])
            for token in _tokens(source)
            if token["type"] == "identifier"
        ]
        self.assertEqual(
            found,
            [("dsl", 1, 8), ("_foo", 2, 4), ("myVar", 2, 9), ("ColorMix", 3, 2)],
        )

    def test_identifier_keeping_the_ref_going_keeps_its_column(self):
        token = _only("  o0_foo")
        self.assertEqual((token["type"], token["lexeme"]), ("identifier", "o0_foo"))
        self.assertEqual((token["line"], token["column"]), (1, 3))


class UnexpectedCharacterTest(unittest.TestCase):
    """L001: unexpected characters fail at the offending char, not at EOF."""

    def test_each_unexpected_character_at_line_one_column_one(self):
        for char in ("@", "$", "~", "`"):
            with self.subTest(char=char):
                error = _tokenize_error(char)
                self.assertIn(UNEXPECTED_MSG, str(error))
                self.assertIn(char, str(error))
                self.assertEqual((error.line, error.column), (1, 1))
                self.assertIsNone(error.code)

    def test_unexpected_character_after_tokens_reports_its_own_position(self):
        error = _tokenize_error("render(o0) ~")
        self.assertEqual((error.line, error.column), (1, 12))
        error = _tokenize_error("a@b")
        self.assertEqual((error.line, error.column), (1, 2))
        # An unexpected char right after a bounded surface ref is not absorbed
        # into the ref token.
        error = _tokenize_error("o0@")
        self.assertEqual((error.line, error.column), (1, 3))
        self.assertIn(UNEXPECTED_MSG, str(error))

    def test_unexpected_character_survives_indentation(self):
        error = _tokenize_error("search dsl\n  $x")
        self.assertEqual((error.line, error.column), (2, 3))
        error = _tokenize_error("search dsl\n\t$")
        self.assertEqual((error.line, error.column), (2, 2))
        error = _tokenize_error("search dsl\n  render(o0) @")
        self.assertEqual((error.line, error.column), (2, 14))

    def test_unexpected_character_is_reported_before_a_later_error(self):
        # Left-to-right: the `@` on line 1 wins over the unclosed string later.
        error = _tokenize_error('@\n"open')
        self.assertEqual((error.line, error.column), (1, 1))
        self.assertIn(UNEXPECTED_MSG, str(error))


class UnterminatedLiteralLocationTest(unittest.TestCase):
    """Unclosed string/comment diagnostics point at the opening delimiter."""

    def test_unclosed_string_reports_the_opening_quote(self):
        for source, position in (
            ('"abc', (1, 1)),
            ("'abc", (1, 1)),
            ('search dsl\n  "abc', (2, 3)),
            ('search dsl\nlet x = "abc\ndef', (2, 9)),
            ('search dsl\n\t\'ab', (2, 2)),
        ):
            with self.subTest(source=source):
                error = _tokenize_error(source)
                self.assertIn(STRING_MSG, str(error))
                self.assertEqual((error.line, error.column), position)
                self.assertEqual(error.code, "L002")

    def test_unclosed_comment_reports_the_opening_slash(self):
        for source, position in (
            ("/* abc", (1, 1)),
            ("search dsl\n  /* x", (2, 3)),
            ("render(o0) /* open", (1, 12)),
        ):
            with self.subTest(source=source):
                error = _tokenize_error(source)
                self.assertIn(COMMENT_MSG, str(error))
                self.assertEqual((error.line, error.column), position)


if __name__ == "__main__":
    unittest.main()
