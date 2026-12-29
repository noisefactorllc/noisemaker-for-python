"""Malformed effect-call argument lists in the 2.x DSL (stdlib unittest).

Every case here must be a located ``DslError`` -- never a hang, an escaping
``IndexError``/``AttributeError``, and never a silently shorter argument list.

Spec baseline, measured in this checkout and pinned by
``tests/test_dsl_call_args_2x.py``: one trailing comma before ``)`` is legal in
both spellings, ``noise(scale: 1,)`` and ``noise(1,)``. An *empty* slot is not
legal, so the following are rejected at the empty slot's token:

* ``noise(scale:)``, ``noise(scale:, octaves: 2)`` -- ``Expected DSL value`` at
  the token that should have opened the value (``)``, ``,``, EOF, or the next
  argument's name);
* ``noise(,)``, ``noise(1,,2)``, ``noise(2,,)``, ``noise(1, ,2)`` -- the same
  message at the stray ``,``;
* ``noise(scale: 1,,)``, ``noise(scale: 1,, octaves: 2)`` -- the same message at
  the stray ``,`` instead of ``Cannot mix positional and named arguments``. A
  comma never starts an argument, so reporting the empty slot as an argument
  mode conflict pointed at the wrong token.

Trailing commas inside an array literal (``[1, 2,]``) stay legal and are
covered by ``tests/test_dsl_array_literals_2x.py``; the vector constructor form
``vec2(1,)`` is an argument list and is rejected like the others.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import signal
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl  # noqa: E402

_DSL = "<dsl>"
_VALUE = "Expected DSL value"


def program(call):
    return f"search synth\n{call}.write(o0)\nrender(o0)"


def first_call(source):
    return parse_dsl(source)["chains"][0]["calls"][0]


def rejection(source):
    with unittest.TestCase().assertRaises(DslError) as caught:
        parse_dsl(source)
    return caught.exception


class MissingValueAfterColonTest(unittest.TestCase):
    def test_dangling_colon_before_closing_paren(self):
        for call, column in (("noise(scale:)", 13), ("noise(scale: )", 14)):
            with self.subTest(call=call):
                error = rejection(program(call))
                self.assertEqual(str(error), f"{_DSL}:2:{column}: Expected DSL value")
                self.assertEqual((error.line, error.column), (2, column))

    def test_dangling_colon_before_comma(self):
        for call, column in (("noise(scale:, octaves: 2)", 13), ("noise(scale: , octaves: 2)", 14)):
            with self.subTest(call=call):
                error = rejection(program(call))
                self.assertEqual(str(error), f"{_DSL}:2:{column}: Expected DSL value")

    def test_dangling_colon_on_the_last_argument(self):
        error = rejection(program("noise(octaves: 2, scale:)"))
        self.assertEqual(str(error), "<dsl>:2:25: Expected DSL value")

    def test_dangling_colon_at_eof_is_not_an_index_error(self):
        error = rejection("search synth\nnoise(scale:")
        self.assertEqual(str(error), "<dsl>:2:13: Expected DSL value")

    def test_dangling_colon_before_comment_and_paren(self):
        error = rejection(program("noise(scale:/*c*/)"))
        self.assertEqual(str(error), "<dsl>:2:18: Expected DSL value")

    def test_dangling_colon_across_a_line_break(self):
        error = rejection(program("noise(scale:\n  )"))
        self.assertEqual((error.line, error.column), (3, 3))
        self.assertEqual(str(error), "<dsl>:3:3: Expected DSL value")


class EmptyAndDoubledCommaTest(unittest.TestCase):
    def test_leading_comma(self):
        error = rejection(program("noise(,)"))
        self.assertEqual(str(error), "<dsl>:2:7: Expected DSL value")
        self.assertEqual((error.line, error.column), (2, 7))

    def test_leading_comma_before_a_value(self):
        error = rejection(program("noise(, 1)"))
        self.assertEqual(str(error), "<dsl>:2:7: Expected DSL value")

    def test_leading_comma_on_a_continuation_row(self):
        error = rejection(program("noise(\n  , 1)"))
        self.assertEqual((error.line, error.column), (3, 3))
        self.assertEqual(str(error), "<dsl>:3:3: Expected DSL value")

    def test_double_comma(self):
        for call, column in (
            ("noise(1,,2)", 9),
            ("noise(1,, 2)", 9),
            ("noise(1, ,2)", 10),
            ("noise(1, , 2)", 10),
        ):
            with self.subTest(call=call):
                error = rejection(program(call))
                self.assertEqual(str(error), f"{_DSL}:2:{column}: Expected DSL value")

    def test_double_comma_points_at_the_second_comma(self):
        error = rejection(program("noise(1,,2)"))
        self.assertEqual((error.line, error.column), (2, 9))

    def test_trailing_double_comma(self):
        error = rejection(program("noise(2,,)"))
        self.assertEqual(str(error), "<dsl>:2:9: Expected DSL value")

    def test_double_comma_after_a_named_argument(self):
        for call, column in (
            ("noise(scale: 1,,)", 16),
            ("noise(scale: 1,, octaves: 2)", 16),
            ("noise(x: 1,,)", 12),
        ):
            with self.subTest(call=call):
                error = rejection(program(call))
                self.assertEqual((error.line, error.column), (2, column))
                self.assertEqual(str(error), f"{_DSL}:2:{column}: {_VALUE}")

    def test_double_comma_after_a_named_argument_is_not_a_mode_conflict(self):
        for call in ("noise(scale: 1,,)", "noise(scale: 1,, octaves: 2)"):
            with self.subTest(call=call):
                message = str(rejection(program(call)))
                self.assertNotIn("Cannot mix positional and named arguments", message)


class TrailingCommaTest(unittest.TestCase):
    def test_named_argument_trailing_comma_is_accepted(self):
        call = first_call(program("noise(scale: 1,)"))
        self.assertEqual(call["argMode"], "named")
        self.assertEqual([(arg["name"], arg["value"]) for arg in call["args"]], [("scale", 1.0)])

    def test_two_named_arguments_with_a_trailing_comma(self):
        call = first_call(program("noise(scale: 1, octaves: 2,)"))
        self.assertEqual([arg["name"] for arg in call["args"]], ["scale", "octaves"])
        self.assertEqual([arg["value"] for arg in call["args"]], [1.0, 2.0])

    def test_positional_argument_trailing_comma_is_accepted(self):
        call = first_call(program("noise(1,)"))
        self.assertEqual(call["argMode"], "positional")
        self.assertEqual([(arg["name"], arg["value"]) for arg in call["args"]], [(None, 1.0)])

    def test_trailing_comma_before_comment_or_line_break(self):
        for call in ("noise(scale: 1, /*c*/)", "noise(scale: 1,\n  )"):
            with self.subTest(call=call):
                self.assertEqual([arg["value"] for arg in first_call(program(call))["args"]], [1.0])

    def test_trailing_comma_then_eof_reports_the_unclosed_paren(self):
        error = rejection("search synth\nnoise(1, 2,")
        self.assertEqual(str(error), '<dsl>:2:12: Expected ")"')

    def test_array_literal_trailing_comma_stays_legal(self):
        call = first_call(program("noise([1, 2,])"))
        self.assertEqual(call["args"][0]["value"], [1.0, 2.0])

    def test_vector_constructor_trailing_comma_is_an_empty_slot(self):
        error = rejection(program("noise(v: vec2(1,))"))
        self.assertEqual(str(error), "<dsl>:2:17: Expected DSL value")


class ErrorContractTest(unittest.TestCase):
    MALFORMED = (
        "noise(scale:)",
        "noise(scale:, octaves: 2)",
        "noise(,)",
        "noise(1,,2)",
        "noise(scale: 1,,)",
        "noise(2,,)",
        "noise(1, ,2)",
    )

    def test_every_case_raises_a_located_dsl_error(self):
        for call in self.MALFORMED:
            with self.subTest(call=call):
                error = rejection(program(call))
                self.assertNotIsInstance(error, (IndexError, AttributeError))
                self.assertIsNone(error.code)
                self.assertEqual(error.source_name, "<dsl>")
                self.assertEqual(error.line, 2)
                self.assertGreaterEqual(error.column, 7)
                self.assertTrue(str(error).startswith("<dsl>:2:"))

    def test_malformed_list_never_parses_to_a_shorter_argument_list(self):
        for call in self.MALFORMED:
            with self.subTest(call=call):
                with self.assertRaises(DslError):
                    first_call(program(call))

    def test_parse_is_bounded_and_does_not_hang(self):
        def run():
            for call in self.MALFORMED + ("noise(scale: 1,)", "noise(1,)"):
                try:
                    parse_dsl(program(call))
                except DslError:
                    pass

        if not hasattr(signal, "SIGALRM"):  # pragma: no cover - non-POSIX hosts
            run()
            return

        def expire(signum, frame):  # pragma: no cover - only on a hang
            raise AssertionError("parser hung on a malformed argument list")

        previous = signal.signal(signal.SIGALRM, expire)
        signal.alarm(10)
        try:
            run()
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)

    def test_well_formed_lists_still_parse(self):
        self.assertEqual(first_call(program("noise()"))["args"], [])
        self.assertEqual(first_call(program("noise()"))["argMode"], None)
        self.assertEqual(
            [(arg["name"], arg["value"]) for arg in first_call(program("noise(scale: 1)"))["args"]],
            [("scale", 1.0)],
        )
        self.assertEqual(
            [(arg["name"], arg["value"]) for arg in first_call(program("noise(1, 2)"))["args"]],
            [(None, 1.0), (None, 2.0)],
        )
        self.assertEqual(
            [(arg["name"], arg["value"]) for arg in first_call(program("noise(scale: (1 + 2))"))["args"]],
            [("scale", 3.0)],
        )

    def test_unrelated_mix_error_is_still_reported(self):
        for call in ("noise(4, scale: 2)", "noise(scale: 1, 2)"):
            with self.subTest(call=call):
                self.assertIn("Cannot mix positional and named arguments", str(rejection(program(call))))


class CollectionTest(unittest.TestCase):
    """Every TestCase in this module must actually be discovered and run."""

    def test_all_tests_are_collected(self):
        module = sys.modules[__name__]
        expected = sum(
            1
            for name, obj in vars(module).items()
            if isinstance(obj, type)
            and issubclass(obj, unittest.TestCase)
            and obj is not unittest.TestCase
            and name.endswith("Test")
            for attr in dir(obj)
            if attr.startswith("test_") and callable(getattr(obj, attr))
        )
        suite = unittest.TestLoader().loadTestsFromModule(module)
        self.assertGreaterEqual(expected, 22)
        self.assertEqual(suite.countTestCases(), expected)


if __name__ == "__main__":
    unittest.main()
