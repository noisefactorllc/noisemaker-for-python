"""Inline ``/*...*/`` block comments must separate adjacent DSL tokens.

Canonical 2.x contract (``noisemaker-2.x`` ``shaders/src/lang/lexer.js``), probed
against this port's ``noisemaker_cpu.dsl.tokenizer``:

* ``a/*c*/b`` lexes as two identifiers at 1:1 and 1:7 -- the comment is a token
  boundary, so nothing is glued and the second token keeps its true offset;
* ``1/*c*/2`` stays two numbers, and ``o0/*c*/.write`` stays surface, dot,
  identifier with the dot at 1:8 and ``write`` at 1:9;
* block comments do not nest: ``/* a /* b */ c`` closes at the first ``*/`` and
  ``c`` is ordinary source at 1:14;
* a comment spanning lines advances line/column: ``a /* line1\\nline2 */ b``
  puts ``b`` at 2:10;
* an unterminated opener is a located ``DslError`` at the opener (1:1 here).

The stripped comment never renumbers what follows: every reported column is the
column in the original source, not the column the text would have if the
comment were deleted. Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, tokenize_dsl  # noqa: E402


def tokens(source):
    return [tok for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokens(source)]


def located(source):
    return [(tok["type"], tok["lexeme"], tok["line"], tok["column"], tok["index"])
            for tok in tokens(source)]


class TokenSeparationTest(unittest.TestCase):
    def test_block_comment_separates_like_a_space(self):
        # Same token stream as the space-separated spelling -- no gluing.
        for commented, spaced in (
                ("a/*c*/b", "a b"),
                ("1/*c*/2", "1 2"),
                ("o0/*c*/.write", "o0 .write"),
                ("o0/*c*/.write/*c*/(o0)", "o0 .write (o0)"),
        ):
            with self.subTest(commented=commented):
                self.assertEqual(lexemes(commented), lexemes(spaced))

    def test_identifiers_keep_their_own_offsets(self):
        self.assertEqual(
            located("a/*c*/b"),
            [("identifier", "a", 1, 1, 0), ("identifier", "b", 1, 7, 6)],
        )

    def test_numbers_do_not_fuse(self):
        self.assertEqual(
            located("1/*c*/2"),
            [("number", "1", 1, 1, 0), ("number", "2", 1, 7, 6)],
        )

    def test_surface_dot_member_keeps_punctuation(self):
        self.assertEqual(
            located("o0/*c*/.write"),
            [("surface", "o0", 1, 1, 0),
             ("punctuation", ".", 1, 8, 7),
             ("identifier", "write", 1, 9, 8)],
        )

    def test_empty_and_adjacent_comments_still_separate(self):
        self.assertEqual(lexemes("x/**//*c*/y"), [("identifier", "x"), ("identifier", "y")])
        self.assertEqual(located("x/**//*c*/y")[1], ("identifier", "y", 1, 11, 10))

    def test_trailing_comment_emits_no_token(self):
        self.assertEqual(
            lexemes("render(o0)/*c*/"),
            [("keyword", "render"), ("punctuation", "("),
             ("surface", "o0"), ("punctuation", ")")],
        )


class NonNestingTest(unittest.TestCase):
    def test_closes_at_first_closer(self):
        self.assertEqual(located("/* a /* b */ c"), [("identifier", "c", 1, 14, 13)])

    def test_text_after_first_closer_is_source(self):
        self.assertEqual(
            lexemes("/* a /* b */ c */"),
            [("identifier", "c"), ("operator", "*"), ("operator", "/")],
        )

    def test_nested_opener_does_not_extend_the_comment(self):
        # If the comment ran to the *last* `*/`, `z` would still be inside it.
        self.assertEqual(lexemes("x/* /* y */ z"),
                         [("identifier", "x"), ("identifier", "z")])


class MultilineAdvanceTest(unittest.TestCase):
    def test_line_and_column_track_across_the_comment(self):
        self.assertEqual(
            located("a /* line1\nline2 */ b"),
            [("identifier", "a", 1, 1, 0), ("identifier", "b", 2, 10, 20)],
        )

    def test_crlf_body_counts_one_line_break(self):
        self.assertEqual(located("a /* l1\r\nl2 */ b")[1], ("identifier", "b", 2, 7, 15))

    def test_token_after_newline_restarts_at_column_one(self):
        self.assertEqual(located("a /* x */\nb")[1], ("identifier", "b", 2, 1, 10))


class UnterminatedCommentTest(unittest.TestCase):
    def test_opener_location_is_reported(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("/* unterminated")
        error = ctx.exception
        self.assertIsInstance(error, SyntaxError)
        self.assertEqual(str(error), "<dsl>:1:1: Unterminated block comment")
        self.assertEqual((error.line, error.column), (1, 1))
        self.assertEqual(error.code, "L003")

    def test_mid_line_opener_reports_its_column_not_eof(self):
        # The comment body swallows the rest of the row, so EOF is 1:10; the
        # diagnostic must still point back at the opener it could not close.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("a /* open")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 3))
        self.assertIn("Unterminated block comment", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
