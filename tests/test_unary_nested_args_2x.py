"""Unary sign and nested-argument edge cases in the 2.x DSL (stdlib unittest).

The lexer keeps sign characters as separate operator tokens (never folded into
the numeric literal), so the parser's unary rule has to consume every `-`/`+`
before a number, including stacked signs, signs before parenthesized
expressions, and signed components inside `vec2(...)`/array arguments, without
re-scanning the literal and without dropping the exponent's own sign.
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


def _params(expression, step=1):
    """Compile `expression` as filter/channel's `offset`, return that param."""
    source = (
        "search synth, filter\n"
        "solid(color: #336699).channel(offset: %s).write(o0)\n"
        "render(o0)"
    ) % (expression,)
    return compile_dsl(source, _effects())["chains"][0]["steps"][step]["params"]


def _lexemes(source):
    return [token["lexeme"] for token in tokenize_dsl(source) if token["type"] != "eof"]


class SignStaysAnOperatorTest(unittest.TestCase):
    def test_leading_minus_is_not_part_of_the_literal(self):
        self.assertEqual(_lexemes("-0.5"), ["-", "0.5"])

    def test_leading_plus_is_not_part_of_the_literal(self):
        self.assertEqual(_lexemes("+2.0"), ["+", "2.0"])

    def test_negative_exponent_keeps_its_own_sign(self):
        # The literal ends before the exponent; the exponent's sign is an
        # operator token, exactly like the leading sign.
        self.assertEqual(_lexemes("-1e-3"), ["-", "1", "e", "-", "3"])
        self.assertEqual(_lexemes("1.e-3"), ["1", ".", "e", "-", "3"])

    def test_double_negation_is_two_operators(self):
        self.assertEqual(_lexemes("--1"), ["-", "-", "1"])


class SignedArgumentValueTest(unittest.TestCase):
    def test_negative_fraction(self):
        self.assertEqual(_params("-0.5")["offset"], -0.5)

    def test_negative_scientific(self):
        # Exponent forms are rejected now; the decimal-digit spelling of the
        # same value must still parse and keep its sign.
        self.assertEqual(_params("-0.001")["offset"], -0.001)

    def test_explicit_plus(self):
        self.assertEqual(_params("+2.0")["offset"], 2.0)

    def test_double_negation(self):
        self.assertEqual(_params("--1")["offset"], 1.0)

    def test_spaced_and_mixed_signs(self):
        self.assertEqual(_params("- - 1")["offset"], 1.0)
        self.assertEqual(_params("+ -2")["offset"], -2.0)
        self.assertEqual(_params("-+1")["offset"], -1.0)

    def test_sign_survives_space_comment_and_newline(self):
        self.assertEqual(_params("- 0.5")["offset"], -0.5)
        self.assertEqual(_params("-/*c*/0.5")["offset"], -0.5)
        self.assertEqual(_params("-\n 0.5")["offset"], -0.5)

    def test_negative_zero_keeps_its_sign(self):
        self.assertEqual(math.copysign(1.0, _params("-0")["offset"]), -1.0)


class SignedVectorComponentTest(unittest.TestCase):
    def test_negative_components_without_space(self):
        self.assertEqual(_params("vec2(-1,-0.5)")["offset"], [-1.0, -0.5])

    def test_negative_components_with_space(self):
        self.assertEqual(_params("vec2( -1 , -0.5 )")["offset"], [-1.0, -0.5])

    def test_stacked_signs_inside_vector(self):
        self.assertEqual(_params("vec2(--1, - -2)")["offset"], [1.0, 2.0])

    def test_negative_scientific_inside_vector(self):
        self.assertEqual(_params("vec2(-0.001, +2.0)")["offset"], [-0.001, 2.0])

    def test_negative_components_across_lines(self):
        params = _params("vec2(-1,\n -0.5)")
        self.assertEqual(params["offset"], [-1.0, -0.5])

    def test_negative_array_components(self):
        self.assertEqual(_params("[-1, -0.5]")["offset"], [-1.0, -0.5])


class NestedParenthesizedExpressionTest(unittest.TestCase):
    def test_negated_group(self):
        self.assertEqual(_params("-(0.5 + 0.25)")["offset"], -0.75)

    def test_nested_group(self):
        self.assertEqual(_params("(2 * (1 - 0.75))")["offset"], 0.5)

    def test_redundant_parentheses_keep_the_sign(self):
        self.assertEqual(_params("(((-1)))")["offset"], -1.0)

    def test_double_negative_group(self):
        self.assertEqual(_params("-(-(-0.5))")["offset"], -0.5)
        self.assertEqual(_params("-(-0.5)")["offset"], 0.5)

    def test_binary_minus_before_unary_minus(self):
        self.assertEqual(_params("1 - -1")["offset"], 2.0)
        self.assertEqual(_params("2*-1")["offset"], -2.0)
        self.assertEqual(_params("-(1+2)*-(1-2)")["offset"], -3.0)


class NestedCallArgumentTest(unittest.TestCase):
    def test_signs_on_every_level(self):
        source = (
            "search synth, filter\n"
            "noise(scaleX: -1, scaleY: +4).channel(offset: -0.5).write(o0)\n"
            "render(o0)"
        )
        steps = compile_dsl(source, _effects())["chains"][0]["steps"]
        self.assertEqual(steps[0]["params"], {"scaleX": -1.0, "scaleY": 4.0})
        self.assertEqual(steps[1]["params"], {"offset": -0.5})

    def test_named_argument_spanning_lines_with_trailing_comment(self):
        source = (
            "search synth, filter\n"
            "solid(color: #336699).channel(\n"
            "  offset: vec2(-1,\n"
            "              -0.5), // trailing\n"
            "  scale: -0.001\n"
            ").write(o0)\n"
            "render(o0)"
        )
        params = compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]
        self.assertEqual(params, {"offset": [-1.0, -0.5], "scale": -0.001})

    def test_negation_inside_let_arithmetic(self):
        source = (
            "search synth, filter\n"
            "let m = -0.001 * +2.0\n"
            "solid(color: #336699).channel(offset: m, scale: --1).write(o0)\n"
            "render(o0)"
        )
        params = compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]
        self.assertEqual(params, {"offset": -0.002, "scale": 1.0})


class MalformedSignStillADslErrorTest(unittest.TestCase):
    def test_truncated_forms_raise_dsl_error(self):
        for expression in ("-", "+", "--", "vec2(-1,", "(-1", "-1e-", "vec2(-1,,2)"):
            with self.subTest(expression=expression):
                with self.assertRaises(DslError):
                    _params(expression)

    def test_sign_is_refused_on_a_vector_value(self):
        with self.assertRaises(DslError):
            _params("-vec2(1,2)")


if __name__ == "__main__":
    unittest.main()
