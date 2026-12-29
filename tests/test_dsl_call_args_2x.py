"""Effect-call argument lists in the 2.x DSL: trailing commas, duplicate
keywords, inline block comments, and unclosed ``(`` diagnostics.

The canonical 2.x contract (``noisemaker-2.x shaders/src/lang/parser.js``):

* a trailing comma ends an argument list in both spellings —
  ``noise(scaleX: 2, octaves: 3,)`` and ``noise(2, 3,)``;
* a repeated keyword in one call is last-wins at compile time, with a single
  parameter entry and no diagnostic;
* ``/* ... */`` comments around ``:``, ``,``, values and ``)`` are skipped
  without changing the parsed arguments;
* an unclosed ``(`` rejects with ``Expect ')'`` at the next token or EOF.

Measured from ``parse_dsl``/``compile_dsl`` in this checkout. This port raises
parser-level errors with ``code is None``; the ``P001`` label belongs to the JS
reference engine and appears nowhere in this checkout, so the assertions pin
line, column and message and only require that ``code`` stay stable across
repeated parses.

The JS reference is not vendored here, so parity against it was not executed.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl  # noqa: E402
from noisemaker_cpu.renderer import _meta  # noqa: E402


def _program(body):
    return f"search synth\n{body}\nrender(o0)"


def _first_call(body):
    return parse_dsl(_program(body))["chains"][0]["calls"][0]


def _first_step(body):
    return compile_dsl(_program(body), _meta()["effects"])["chains"][0]["steps"][0]


def _without_locations(node):
    if isinstance(node, dict):
        return {key: _without_locations(value) for key, value in node.items() if key != "loc"}
    if isinstance(node, list):
        return [_without_locations(value) for value in node]
    return node


def _rejection(source):
    with unittest.TestCase().assertRaises(DslError) as caught:
        parse_dsl(source)
    return caught.exception


class TrailingCommaTest(unittest.TestCase):
    def test_named_argument_list_accepts_a_trailing_comma(self):
        call = _first_call("noise(scaleX: 2, octaves: 3,).write(o0)")
        self.assertEqual(call["argMode"], "named")
        self.assertEqual([(arg["name"], arg["value"]) for arg in call["args"]],
                         [("scaleX", 2.0), ("octaves", 3.0)])

    def test_positional_argument_list_accepts_a_trailing_comma(self):
        call = _first_call("noise(2, 3,).write(o0)")
        self.assertEqual(call["argMode"], "positional")
        self.assertEqual([arg["value"] for arg in call["args"]], [2.0, 3.0])
        self.assertEqual([arg["name"] for arg in call["args"]], [None, None])

    def test_trailing_comma_does_not_change_the_tree(self):
        self.assertEqual(
            _without_locations(_first_call("noise(scaleX: 2, octaves: 3,).write(o0)")),
            _without_locations(_first_call("noise(scaleX: 2, octaves: 3).write(o0)")),
        )
        self.assertEqual(
            _without_locations(_first_call("noise(2, 3,).write(o0)")),
            _without_locations(_first_call("noise(2, 3).write(o0)")),
        )

    def test_trailing_comma_may_sit_before_a_continuation_row(self):
        call = _first_call("noise(scaleX: 2, octaves: 3,\n      ).write(o0)")
        self.assertEqual(call["argMode"], "named")
        self.assertEqual([arg["name"] for arg in call["args"]], ["scaleX", "octaves"])

    def test_trailing_comma_before_a_comment_and_paren(self):
        call = _first_call("noise(scaleX: 2, octaves: 3, /*c*/).write(o0)")
        self.assertEqual([arg["value"] for arg in call["args"]], [2.0, 3.0])

    def test_single_argument_with_a_trailing_comma(self):
        call = _first_call("noise(scaleX: 2,).write(o0)")
        self.assertEqual([(arg["name"], arg["value"]) for arg in call["args"]], [("scaleX", 2.0)])
        self.assertEqual(call["argMode"], "named")

    def test_doubled_comma_is_still_rejected(self):
        error = _rejection(_program("noise(2,,).write(o0)"))
        self.assertEqual(str(error), "<dsl>:2:9: Expected DSL value")


class DuplicateKeywordTest(unittest.TestCase):
    def test_last_value_wins_at_compile_time(self):
        step = _first_step("noise(scaleX: 2, scaleX: 5).write(o0)")
        self.assertEqual(step["params"], {"scaleX": 5.0})

    def test_last_value_wins_with_a_trailing_comma(self):
        step = _first_step("noise(scaleX: 2, scaleX: 5,).write(o0)")
        self.assertEqual(step["params"], {"scaleX": 5.0})

    def test_no_diagnostic_is_emitted_for_the_duplicate(self):
        plan = compile_dsl(_program("noise(scaleX: 2, scaleX: 5).write(o0)"), _meta()["effects"])
        self.assertEqual([d for d in plan["diagnostics"] if d["code"] == "S010"], [])

    def test_parse_keeps_both_entries_for_the_compiler(self):
        call = _first_call("noise(scaleX: 2, scaleX: 5).write(o0)")
        self.assertEqual([(arg["name"], arg["value"]) for arg in call["args"]],
                         [("scaleX", 2.0), ("scaleX", 5.0)])
        self.assertEqual([arg["loc"]["column"] for arg in call["args"]], [15, 26])


class InlineCommentTest(unittest.TestCase):
    def test_comments_around_colon_comma_values_and_paren(self):
        commented = _first_call(
            "noise(/*a*/scaleX/*b*/:/*c*/2/*d*/,/*e*/octaves:/*f*/3/*g*/)/*h*/.write(o0)"
        )
        plain = _first_call("noise(scaleX: 2, octaves: 3).write(o0)")
        self.assertEqual(_without_locations(commented), _without_locations(plain))
        self.assertEqual([(arg["name"], arg["value"]) for arg in commented["args"]],
                         [("scaleX", 2.0), ("octaves", 3.0)])

    def test_commented_positional_arguments(self):
        commented = _first_call("noise(/*x*/2/*y*/,/*z*/3/*w*/,/*v*/)/*u*/.write(o0)")
        self.assertEqual([arg["value"] for arg in commented["args"]], [2.0, 3.0])
        self.assertEqual(commented["argMode"], "positional")

    def test_comment_between_dot_and_effect_name(self):
        self.assertEqual(
            _without_locations(_first_call("noise(scaleX: 2)./*c*/write(o0)")),
            _without_locations(_first_call("noise(scaleX: 2).write(o0)")),
        )

    def test_comment_inside_a_value_expression(self):
        call = _first_call("noise(scaleX: 1/*a*/+/*b*/2).write(o0)")
        self.assertEqual(call["args"][0]["value"], 3.0)


class UnclosedParenTest(unittest.TestCase):
    def test_eof_after_named_value(self):
        error = _rejection("search synth\nnoise(scaleX: 2")
        self.assertEqual(str(error), '<dsl>:2:16: Expected ")"')
        self.assertEqual((error.line, error.column), (2, 16))

    def test_next_token_is_the_offending_one(self):
        error = _rejection("search synth\nnoise(scaleX: 2\nrender(o0)")
        self.assertEqual(str(error), '<dsl>:3:1: Expected ")"')
        self.assertEqual((error.line, error.column), (3, 1))

    def test_eof_after_trailing_comma(self):
        error = _rejection("search synth\nnoise(2, 3,")
        self.assertEqual(str(error), '<dsl>:2:12: Expected ")"')

    def test_trailing_comma_then_comment_then_eof(self):
        error = _rejection("search synth\nnoise(scaleX: 2, /*c*/")
        self.assertEqual(str(error), '<dsl>:2:23: Expected ")"')

    def test_code_is_none_and_stable(self):
        first = _rejection("search synth\nnoise(scaleX: 2")
        second = _rejection("search synth\nnoise(scaleX: 2")
        self.assertIsNone(first.code)
        self.assertEqual((first.line, first.column, str(first)),
                         (second.line, second.column, str(second)))


class CollectionTest(unittest.TestCase):
    """Every TestCase in this module must actually be discovered and run."""

    def test_all_tests_are_collected(self):
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(sys.modules[__name__])
        expected = sum(
            1
            for name, obj in vars(sys.modules[__name__]).items()
            if isinstance(obj, type)
            and issubclass(obj, unittest.TestCase)
            and obj is not unittest.TestCase
            and name.endswith("Test")
            for attr in dir(obj)
            if attr.startswith("test_") and callable(getattr(obj, attr))
        )
        self.assertGreaterEqual(expected, 19)
        self.assertEqual(suite.countTestCases(), expected)


if __name__ == "__main__":
    unittest.main()
