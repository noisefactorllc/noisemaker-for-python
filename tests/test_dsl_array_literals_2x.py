"""Array literal edge cases in the 2.x DSL (``[]``, nesting, trailing commas).

Pins what this checkout ships, measured from ``tokenize_dsl``/``parse_dsl``/
``compile_dsl``:

* ``[]`` and ``[ ]`` parse to an empty list, ``[1]`` to a one-element list, and
  ``[1, 2, 3]`` to three elements, in written order;
* array elements are full value expressions, so ``[1 + 2, -3]`` parses to
  ``[3.0, -3.0]`` and every numeric element arrives as a float;
* nested literals nest freely: ``[[1, 2], [3, 4]]`` keeps two inner lists of
  two elements, and ragged depths (``[[1], [2, [3]]]``) are preserved as-is,
  with no flattening and no arity check at parse time;
* there is no trailing-comma tolerance: ``[1,]``, ``[1, 2, 3,]`` and the same
  shapes inside a call argument raise a located ``DslError``; so do a leading
  ``[,]`` and a doubled ``[1,,2]``. Each diagnostic points at the ``]`` or the
  stray ``,`` and carries ``code is None``;
* an unclosed literal (``[1, 2`` at EOF, before the next statement, or in a
  nested/argument position) raises ``DslError('Expected "]"')`` located at the
  token that ended the literal, and a stray ``]`` in value position raises
  ``DslError("Expected DSL value")`` at the bracket. Repeating either parse
  yields the same line, column and message.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import compile_dsl, parse_dsl
from noisemaker_cpu.dsl.error import DslError, format_diagnostic
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]


def _tokens(source):
    return [t for t in tokenize_dsl(source) if t["type"] != "eof"]


def _binding(expr):
    """Parse ``let a = <expr>`` and return the bound value."""
    source = "search synth\nlet a = %s\nrender(o0)\n" % expr
    return parse_dsl(source)["bindings"][0]["value"]


def _solid_color_arg(expr):
    """Parse ``solid(color: <expr>)`` and return the color argument value."""
    source = "search synth\nsolid(color: %s).write(o0)\nrender(o0)\n" % expr
    calls = parse_dsl(source)["chains"][0]["calls"]
    return [c for c in calls if c["name"] == "solid"][0]["args"][0]["value"]


def _raises(source):
    try:
        parse_dsl(source)
    except DslError as error:
        return error
    raise AssertionError("expected DslError from %r" % (source,))


class TestArrayLiteralValues(unittest.TestCase):
    def test_empty_array_literal(self):
        self.assertEqual(_binding("[]"), [])

    def test_empty_array_literal_with_whitespace(self):
        self.assertEqual(_binding("[ ]"), [])

    def test_single_element(self):
        self.assertEqual(_binding("[1]"), [1.0])

    def test_multi_element_keeps_written_order(self):
        self.assertEqual(_binding("[1, 2, 3]"), [1.0, 2.0, 3.0])
        self.assertEqual(_binding("[3, 1, 2]"), [3.0, 1.0, 2.0])

    def test_numeric_elements_are_floats(self):
        self.assertEqual([type(v) for v in _binding("[1, 2.5]")], [float, float])

    def test_elements_are_full_value_expressions(self):
        self.assertEqual(_binding("[1 + 2, -3]"), [3.0, -3.0])

    def test_nested_arrays(self):
        self.assertEqual(_binding("[[1, 2], [3, 4]]"), [[1.0, 2.0], [3.0, 4.0]])

    def test_ragged_nesting_is_preserved(self):
        self.assertEqual(_binding("[[1], [2, [3]]]"), [[1.0], [2.0, [3.0]]])

    def test_nested_empty_inner_arrays(self):
        self.assertEqual(_binding("[[], []]"), [[], []])

    def test_array_literal_as_call_argument(self):
        self.assertEqual(_solid_color_arg("[]"), [])
        self.assertEqual(_solid_color_arg("[[1, 2], [3, 4]]"), [[1.0, 2.0], [3.0, 4.0]])

    def test_array_literal_reaches_the_compiler(self):
        for expr in ("[]", "[1]", "[1, 2, 3]", "[[1, 2], [3, 4]]"):
            with self.subTest(expr=expr):
                plan = compile_dsl(
                    "search synth\nsolid(color: %s).write(o0)\nrender(o0)\n" % expr,
                    EFFECTS,
                )
                self.assertEqual(plan["search"], ["synth"])

    def test_brackets_tokenize_as_punctuation(self):
        brackets = [
            (t["type"], t["lexeme"]) for t in _tokens("let a = [1, [2]]\n") if t["lexeme"] in "[]"
        ]
        self.assertEqual(brackets, [("punctuation", "[")] * 2 + [("punctuation", "]")] * 2)


class TestArrayTrailingCommas(unittest.TestCase):
    def test_trailing_comma_after_single_element(self):
        error = _raises("search synth\nlet a = [1,]\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:12: Expected DSL value')
        self.assertEqual((error.line, error.column, error.code), (2, 12, None))

    def test_trailing_comma_after_multi_elements(self):
        error = _raises("search synth\nlet a = [1, 2, 3,]\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:18: Expected DSL value')
        self.assertEqual((error.line, error.column, error.code), (2, 18, None))

    def test_trailing_comma_in_nested_array(self):
        error = _raises("search synth\nlet a = [[1, 2,], [3]]\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:16: Expected DSL value')

    def test_trailing_comma_in_call_argument(self):
        error = _raises("search synth\nsolid(color: [1, 2,]).write(o0)\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:20: Expected DSL value')
        self.assertEqual(error.code, None)

    def test_empty_literal_with_only_a_comma(self):
        error = _raises("search synth\nlet a = [,]\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:10: Expected DSL value')

    def test_doubled_comma(self):
        error = _raises("search synth\nlet a = [1,,2]\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:12: Expected DSL value')


class TestUnclosedArrayLiteral(unittest.TestCase):
    def test_unclosed_at_end_of_file(self):
        error = _raises("search synth\nlet a = [1, 2")
        self.assertEqual(str(error), '<dsl>:2:14: Expected "]"')
        self.assertEqual((error.line, error.column, error.code), (2, 14, None))

    def test_unclosed_before_the_next_statement(self):
        source = "search synth\nlet a = [1, 2\nrender(o0)\n"
        error = _raises(source)
        self.assertEqual(str(error), '<dsl>:3:1: Expected "]"')
        self.assertEqual(format_diagnostic(source, error).splitlines()[-1], "^")

    def test_unclosed_outer_literal_after_a_closed_inner_one(self):
        error = _raises("search synth\nlet a = [[1, 2]\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:3:1: Expected "]"')

    def test_unclosed_inner_literal(self):
        error = _raises("search synth\nlet a = [1, [2, 3\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:3:1: Expected "]"')

    def test_unclosed_in_call_argument(self):
        error = _raises("search synth\nsolid(color: [1, 2).write(o0)\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:19: Expected "]"')

    def test_unclosed_diagnostic_is_deterministic(self):
        source = "search synth\nlet a = [1, 2\nrender(o0)\n"
        first, second = _raises(source), _raises(source)
        self.assertEqual(
            (first.line, first.column, str(first)), (second.line, second.column, str(second))
        )


class TestStrayClosingBracket(unittest.TestCase):
    def test_stray_closing_bracket_in_binding(self):
        error = _raises("search synth\nlet a = ]\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:9: Expected DSL value')
        self.assertEqual((error.line, error.column, error.code), (2, 9, None))

    def test_stray_closing_bracket_in_call_argument(self):
        error = _raises("search synth\nsolid(color: ]).write(o0)\nrender(o0)\n")
        self.assertEqual(str(error), '<dsl>:2:14: Expected DSL value')
        self.assertEqual(error.code, None)

    def test_stray_closing_bracket_as_a_statement(self):
        error = _raises("search synth\n]\n")
        self.assertEqual(str(error), '<dsl>:2:1: Expected effect or IO function name')

    def test_stray_diagnostic_is_deterministic(self):
        source = "search synth\nlet a = ]\nrender(o0)\n"
        first, second = _raises(source), _raises(source)
        self.assertEqual(
            (first.line, first.column, str(first)), (second.line, second.column, str(second))
        )


if __name__ == "__main__":
    unittest.main()
