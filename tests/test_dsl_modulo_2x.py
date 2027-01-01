"""W26 D25.4: the `%` operator in the 2.x DSL tokenizer and parser.

Pins the canonical noisemaker 2.x oracle (569f3f93dc):

* `%` tokenizes as an operator at multiplicative precedence, left-associative,
  alongside `*` and `/`;
* the parser folds it with *truncating* remainder semantics (sign of the
  dividend, `math.fmod`), not Python's floored `%`;
* `x % 0` is not folded: it stays a deferred Binary node, so parsing neither
  raises ZeroDivisionError nor substitutes NaN;
* `/` is real scalar division even for two integer literals.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import math
import unittest

from noisemaker_cpu.dsl import parse_dsl
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl


def _tokens(source):
    return [t for t in tokenize_dsl(source) if t["type"] != "eof"]


def _binding(expr):
    """Parse ``let a = <expr>`` and return the bound value."""
    source = "search synth\nlet a = %s\nrender(o0)\n" % expr
    return parse_dsl(source)["bindings"][0]["value"]


# Exponents are not part of a literal in this grammar, so an overflowing value
# is spelled as its plain digit run (the float is ``inf``).
OVERFLOWING_LITERAL = "1" + "0" * 400


class TestModuloToken(unittest.TestCase):
    def test_percent_is_an_operator_token(self):
        self.assertIn(("operator", "%"), [(t["type"], t["lexeme"]) for t in _tokens("a % b")])

    def test_percent_tokenizes_without_spaces(self):
        self.assertEqual(
            [(t["type"], t["lexeme"]) for t in _tokens("7%3")],
            [("number", "7"), ("operator", "%"), ("number", "3")],
        )


class TestModuloValues(unittest.TestCase):
    def test_positive_remainder(self):
        self.assertEqual(_binding("7 % 3"), 1)

    def test_negative_dividend_keeps_its_sign(self):
        # Truncating, not floored: -7 % 3 is -1, never 2.
        self.assertEqual(_binding("-7 % 3"), -1)

    def test_negative_divisor_keeps_the_dividend_sign(self):
        # 7 % -3 is 1, never -2.
        self.assertEqual(_binding("7 % -3"), 1)

    def test_fractional_remainder(self):
        self.assertEqual(_binding("5.5 % 2"), 1.5)

    def test_multiplicative_precedence_binds_tighter_than_addition(self):
        self.assertEqual(_binding("1 + 7 % 3 * 2"), 3)

    def test_left_associative_chain(self):
        self.assertEqual(_binding("10 % 6 % 3"), 1)

    def test_mixed_with_real_division(self):
        self.assertEqual(_binding("7 % 3 / 2"), 0.5)

    def test_real_scalar_division_of_integers(self):
        self.assertEqual(_binding("1 / 4"), 0.25)

    def test_infinite_dividend_is_nan_like_js(self):
        # An overflowing digit run parses to Infinity, and JS `Infinity % 2` is
        # NaN; Python's fmod raises ValueError there, so the fold must not leak
        # it.
        self.assertTrue(math.isnan(_binding(OVERFLOWING_LITERAL + " % 2")))

    def test_all_results_are_floats(self):
        for expr in ("7 % 3", "-7 % 3", "7 % -3", "5.5 % 2", "1 / 4"):
            with self.subTest(expr=expr):
                self.assertIsInstance(_binding(expr), float)


class TestModuloByZeroIsDeferred(unittest.TestCase):
    def test_zero_divisor_parses_without_raising(self):
        # No ZeroDivisionError, and no NaN folded in its place.
        self.assertIsInstance(_binding("7 % 0"), dict)

    def test_deferred_node_shape(self):
        node = _binding("7 % 0")
        self.assertEqual(node["kind"], "binary")
        self.assertEqual(node["operator"], "%")
        self.assertEqual(node["left"], 7)
        self.assertEqual(node["right"], 0)

    def test_deferred_node_is_not_nan(self):
        node = _binding("7 % 0")
        self.assertFalse(isinstance(node, float) and math.isnan(node))

    def test_fmod_and_python_modulo_disagree_on_negatives(self):
        # Guards the oracle rule against a regression to Python's `%`.
        self.assertNotEqual(_binding("-7 % 3"), -7 % 3)

    def test_deferred_node_survives_surrounding_arithmetic(self):
        # Parsing must not raise `Expected number` around a deferred node.
        for expr, operator in (
            ("7 % 0 * 2", "*"),
            ("1 + 7 % 0", "+"),
            ("(7 % 0) * 2", "*"),
            ("7 % 0 % 2", "%"),
        ):
            with self.subTest(expr=expr):
                node = _binding(expr)
                self.assertEqual(node["kind"], "binary")
                self.assertEqual(node["operator"], operator)

    def test_deferred_node_survives_negation(self):
        node = _binding("-(7 % 0)")
        self.assertEqual(node["kind"], "unary")
        self.assertEqual(node["operator"], "-")
        self.assertEqual(node["argument"]["operator"], "%")

    def test_negated_deferred_node_survives_following_operators(self):
        # The deferral has to survive the unary wrapper: these must parse, not
        # raise `Expected number` at the operator that follows.
        for expr, operator in (
            ("-(7 % 0) * 2", "*"),
            ("-(7 % 0) + 1", "+"),
            ("1 + -(7 % 0)", "+"),
            ("-(7 % 0) % 2", "%"),
        ):
            with self.subTest(expr=expr):
                node = _binding(expr)
                self.assertEqual(node["kind"], "binary")
                self.assertEqual(node["operator"], operator)

    def test_doubly_negated_deferred_node_parses(self):
        node = _binding("-(-(7 % 0))")
        self.assertEqual(node["kind"], "unary")
        self.assertEqual(node["operator"], "-")
        self.assertEqual(node["argument"]["kind"], "unary")
        self.assertEqual(node["argument"]["argument"]["operator"], "%")

    def test_doubly_negated_deferred_node_survives_operator(self):
        node = _binding("-(-(7 % 0)) * 2")
        self.assertEqual(node["kind"], "binary")
        self.assertEqual(node["operator"], "*")


if __name__ == "__main__":
    unittest.main()
