"""Operator precedence, chained unary signs and parenthesized grouping in the 2.x DSL.

The 2.x value grammar has exactly four binary operators (``+ - * /``) at two
precedence levels -- ``*``/``/`` above ``+``/``-`` -- both left associative,
and two prefix operators (``+``/``-``) that stack. There is no ``!``, no
comparison and no ``&&``/``||``: ``true``/``false`` are plain boolean values,
not the operands of a boolean expression. These tests pin the observable
behaviour of that grammar through the compiler, plus the token stream that
feeds it.

Checked here: precedence and associativity across ``+ - * /``, signs that stay
separate tokens and stack arbitrarily (``--x``, ``-+x``, ``+-x``), parenthesized
grouping at any depth in expressions and inside call arguments, and a located
``DslError`` (never a bare Python error) for the constructs the grammar does not
have: ``!true``, arithmetic over a boolean, and a dangling sign.

Not checked: a side-by-side run against the upstream JavaScript lexer/parser --
that tree is not in this checkout.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl
from noisemaker_cpu.renderer import _meta


def _effects():
    return _meta()["effects"]


def _offset(expression):
    """Compile `expression` as channel's ``offset`` and return its compiled value."""
    source = (
        "search synth, filter\n"
        "solid(color: #336699).channel(offset: %s).write(o0)\n"
        "render(o0)"
    ) % (expression,)
    return compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]["offset"]


def _channel(args):
    """Compile `args` as channel's whole argument list and return its params."""
    source = (
        "search synth, filter\n"
        "solid(color: #336699).channel(%s).write(o0)\n"
        "render(o0)"
    ) % (args,)
    return compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]


def _lexemes(source):
    return [token["lexeme"] for token in tokenize_dsl(source) if token["type"] != "eof"]


class ArithmeticPrecedenceTest(unittest.TestCase):
    """``*``/``/`` bind above ``+``/``-``, and each level is left associative."""

    def test_multiplication_binds_above_addition(self):
        self.assertEqual(_offset("2 + 3 * 4"), 14.0)
        self.assertEqual(_offset("2 * 3 + 4"), 10.0)
        self.assertEqual(_offset("1 + 2 * 3 - 4 / 2"), 5.0)
        self.assertEqual(_offset("2 + 3 * 4 / 2 - 1"), 7.0)

    def test_multiplication_binds_above_subtraction(self):
        self.assertEqual(_offset("10 - 2 * 3"), 4.0)
        self.assertEqual(_offset("2 * 3 - 10"), -4.0)
        self.assertEqual(_offset("100 - 10 - 2 * 3"), 84.0)

    def test_division_shares_the_high_level(self):
        self.assertEqual(_offset("10 / 4 * 2"), 5.0)
        self.assertEqual(_offset("2 * 10 / 4"), 5.0)
        self.assertEqual(_offset("1 + 8 / 4 * 3"), 7.0)

    def test_left_associativity_at_both_levels(self):
        self.assertEqual(_offset("1 - 2 - 3 - 4"), -8.0)
        self.assertEqual(_offset("8 / 4 / 2"), 1.0)
        self.assertEqual(_offset("2 - 3 + 4 - 5"), -2.0)
        self.assertEqual(_offset("2 / 3 * 3"), 2.0)

    def test_precedence_is_local_to_each_operand(self):
        self.assertEqual(_offset("2 * 3 + 4 * 5"), 26.0)
        self.assertEqual(_offset("1 + 2 * 3 + 4 * 5"), 27.0)
        self.assertEqual(_offset("2 * 3 * 4 + 1"), 25.0)

    def test_division_by_zero_follows_ieee_doubles(self):
        self.assertTrue(math.isinf(_offset("1 / 0")))
        self.assertLess(_offset("-1 / 0"), 0)
        self.assertTrue(math.isnan(_offset("0 / 0")))


class ChainedUnaryTest(unittest.TestCase):
    """A sign is its own token and prefix signs stack from the value outwards."""

    def test_signs_stay_separate_tokens(self):
        self.assertEqual(_lexemes("--1"), ["-", "-", "1"])
        self.assertEqual(_lexemes("-+1"), ["-", "+", "1"])
        self.assertEqual(_lexemes("+-1"), ["+", "-", "1"])

    def test_double_and_mixed_signs_negate_pairwise(self):
        self.assertEqual(_offset("--1"), 1.0)
        self.assertEqual(_offset("-+1"), -1.0)
        self.assertEqual(_offset("+-1"), -1.0)
        self.assertEqual(_offset("---1"), -1.0)
        self.assertEqual(_offset("--+1"), 1.0)

    def test_long_runs_alternate_and_terminate(self):
        self.assertEqual(_offset("-+-+-1"), -1.0)
        self.assertEqual(_offset("+-+-+1"), 1.0)
        self.assertEqual(_offset("-" * 8 + "1"), 1.0)
        self.assertEqual(_offset("-" * 9 + "1"), -1.0)

    def test_signed_constants_and_groups(self):
        self.assertEqual(_offset("--Math.PI"), math.pi)
        self.assertEqual(_offset("-+-Math.PI"), math.pi)
        self.assertEqual(_offset("--(1 + 2)"), 3.0)
        self.assertEqual(_offset("-(--2)"), -2.0)
        self.assertEqual(_offset("--(-2)"), -2.0)
        self.assertEqual(_offset("--(--2)"), 2.0)

    def test_unary_binds_tighter_than_binary_operators(self):
        self.assertEqual(_offset("-2 * 3"), -6.0)
        self.assertEqual(_offset("2 * -3"), -6.0)
        self.assertEqual(_offset("2 * -3 * -4"), 24.0)
        self.assertEqual(_offset("-(1 + 2) * 3"), -9.0)
        self.assertEqual(_offset("-(--1) * 2"), -2.0)
        self.assertEqual(_offset("-(-2) + -3"), -1.0)

    def test_chained_signs_inside_call_arguments(self):
        self.assertEqual(_channel("channel: vec2(--1, -+-2)"), {"channel": [1.0, 2.0]})
        self.assertEqual(_channel("offset: -(-1), scale: --2"), {"offset": 1.0, "scale": 2.0})


