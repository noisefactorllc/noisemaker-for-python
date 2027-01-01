"""Numeric literal boundaries for the 2.x DSL lexer.

The 2.x tokenizer's number branch is deliberately narrow: a number is a run of
ASCII digits, optionally followed by *one* dot that itself has a digit after
it.  Nothing else joins the lexeme.  That single rule produces every boundary
pinned here:

* a leading dot needs a digit behind it, so ``.5``/``.25`` are literals but a
  bare ``.`` is punctuation;
* a trailing dot has no digit behind it, so ``1.`` and ``12.`` split into a
  number plus punctuation, and ``1.2.3.`` is ``1.2`` / ``.3`` / ``.``;
* leading zeros stay in the lexeme and only affect the value (``007`` is
  ``7.0``, ``00.5`` is ``0.5``);
* an exponent is *not* part of the literal: ``1e5`` is the number ``1``
  followed by the identifier ``e5``, and ``1E-3`` is ``1`` / ``E`` / ``-`` /
  ``3``;
* a sign is always an operator token, never part of the literal;
* the literal stops before any suffix, so ``0x10`` is ``0`` + ``x10`` and
  ``1_000`` is ``1`` + ``_000``.

Because the split is silent, a value site is where a dotted run is reported:
``1.``, ``1.e2``, ``1e1`` and ``.5e+1`` are rejected inside a call argument at
the token the parser stops on.  Version triples are *not* values and keep
working (see ``tests/test_number_literals_2x.py``).

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl

CALL = "search dsl\nnoise({})\nrender(o0)"
LET = "search dsl\nlet a = {}\nrender(o0)"


def tokens(source):
    return [tok for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def located(source):
    """type, lexeme, line, column and value for every non-eof token."""
    return [(tok["type"], tok["lexeme"], tok["line"], tok["column"], tok["value"])
            for tok in tokens(source)]


class SingleDecimalTest(unittest.TestCase):
    def assertSingle(self, source, lexeme, value):
        self.assertEqual(located(source), [("number", lexeme, 1, 1, value)])

    def test_leading_dot_forms_are_one_literal(self):
        self.assertSingle(".5", ".5", 0.5)
        self.assertSingle(".25", ".25", 0.25)

    def test_leading_zeros_are_one_literal(self):
        self.assertSingle("007", "007", 7.0)
        self.assertSingle("00.5", "00.5", 0.5)

    def test_ordinary_decimal_is_one_literal(self):
        self.assertSingle("3.14", "3.14", 3.14)

    def test_leading_dot_literal_starts_on_the_dot(self):
        self.assertEqual(located("let a = .25"), [
            ("keyword", "let", 1, 1, None), ("identifier", "a", 1, 5, None),
            ("punctuation", "=", 1, 7, None), ("number", ".25", 1, 9, 0.25)])

    def test_leading_zeros_parse_to_the_same_value_as_the_short_form(self):
        for source, value in ((LET.format(".5"), 0.5), (LET.format("007"), 7.0),
                              (LET.format("00.5"), 0.5), (LET.format("1.2"), 1.2)):
            with self.subTest(source=source):
                self.assertEqual(parse_dsl(source)["bindings"][0]["value"], value)


class TrailingDotSplitTest(unittest.TestCase):
    def test_trailing_dot_is_punctuation_at_its_own_column(self):
        self.assertEqual(located("1."), [("number", "1", 1, 1, 1.0), ("punctuation", ".", 1, 2, None)])
        self.assertEqual(located("12."), [("number", "12", 1, 1, 12.0), ("punctuation", ".", 1, 3, None)])

    def test_double_trailing_dot_is_two_punctuators(self):
        self.assertEqual(located("1.."), [
            ("number", "1", 1, 1, 1.0), ("punctuation", ".", 1, 2, None),
            ("punctuation", ".", 1, 3, None)])

    def test_member_chain_after_trailing_dot_literal(self):
        # `1.` no longer swallows the dot, so the chain separator is its own token.
        self.assertEqual(located("1.foo"), [
            ("number", "1", 1, 1, 1.0), ("punctuation", ".", 1, 2, None),
            ("identifier", "foo", 1, 3, None)])


class MultiDotSplitTest(unittest.TestCase):
    def test_dotted_run_splits_at_each_literal_boundary(self):
        self.assertEqual(located("1.2.3."), [
            ("number", "1.2", 1, 1, 1.2), ("number", ".3", 1, 4, 0.3),
            ("punctuation", ".", 1, 6, None)])

    def test_three_part_run_keeps_two_numbers_then_dot(self):
        self.assertEqual(located("1.2.3"), [
            ("number", "1.2", 1, 1, 1.2), ("number", ".3", 1, 4, 0.3)])

    def test_member_after_decimal_keeps_the_dot_then_identifier(self):
        self.assertEqual(located("0.5.foo"), [
            ("number", "0.5", 1, 1, 0.5), ("punctuation", ".", 1, 4, None),
            ("identifier", "foo", 1, 5, None)])

    def test_whitespace_never_merges_a_dotted_run(self):
        self.assertEqual(located("1.2 .3"), [
            ("number", "1.2", 1, 1, 1.2), ("number", ".3", 1, 5, 0.3)])


class ExponentStopsTheLiteralTest(unittest.TestCase):
    def test_lowercase_exponent_is_a_suffix_identifier(self):
        self.assertEqual(located("1e5"), [
            ("number", "1", 1, 1, 1.0), ("identifier", "e5", 1, 2, None)])

    def test_truncated_exponent_is_a_suffix_identifier(self):
        self.assertEqual(located("1e"), [
            ("number", "1", 1, 1, 1.0), ("identifier", "e", 1, 2, None)])

    def test_signed_exponent_splits_into_identifier_operator_number(self):
        self.assertEqual(located("1E-3"), [
            ("number", "1", 1, 1, 1.0), ("identifier", "E", 1, 2, None),
            ("operator", "-", 1, 3, None), ("number", "3", 1, 4, 3.0)])

    def test_leading_dot_literal_stops_before_the_exponent(self):
        self.assertEqual(located(".5e+1"), [
            ("number", ".5", 1, 1, 0.5), ("identifier", "e", 1, 3, None),
            ("operator", "+", 1, 4, None), ("number", "1", 1, 5, 1.0)])

    def test_trailing_dot_then_exponent_splits_into_three(self):
        self.assertEqual(located("1.e2"), [
            ("number", "1", 1, 1, 1.0), ("punctuation", ".", 1, 2, None),
            ("identifier", "e2", 1, 3, None)])


class SuffixStopsTheLiteralTest(unittest.TestCase):
    def test_hex_prefix_is_not_a_hex_literal(self):
        self.assertEqual(located("0x10"), [
            ("number", "0", 1, 1, 0.0), ("identifier", "x10", 1, 2, None)])

    def test_underscore_separators_are_not_digits(self):
        self.assertEqual(located("1_000"), [
            ("number", "1", 1, 1, 1.0), ("identifier", "_000", 1, 2, None)])

    def test_identifier_glued_to_a_decimal_still_splits(self):
        self.assertEqual(located("1.5f"), [
            ("number", "1.5", 1, 1, 1.5), ("identifier", "f", 1, 4, None)])


class SignIsOperatorTest(unittest.TestCase):
    def test_signs_are_operators_and_never_part_of_the_literal(self):
        self.assertEqual(located("-1.5"), [
            ("operator", "-", 1, 1, None), ("number", "1.5", 1, 2, 1.5)])
        self.assertEqual(located("+1.5"), [
            ("operator", "+", 1, 1, None), ("number", "1.5", 1, 2, 1.5)])

    def test_signed_leading_dot_literal(self):
        self.assertEqual(located("-.5"), [
            ("operator", "-", 1, 1, None), ("number", ".5", 1, 2, 0.5)])
        self.assertEqual(parse_dsl(LET.format("-.5"))["bindings"][0]["value"], -0.5)


class CallArgumentRejectionTest(unittest.TestCase):
    """A split dotted/exponent run is a hard error where a value is consumed."""

    def assertRejected(self, body, column):
        source = CALL.format(body)
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        error = ctx.exception
        self.assertIsInstance(error, SyntaxError)
        self.assertIsNone(error.code)
        self.assertEqual((error.line, error.column), (2, column), str(error))
        self.assertIn('Expected ")"', str(error))

    def test_trailing_dot_argument_is_rejected(self):
        self.assertRejected("1.", 8)

    def test_trailing_dot_exponent_argument_is_rejected(self):
        self.assertRejected("1.e2", 8)

    def test_exponent_argument_is_rejected(self):
        self.assertRejected("1e1", 8)

    def test_signed_exponent_argument_is_rejected(self):
        self.assertRejected(".5e+1", 9)

    def test_rejection_is_deterministic(self):
        source = CALL.format("1e1")
        seen = []
        for _ in range(3):
            with self.assertRaises(DslError) as ctx:
                parse_dsl(source)
            seen.append((str(ctx.exception), ctx.exception.line, ctx.exception.column))
        self.assertEqual(seen, [seen[0]] * 3)

    def test_plain_decimal_arguments_still_parse(self):
        self.assertEqual(
            [(tok["lexeme"], tok["value"]) for tok in tokens(CALL.format("0.5, .25, 007, 00.5, 3.14"))
             if tok["type"] == "number"],
            [("0.5", 0.5), (".25", 0.25), ("007", 7.0), ("00.5", 0.5), ("3.14", 3.14)])
        self.assertEqual(
            [(arg["name"], arg["value"]) for arg in
             parse_dsl(CALL.format("0.5, .25"))["chains"][0]["calls"][0]["args"]],
            [(None, 0.5), (None, 0.25)])

    def test_leading_zero_arguments_keep_their_values(self):
        self.assertEqual(
            [arg["value"] for arg in
             parse_dsl(CALL.format("007, 00.5, 3.14"))["chains"][0]["calls"][0]["args"]],
            [7.0, 0.5, 3.14])
