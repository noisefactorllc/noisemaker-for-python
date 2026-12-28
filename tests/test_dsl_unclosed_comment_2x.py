"""Unclosed ``/*`` and stray ``*/`` edge cases for the 2.x DSL lexer.

Pins the block-comment half of the 2.x lexer contract:

* an unclosed ``/*`` (single-line or spanning lines) is a hard failure whose
  diagnostic points at the ``/*`` opener -- never at EOF and never a silent
  truncated token stream;
* block comments do not nest: ``/* /* */`` ends at the first ``*/``, so any
  text after it is ordinary source;
* a ``*/`` with no open comment is not a comment terminator -- the lexer emits
  ``*`` then ``/`` and the parser rejects the program with a located DslError;
* ``/*`` and ``*/`` inside a string literal are string text.

The canonical JS lexer is not vendored in this checkout (no shaders/ tree, no
oracle source), so the numeric code the JS engine attaches to its unterminated
comment diagnostic cannot be checked here. What is asserted is what this port
ships: a located DslError whose message is ``Unterminated block comment`` and
whose ``code`` is ``None``, matching how the other uncoded lexer/parser
diagnostics behave. If a numeric code is introduced these assertions must be
rewritten to it.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl
from noisemaker_cpu.dsl.error import format_diagnostic

VALID = "search dsl\nnoise()\nwrite(o0)\nrender(o0)"


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def located(source):
    return [(tok["lexeme"], tok["line"], tok["column"])
            for tok in tokenize_dsl(source) if tok["type"] != "eof"]


class UnclosedBlockCommentTest(unittest.TestCase):
    def assertUnterminated(self, source, line, column):
        for entry in (tokenize_dsl, parse_dsl):
            with self.subTest(entry=entry.__name__):
                with self.assertRaises(DslError) as ctx:
                    entry(source)
                error = ctx.exception
                self.assertIn("Unterminated block comment", str(error))
                self.assertEqual((error.line, error.column), (line, column))
                self.assertEqual(
                    str(error),
                    f"{error.source_name}:{line}:{column}: Unterminated block comment",
                )
                self.assertIsNone(error.code)

    def test_single_line_unclosed_at_start(self):
        self.assertUnterminated("/* unclosed", 1, 1)

    def test_unclosed_after_code_points_at_marker(self):
        self.assertUnterminated("render(o0) /* open", 1, 12)

    def test_multiline_unclosed_reports_opener_line_not_eof(self):
        self.assertUnterminated("/* line one\n line two\n line three", 1, 1)
        self.assertUnterminated("search dsl\n\n  /* deep\n\n", 3, 3)

    def test_open_marker_inside_line_comment_is_not_a_block_start(self):
        # The `/*` spelled in a `//` comment must not open a block comment; the
        # real opener on line 2 is the one whose position is reported.
        self.assertUnterminated("// /*\nrender(o0) /*", 2, 12)
        self.assertEqual([name for _, name in lexemes("// /*\nrender(o0)")],
                         ["render", "(", "o0", ")"])

    def test_opener_after_crlf_and_tabs_and_bom(self):
        self.assertUnterminated("/* x\r\nrender(o0)", 1, 1)
        self.assertUnterminated("\t\t/* x", 1, 3)
        self.assertUnterminated("\ufeff/* x", 1, 1)

    def test_unterminated_quote_is_not_reported_as_a_comment(self):
        # A `/*` inside a string never starts a comment; the failure is the
        # string's, so the comment diagnostic must not shadow it.
        for source in ("'/*", '"/*'):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    tokenize_dsl(source)
                self.assertIn("Unterminated string", str(ctx.exception))
                self.assertNotIn("block comment", str(ctx.exception))
                self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 1))

    def test_is_a_syntax_error_and_deterministic(self):
        source = "search dsl\nnoise() /* still open"
        with self.assertRaises(SyntaxError):
            tokenize_dsl(source)
        seen = []
        for _ in range(3):
            with self.assertRaises(DslError) as ctx:
                tokenize_dsl(source)
            seen.append((str(ctx.exception), ctx.exception.line, ctx.exception.column))
        self.assertEqual(seen, [seen[0]] * 3)
        self.assertEqual(seen[0], ("<dsl>:2:9: Unterminated block comment", 2, 9))

    def test_caret_points_at_open_marker(self):
        source = "search dsl\nnoise() /* unclosed"
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl(source)
        rendered = format_diagnostic(source, ctx.exception).splitlines()
        self.assertEqual(rendered[0], "<dsl>:2:9: Unterminated block comment")
        self.assertEqual(rendered[1], "noise() /* unclosed")
        self.assertEqual(rendered[2], " " * 8 + "^")


class NonNestedBlockCommentTest(unittest.TestCase):
    def test_nested_opener_closes_at_first_closer(self):
        self.assertEqual([name for _, name in lexemes("/* /* */ render(o0)")],
                         ["render", "(", "o0", ")"])
        self.assertEqual(located("/* /* */ render(o0)")[0], ("render", 1, 10))

    def test_text_after_first_closer_is_source(self):
        # `/* a /* b */` closes at the first `*/`; ` c */` is then code.
        self.assertEqual(lexemes("/* a /* b */ c */"),
                         [("identifier", "c"), ("operator", "*"), ("operator", "/")])
        with self.assertRaises(DslError) as ctx:
            parse_dsl("/* a /* b */ c */")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 16))

    def test_second_unclosed_opener_still_fails(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("/* /* */ /* x")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 10))
        self.assertIn("Unterminated block comment", str(ctx.exception))

    def test_only_closer_is_the_terminator(self):
        for source in ("/*/", "/**", "/* *", "/* a *"):
            with self.subTest(source=source):
                with self.assertRaises(DslError):
                    tokenize_dsl(source)
        self.assertEqual(lexemes("/**/*/"), [("operator", "*"), ("operator", "/")])

    def test_stripped_comment_still_advances_locations(self):
        # Removing a comment must not renumber later tokens: `b` sits on line 2
        # column 6 in the source, not where it would land if the comment were
        # deleted. Adjacent comments collapse with no token between them.
        self.assertEqual(located("a /* c\nd */ b"), [("a", 1, 1), ("b", 2, 6)])
        self.assertEqual([name for _, name in lexemes("/* ok *//* also */render(o0)")],
                         ["render", "(", "o0", ")"])


class StrayCloserTest(unittest.TestCase):
    def test_stray_closer_lexes_as_two_operators(self):
        self.assertEqual(lexemes("a*/b"),
                         [("identifier", "a"), ("operator", "*"), ("operator", "/"),
                          ("identifier", "b")])
        self.assertEqual(located("render(o0) */")[4:], [("*", 1, 12), ("/", 1, 13)])

    def test_stray_closer_fails_cleanly_in_a_valid_program(self):
        for source, line, column, message in (
                (VALID + " */", 4, 12, "Expected effect or IO function name"),
                ("search dsl\n*/\nnoise()", 2, 1, "Expected effect or IO function name"),
                ("search dsl\nlet a = */", 2, 9, "Expected DSL value"),
                (VALID + " /* ok */ */", 4, 21, "Expected effect or IO function name")):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    parse_dsl(source)
                error = ctx.exception
                self.assertEqual((error.line, error.column), (line, column))
                self.assertIn(message, str(error))
                self.assertIsNone(error.code)
                self.assertNotIn("Unterminated block comment", str(error))
        # The clean form of the same program still parses.
        self.assertEqual(parse_dsl(VALID)["render"]["name"], "o0")

    def test_stray_closer_does_not_raise_in_the_lexer(self):
        self.assertIn(("operator", "/"), lexemes("*/"))


class CommentTextInsideStringTest(unittest.TestCase):
    def test_markers_are_string_text(self):
        self.assertEqual(lexemes('"/*c*/"'), [("string", "/*c*/")])
        self.assertEqual(lexemes("'/* */'"), [("string", "/* */")])
        self.assertEqual(lexemes('"*/"'), [("string", "*/")])
        self.assertEqual(lexemes('"""a\n/* keep */\nb"""'), [("string", "a\n/* keep */\nb")])
        self.assertEqual(located('"/*c*/"'), [("/*c*/", 1, 1)])

    def test_open_marker_in_string_is_not_an_unclosed_comment(self):
        self.assertEqual(lexemes('render("/*")'),
                         [("keyword", "render"), ("punctuation", "("),
                          ("string", "/*"), ("punctuation", ")")])

    def test_comment_after_string_still_strips(self):
        self.assertEqual(lexemes('"*/" /* real */ render(o0)'),
                         [("string", "*/"), ("keyword", "render"),
                          ("punctuation", "("), ("surface", "o0"), ("punctuation", ")")])


if __name__ == "__main__":
    unittest.main()