class BooleanValueTest(unittest.TestCase):
    """`true`/`false` are values, not part of a boolean operator grammar."""

    def test_literals_survive_as_booleans(self):
        self.assertIs(_offset("true"), True)
        self.assertIs(_offset("false"), False)
        self.assertIs(_offset("(true)"), True)
        self.assertIs(_offset("((false))"), False)

    def test_boolean_keyword_argument_keeps_its_type(self):
        source = "search synth, filter\nnoise(ridges: (true)).write(o0)\nrender(o0)"
        params = compile_dsl(source, _effects())["chains"][0]["steps"][0]["params"]
        self.assertIs(params["ridges"], True)

    def test_no_logical_not_operator(self):
        # `!` is not an operator in 2.x; it is rejected by the tokenizer.
        for expression in ("!true", "--!true", "!!false"):
            with self.subTest(expression=expression):
                with self.assertRaises(DslError):
                    _offset(expression)

    def test_arithmetic_over_a_boolean_is_a_located_error(self):
        for expression in ("true * 2", "1 + true", "-(true)", "--(true)"):
            with self.subTest(expression=expression):
                with self.assertRaises(DslError) as caught:
                    _offset(expression)
                self.assertGreaterEqual(caught.exception.line, 2)
                self.assertGreater(caught.exception.column, 1)

    def test_no_comparison_or_logical_operators(self):
        for expression in ("true && false", "1 < 2", "1 == 1", "true || false"):
            with self.subTest(expression=expression):
                with self.assertRaises(DslError):
                    _offset(expression)


class ParenthesizedGroupingTest(unittest.TestCase):
    """Parentheses override precedence at any depth, including inside arguments."""

    def test_group_changes_the_result(self):
        self.assertEqual(_offset("2 + 3 * 4"), 14.0)
        self.assertEqual(_offset("(2 + 3) * 4"), 20.0)
        self.assertEqual(_offset("2 * (3 + 4)"), 14.0)
        self.assertEqual(_offset("(2 + 3) * (4 - 1)"), 15.0)

    def test_nested_groups_keep_their_own_order(self):
        self.assertEqual(_offset("((2 + 3) * (4 - 1)) / (1 + 1)"), 7.5)
        self.assertEqual(_offset("((((1 + 2)))) * ((3))"), 9.0)
        self.assertEqual(_offset("(1 + (2 * (3 + 4)))"), 15.0)
        self.assertEqual(_offset("((2 + 3) * (4 - 1)) - ((2))"), 13.0)

    def test_group_binds_as_a_single_unary_operand(self):
        self.assertEqual(_offset("-( (2) )"), -2.0)
        self.assertEqual(_offset("-(2 + 3) * -(2)"), 10.0)
        self.assertEqual(_offset("(0.5)"), 0.5)
        self.assertEqual(_offset("(-0.5)"), -0.5)

    def test_grouping_inside_positional_call_arguments(self):
        self.assertEqual(_offset("vec2((1 + 2) * 3, -( (2) ))"), [9.0, -2.0])
        self.assertEqual(_offset("vec3((2) * (3), ((4)), -(1 + 1))"), [6.0, 4.0, -2.0])

    def test_grouping_inside_nested_call_arguments(self):
        self.assertEqual(
            _offset("vec2(vec2((1 + 2) * 3, 2 * (3 + 4)), -(-5))"),
            [[9.0, 14.0], 5.0],
        )
        self.assertEqual(
            _offset("vec2(vec2(-(1 + 2), (3)), ((4)))"),
            [[-3.0, 3.0], 4.0],
        )

    def test_grouping_survives_named_and_positional_arguments(self):
        self.assertEqual(
            _channel("offset: (1 + 2) * 3, scale: vec2(-(1), (2))"),
            {"offset": 9.0, "scale": [-1.0, 2.0]},
        )
        self.assertEqual(_channel("channel: ((1 + 2))"), {"channel": 3.0})


class MalformedGroupingIsADslErrorTest(unittest.TestCase):
    """Unbalanced or empty parentheses must surface as a located DslError."""

    MALFORMED = [
        "()",
        "(1 + 2",
        "1 + 2)",
        "(,1)",
        "vec2(()",
        "vec2(1, (2)",
        "((2 + 3)",
        "1 + (* 2)",
    ]

    def test_every_malformed_group_raises_dsl_error(self):
        for expression in self.MALFORMED:
            with self.subTest(expression=expression):
                with self.assertRaises(DslError) as caught:
                    _offset(expression)
                self.assertIn(":", str(caught.exception))

    def test_no_python_error_escapes(self):
        for expression in self.MALFORMED:
            with self.subTest(expression=expression):
                try:
                    _offset(expression)
                except DslError:
                    continue
                except Exception as error:  # noqa: BLE001 - the point of the check
                    self.fail("%r leaked %s: %s" % (expression, type(error).__name__, error))
                else:
                    self.fail("%r compiled instead of raising" % (expression,))


if __name__ == "__main__":
    unittest.main()
