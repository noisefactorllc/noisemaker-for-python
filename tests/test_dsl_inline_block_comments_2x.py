"""Inline ``/* ... */`` block comments separate tokens in the 2.x DSL.

A comment written between two tokens is removed, not glued to its neighbours:
``search/*c*/synth`` lexes exactly like ``search synth``, and a commented
program parses to the same tree as its whitespace-separated spelling. Comments
do not nest: ``/* a /* b */`` ends at the first ``*/``, and a ``*/`` with no
open comment is left as the two operators ``*`` ``/``, which the parser then
rejects with one deterministic, located diagnostic.

The canonical JS engine (``shaders/src/lang/lexer.js`` and ``parser.js``) is not
vendored in this checkout, so parity against that source is not checked here;
the assertions pin what this port ships.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def without_locations(node):
    """AST with every ``loc`` dropped: positions differ, structure must not."""
    if isinstance(node, dict):
        return {key: without_locations(value) for key, value in node.items() if key != "loc"}
    if isinstance(node, list):
        return [without_locations(value) for value in node]
    return node


class TokenSeparationTest(unittest.TestCase):
    def test_keyword_and_identifier_do_not_merge(self):
        self.assertEqual(
            lexemes("search/*c*/synth"),
            [("keyword", "search"), ("identifier", "synth")],
        )
        self.assertEqual(lexemes("search/*c*/synth"), lexemes("search synth"))

    def test_let_binding_keeps_name_equals_and_value_apart(self):
        self.assertEqual(
            lexemes("let/*c*/a/*c*/=/*c*/1"),
            [("keyword", "let"), ("identifier", "a"), ("punctuation", "="), ("number", "1")],
        )
        self.assertEqual(lexemes("let/*c*/a/*c*/=/*c*/1"), lexemes("let a = 1"))

    def test_call_arguments_keep_identifier_colon_and_number_apart(self):
        self.assertEqual(
            lexemes("noise(/*c*/scale/*c*/:/*c*/2/*c*/)"),
            [("identifier", "noise"), ("punctuation", "("), ("identifier", "scale"),
             ("punctuation", ":"), ("number", "2"), ("punctuation", ")")],
        )
        self.assertEqual(lexemes("noise(/*c*/scale/*c*/:/*c*/2/*c*/)"),
                         lexemes("noise(scale: 2)"))

    def test_numbers_and_operators_stay_apart(self):
        self.assertEqual(lexemes("1/*c*/+/*c*/2"),
                         [("number", "1"), ("operator", "+"), ("number", "2")])
        self.assertEqual(lexemes("1/*c*/2"), [("number", "1"), ("number", "2")])

    def test_operator_after_a_comment_is_not_part_of_the_closer(self):
        self.assertEqual(lexemes("a/*c*//b"),
                         [("identifier", "a"), ("operator", "/"), ("identifier", "b")])

    def test_comment_text_spans_lines_between_tokens(self):
        self.assertEqual(
            lexemes("search/*one\ntwo*/synth"),
            [("keyword", "search"), ("identifier", "synth")],
        )


class KeywordArgumentTest(unittest.TestCase):
    def test_comment_before_colon_parses_like_a_space(self):
        plain = parse_dsl("search dsl\nnoise(scale: 2)\nrender(o0)")
        commented = parse_dsl("search dsl\nnoise(scale/*c*/: 2)\nrender(o0)")
        self.assertEqual(without_locations(commented), without_locations(plain))
        argument = commented["chains"][0]["calls"][0]["args"][0]
        self.assertEqual((argument["name"], argument["value"]), ("scale", 2))

    def test_comments_around_every_part_of_the_argument(self):
        plain = parse_dsl("search dsl\nnoise(scale: 2, seed: 3)\nrender(o0)")
        commented = parse_dsl(
            "search dsl\nnoise(/*a*/scale/*b*/:/*c*/2,/*d*/seed/*e*/:/*f*/3/*g*/)\nrender(o0)"
        )
        self.assertEqual(without_locations(commented), without_locations(plain))

    def test_comment_between_positional_arguments(self):
        plain = parse_dsl("search dsl\nblend(read(o0), 0.5)\nrender(o0)")
        commented = parse_dsl("search dsl\nblend(/*a*/read(o0)/*b*/,/*c*/0.5/*d*/)\nrender(o0)")
        self.assertEqual(without_locations(commented), without_locations(plain))


class ChainSegmentTest(unittest.TestCase):
    def test_comments_around_dots_join_the_same_chain(self):
        plain = parse_dsl("search dsl\nnoise().write(o0)\nrender(o0)")
        commented = parse_dsl("search dsl\nnoise()/*c*/./*c*/write(o0)\nrender(o0)")
        self.assertEqual(without_locations(commented), without_locations(plain))
        calls = commented["chains"][0]["calls"]
        self.assertEqual([call["name"] for call in calls], ["noise", "write"])

    def test_commented_multi_segment_chain(self):
        plain = parse_dsl("search dsl\nnoise().contrast(amount: 1.5).write(o0)\nrender(o0)")
        commented = parse_dsl(
            "search dsl\nnoise()/*a*/./*b*/contrast/*c*/(/*d*/amount/*e*/:/*f*/1.5)/*g*/"
            "./*h*/write/*i*/(/*j*/o0/*k*/)\nrender(o0)"
        )
        self.assertEqual(without_locations(commented), without_locations(plain))
        self.assertEqual([call["name"] for call in commented["chains"][0]["calls"]],
                         ["noise", "contrast", "write"])


class NonNestedBlockCommentTest(unittest.TestCase):
    def test_nested_opener_closes_at_the_first_closer(self):
        # `/* a /* b */` ends at the first `*/`; `noise()` is then source.
        self.assertEqual(lexemes("/* a /* b */ noise()"),
                         [("identifier", "noise"), ("punctuation", "("), ("punctuation", ")")])
        self.assertEqual(parse_dsl("search dsl\n/* a /* b */ noise()\nrender(o0)")["chains"][0]
                         ["calls"][0]["name"], "noise")

    def test_text_after_the_first_closer_is_source(self):
        self.assertEqual(lexemes("/* a /* b */ c"), [("identifier", "c")])

    def test_stray_closer_is_two_operators(self):
        self.assertEqual(lexemes("a*/b"),
                         [("identifier", "a"), ("operator", "*"), ("operator", "/"),
                          ("identifier", "b")])

    def test_stray_closer_fails_deterministically(self):
        source = "search dsl\nnoise() */\nrender(o0)"
        seen = []
        for _ in range(3):
            with self.assertRaises(DslError) as ctx:
                parse_dsl(source)
            error = ctx.exception
            seen.append((error.source_name, error.line, error.column, error.code,
                         str(error).split(": ", 1)[1]))
        self.assertEqual(seen, [seen[0]] * 3)
        self.assertEqual(seen[0][1:], (2, 9, None, "Expected effect or IO function name"))
        self.assertNotIn("Unterminated block comment", str(seen[0]))

    def test_second_unclosed_opener_still_reports_unterminated(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("search dsl\n/* /* */ /* x")
        self.assertIn("Unterminated block comment", str(ctx.exception))
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 10))


if __name__ == "__main__":
    unittest.main()
