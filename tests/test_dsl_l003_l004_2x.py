"""L003 unterminated block comments and L004 out-of-range output refs, 2.x DSL.

Pins the two lexer/parse rules the canonical JS engine (``lexer.js``) enforces:

* ``/* ... */`` comments advance line/column across every line they span, and
  an unclosed ``/*`` is reported at the location of its opening ``*`` (not at
  EOF), for a single-line, multi-line or deeply indented opener.
* ``o0``..``o7`` are surface refs; ``o8``/``o9``/``o10``/``o99`` are rejected by
  the o0..o7 range check at the token's own location, even when a comment sits
  between the call parenthesis and the reference, and a member segment after
  ``.`` (``foo.o8``, ``foo./*c*/o8``) is never range-checked. Names that keep
  the identifier going (``o8x``, ``o10_foo``, ``o8_custom``) are identifiers.

This port reports both failures as a located ``DslError`` with its own message
text. The unterminated comment carries the engine's ``L003`` lexer code, while
the out-of-range surface ref is a parser diagnostic that still leaves ``code``
as ``None`` (``L004`` is not carried across); the tests pin that shape and the
exact locations.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl  # noqa: E402

SEARCH = "search synth\n"

BLOCK_COMMENT_MSG = "Unterminated block comment"
RANGE_MSG = "o0 through o7"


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


def _surface_location(source, lexeme):
    """The (line, column) the lexer gives ``lexeme``, for an independent oracle."""
    for token in _tokens(source):
        if token["type"] == "surface" and token["lexeme"] == lexeme:
            return token["line"], token["column"]
    raise AssertionError(f"no surface token {lexeme!r} in {source!r}")


class BlockCommentSpanTest(unittest.TestCase):
    """L003: comments span lines; unclosed openers report the opener location."""

    def test_multiline_comment_advances_line_and_column(self):
        # The comment owns lines 1-2, so o0 starts line 3 column 1.
        token = _only("/*\n*/\no0")
        self.assertEqual((token["type"], token["lexeme"]), ("surface", "o0"))
        self.assertEqual((token["line"], token["column"]), (3, 1))
        # Closing on the same line it opened still moves the column past the
        # comment, and an opening/closing pair glued together is one token gap.
        token = _only("/* a */o0")
        self.assertEqual((token["line"], token["column"]), (1, 8))
        token = _only("/* a\nb */ o0")
        self.assertEqual((token["line"], token["column"]), (2, 6))

    def test_comment_spanning_crlf_counts_lines_like_lf(self):
        token = _only("/* a\r\nb */ o0")
        self.assertEqual((token["line"], token["column"]), (2, 6))

    def test_unclosed_comment_reports_opener_not_eof(self):
        error = _tokenize_error("/* unclosed")
        self.assertIn(BLOCK_COMMENT_MSG, str(error))
        self.assertEqual((error.line, error.column), (1, 1))
        self.assertEqual(error.code, "L003")

        # A multi-line body must not move the reported location to EOF.
        error = _tokenize_error("/* line one\n line two\n line three")
        self.assertEqual((error.line, error.column), (1, 1))

    def test_unclosed_comment_reports_indented_opener_column(self):
        error = _tokenize_error("search dsl\n\n  /* deep\n\n")
        self.assertEqual((error.line, error.column), (3, 3))
        self.assertIn(BLOCK_COMMENT_MSG, str(error))

    def test_unclosed_comment_after_valid_tokens_still_fails(self):
        error = _tokenize_error("render(o0) /* open")
        self.assertEqual((error.line, error.column), (1, 12))
        self.assertIn(BLOCK_COMMENT_MSG, str(error))

    def test_closing_marker_needs_adjacent_star_slash(self):
        # A lone trailing `*` never closes the comment.
        self.assertIn(BLOCK_COMMENT_MSG, str(_tokenize_error("/* *")))
        # `/* **/` closes: the inner `*` and the `/` are adjacent.
        token = _only("/* **/ o0")
        self.assertEqual((token["line"], token["column"]), (1, 8))
        # A separated `* /` stays comment body and leaves the opener unclosed.
        self.assertIn(BLOCK_COMMENT_MSG, str(_tokenize_error("/* a * / b")))

    def test_line_comment_hides_block_opener(self):
        token = _only("// /*\no0")
        self.assertEqual((token["line"], token["column"]), (2, 1))

    def test_comment_markers_inside_strings_are_literal(self):
        token = _only('"/*"')
        self.assertEqual((token["type"], token["lexeme"]), ("string", "/*"))
        tokens = _tokens("'/*' /* x\n */ o7")
        self.assertEqual([tok["lexeme"] for tok in tokens], ["/*", "o7"])
        self.assertEqual((tokens[1]["line"], tokens[1]["column"]), (2, 5))


class OutputRefRangeTest(unittest.TestCase):
    """L004: o8+ is out of range, but only as a whole bare o<digits> token."""

    def test_o0_through_o7_parse_as_surfaces(self):
        for slot in range(8):
            with self.subTest(slot=slot):
                lexeme = "o%d" % slot
                self.assertEqual(_only(lexeme)["type"], "surface")
                parse_dsl(SEARCH + "noise().write(%s)\nrender(o0)\n" % lexeme)

    def test_out_of_range_ref_reports_the_token_location(self):
        # The lexer keeps o8+ a surface token; the range check fires in the parser.
        for lexeme in ("o8", "o9", "o10", "o99"):
            with self.subTest(lexeme=lexeme):
                source = SEARCH + "noise().write(%s)\n" % lexeme
                self.assertEqual(_only(lexeme)["type"], "surface")
                error = _parse_error(source)
                self.assertIn(RANGE_MSG, str(error))
                self.assertIsNone(error.code)
                self.assertEqual((error.line, error.column), _surface_location(source, lexeme))

    def test_out_of_range_ref_in_read_reports_the_token_location(self):
        source = SEARCH + "read(o9)\n"
        error = _parse_error(source)
        self.assertIn(RANGE_MSG, str(error))
        self.assertEqual((error.line, error.column), _surface_location(source, "o9"))

    def test_leading_zero_and_long_forms_are_still_range_checked(self):
        for lexeme in ("o08", "o800"):
            with self.subTest(lexeme=lexeme):
                source = SEARCH + "noise().write(%s)\n" % lexeme
                error = _parse_error(source)
                self.assertIn(RANGE_MSG, str(error))
                self.assertEqual((error.line, error.column), _surface_location(source, lexeme))

    def test_comment_before_ref_does_not_hide_the_range_error(self):
        # The canonical rule skips intervening comments; o8 after a two-line
        # comment still raises, and the location is the o8 token, not the `(`.
        source = SEARCH + "noise().write(/* c\nc */ o8)\n"
        self.assertEqual(_surface_location(source, "o8"), (3, 6))
        error = _parse_error(source)
        self.assertIn(RANGE_MSG, str(error))
        self.assertEqual((error.line, error.column), (3, 6))

    def test_identifier_continuing_names_are_never_range_errors(self):
        for lexeme in ("o8x", "o10_foo", "o8_custom"):
            with self.subTest(lexeme=lexeme):
                token = _only(lexeme)
                self.assertEqual((token["type"], token["lexeme"]), ("identifier", lexeme))
        # As a bare reference argument they are plain identifiers to the parser,
        # so the range check never runs (their own name rules decide later).
        for arg in ("/*c*/o8x", "o10_foo", "o8_custom"):
            with self.subTest(arg=arg):
                parse_dsl(SEARCH + "noise().write(%s)\nrender(o0)\n" % arg)

    def test_member_segment_after_dot_is_not_range_checked(self):
        tokens = _tokens("c.o8")
        self.assertEqual(
            [(tok["type"], tok["lexeme"]) for tok in tokens],
            [("identifier", "c"), ("punctuation", "."), ("surface", "o8")],
        )
        # Both forms fail on the member-access shape, never on the o0..o7 range.
        for source in (SEARCH + "let a = c.o8", SEARCH + "let x = a./*c*/o8"):
            with self.subTest(source=source):
                error = _parse_error(source)
                self.assertNotIn(RANGE_MSG, str(error))
                self.assertIn("Expected enum member", str(error))


if __name__ == "__main__":
    unittest.main()
