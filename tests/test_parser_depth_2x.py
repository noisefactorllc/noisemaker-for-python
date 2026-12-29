"""Parser nesting-depth guard for the 2.x DSL.

The value grammar is recursive-descent: parenthesised groups, bracketed array
literals and chained unary operators each recurse, so a program could drive the
interpreter into an uncaught ``RecursionError`` instead of a located DSL syntax
error. This locks in the canonical 2.x budget of 512 nesting levels, measured
from ``parse_dsl``:

* 64 and 512 nested parens/brackets/unary signs parse cleanly.
* 513 or more report ``DslError`` at line 2 with the nesting message, never a
  ``RecursionError`` -- and the caller's recursion limit is left untouched.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import sys
import unittest

from noisemaker_cpu.dsl import parse_dsl
from noisemaker_cpu.dsl.error import DslError

_HEADER = "search synth\n"
_LIMIT = 512


def _program(expression):
    return _HEADER + "let v = " + expression + "\n"


def _value(expression):
    return parse_dsl(_program(expression))["bindings"][0]["value"]


def _nesting_error(expression):
    try:
        parse_dsl(_program(expression))
    except DslError as error:
        return error
    except RecursionError:  # pragma: no cover - the regression this guards
        raise AssertionError("deep nesting raised RecursionError instead of DslError")
    raise AssertionError("expected DslError from a %d-deep expression" % len(expression))


class TestWithinBudget(unittest.TestCase):
    def test_sixty_four_nested_parens_parse(self):
        self.assertEqual(_value("(" * 64 + "1.5" + ")" * 64), 1.5)

    def test_sixty_four_nested_brackets_parse(self):
        value = _value("[" * 64 + "1" + "]" * 64)
        depth = 0
        while isinstance(value, list):
            depth += 1
            value = value[0]
        self.assertEqual((depth, value), (64, 1.0))

    def test_sixty_four_chained_unary_parse(self):
        self.assertEqual(_value("-" * 64 + "1"), 1.0)

    def test_budget_boundary_parses(self):
        self.assertEqual(_value("(" * _LIMIT + "1" + ")" * _LIMIT), 1.0)
        self.assertEqual(_value("-" * _LIMIT + "1"), 1.0)
        value = _value("[" * _LIMIT + "1" + "]" * _LIMIT)
        for _ in range(_LIMIT):
            self.assertIsInstance(value, list)
            value = value[0]
        self.assertEqual(value, 1.0)


class TestOverBudget(unittest.TestCase):
    def assert_located(self, expression):
        error = _nesting_error(expression)
        self.assertIs(type(error), DslError)
        self.assertEqual((error.line, error.column), (2, 522))
        self.assertEqual(
            str(error),
            "<dsl>:2:522: Expression nesting exceeds the maximum depth of %d" % _LIMIT,
        )

    def test_excessive_parens(self):
        for depth in (513, 1329):
            with self.subTest(depth=depth):
                self.assert_located("(" * depth + "1" + ")" * depth)

    def test_excessive_brackets(self):
        for depth in (513, 1329):
            with self.subTest(depth=depth):
                self.assert_located("[" * depth + "1" + "]" * depth)

    def test_excessive_chained_unary(self):
        for sign in ("-", "+"):
            for depth in (513, 1329):
                with self.subTest(sign=sign, depth=depth):
                    self.assert_located(sign * depth + "1")

    def test_excessive_mixed_unary_and_parens(self):
        # An unterminated run: the unary operator plus 512 parens already sits
        # one level past the budget, so the rejection is the nesting error
        # rather than the missing `)`.
        self.assert_located("-" + "(" * _LIMIT + "1")

    def test_caller_recursion_limit_is_restored(self):
        before = sys.getrecursionlimit()
        self.assert_located("(" * 1329 + "1" + ")" * 1329)
        self.assertEqual(sys.getrecursionlimit(), before)
        # A low caller limit still parses within the budget and is restored.
        sys.setrecursionlimit(1000)
        try:
            parse_dsl(_program("(" * _LIMIT + "1" + ")" * _LIMIT))
            _nesting_error("(" * 513 + "1" + ")" * 513)
            self.assertEqual(sys.getrecursionlimit(), 1000)
        finally:
            sys.setrecursionlimit(before)


class TestEnclosingCallCounts(unittest.TestCase):
    """`noise(EXPR)` must draw on the same budget as groups/arrays/unary.

    With ``let a = noise(EXPR)`` on line 2, 511 levels parse and 512 raise the
    nesting error at the token just past the 512th opener (column 527). Nested
    calls themselves also count, so a call tower rejects instead of reaching an
    uncaught RecursionError.
    """

    def _call_program(self, expression):
        return "search synth\nlet a = noise(" + expression + ")\nrender(o0)\n"

    def test_enclosing_call_measures_nested_values(self):
        shapes = {
            "parens": ("(", ")"),
            "arrays": ("[", "]"),
            "unary": ("-", ""),
        }
        for name, (opener, closer) in shapes.items():
            with self.subTest(shape=name):
                inner = opener * 511 + "1" + closer * 511
                self.assertIsNotNone(parse_dsl(self._call_program(inner)))

                deep = opener * 512 + "1" + closer * 512
                try:
                    parse_dsl(self._call_program(deep))
                except DslError as error:
                    self.assertEqual((error.line, error.column), (2, 527))
                    self.assertEqual(
                        str(error),
                        "<dsl>:2:527: Expression nesting exceeds the maximum depth of %d" % _LIMIT,
                    )
                except RecursionError:  # pragma: no cover
                    raise AssertionError("enclosing call nesting raised RecursionError")
                else:
                    raise AssertionError("expected DslError from a nested %s value" % name)

    def test_nested_calls_are_bounded(self):
        tower = "noise(" * _LIMIT + "1" + ")" * _LIMIT
        try:
            parse_dsl(self._call_program(tower))
        except DslError as error:
            self.assertEqual((error.line, error.column), (2, 3087))
        except RecursionError:  # pragma: no cover
            raise AssertionError("nested calls raised RecursionError instead of DslError")
        else:
            raise AssertionError("expected DslError from %d nested calls" % _LIMIT)

    def test_flat_calls_do_not_accumulate_depth(self):
        source = "search synth\nnoise()" + ".blur(radius: 1.0)" * 513 + "\nrender(o0)\n"
        chain = parse_dsl(source)["chains"][0]
        self.assertEqual(len(chain["calls"]), 514)


if __name__ == "__main__":
    unittest.main()
