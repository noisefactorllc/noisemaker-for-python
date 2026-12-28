"""Nested delimiters and unmatched-delimiter diagnostics in the 2.x DSL.

Measured from ``parse_dsl`` in this checkout:

* ``(``..``)``, ``[``..``]`` and call arguments recurse through the value
  grammar, so parenthesised groups, calls inside arguments and nested array
  literals parse without truncation and keep their inner values intact.
* An unclosed ``(`` is closed by the enclosing call's ``)``, so the rejection
  surfaces one token later as ``Expected ")"`` at the token standing where the
  missing paren should have been.
* An unclosed ``[`` reports ``Expected "]"`` at the token that ended the
  literal.
* A stray ``)`` in value position ends the argument list, so the chain tries to
  read the next effect name and reports ``Expected effect or IO function name``
  at that ``)``.
* ``{`` has no object-literal production in this parser, so it is rejected
  immediately at the brace with ``Expected DSL value``; the unmatched ``}`` that
  the card associates with it is never reached.

Diagnostic codes: this port raises parser-level errors with ``code is None``;
the ``P001``/``P002`` labels belong to the JS reference engine and appear
nowhere in this checkout (only ``P011``/``P012``/``P014`` directive codes and
``S00x`` compiler codes exist). The tests below therefore pin line, column and
message — which are observable here — and only require that ``code`` be stable
across repeated parses, so a future code assignment does not contradict them.

The JS reference (``shaders/src/lang/parser.js``) is not part of this
checkout, so parity with it was not executed.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import parse_dsl
from noisemaker_cpu.dsl.error import DslError, format_diagnostic

_HEADER = "search synth\n"
_FOOTER = "render(o0)\n"


def _program(body):
    return _HEADER + body + "\n" + _FOOTER


def _raises(source):
    try:
        parse_dsl(source)
    except DslError as error:
        return error
    raise AssertionError("expected DslError from %r" % (source,))


def _first_noise_args(source):
    calls = parse_dsl(source)["chains"][0]["calls"]
    return [c for c in calls if c["name"] == "noise"][0]["args"]


class TestCleanlyNested(unittest.TestCase):
    def test_deeply_nested_parenthesised_expression(self):
        source = _program("noise(scale: (((((1 + 2)))) )).write(o0)")
        args = _first_noise_args(source)
        self.assertEqual([(a["name"], a["value"]) for a in args], [("scale", 3.0)])

    def test_deeper_nesting_still_parses(self):
        depth = 100
        expression = "(" * depth + "1 + 2" + ")" * depth
        source = _program("noise(scale: %s).write(o0)" % expression)
        self.assertEqual(_first_noise_args(source)[0]["value"], 3.0)

    def test_nested_calls_in_arguments(self):
        source = _program(
            "blend(a: noise(octaves: 2), b: solid(color: vec4(0.1, 0.2, 0.3, 1.0))).write(o0)"
        )
        calls = parse_dsl(source)["chains"][0]["calls"]
        blend = [c for c in calls if c["name"] == "blend"][0]
        a, b = blend["args"]
        self.assertEqual(a["name"], "a")
        self.assertEqual(a["value"]["calls"][0]["args"][0]["value"], 2.0)
        self.assertEqual(b["name"], "b")
        color = b["value"]["calls"][0]["args"][0]["value"]
        self.assertEqual((color["kind"], color["width"]), ("vector", 4))
        self.assertEqual(color["values"], [0.1, 0.2, 0.3, 1.0])

    def test_nested_array_literals(self):
        source = _program("noise(points: [[1, 2], [3, [4, 5]]]).write(o0)")
        args = _first_noise_args(source)
        self.assertEqual(args[0]["name"], "points")
        self.assertEqual(args[0]["value"], [[1.0, 2.0], [3.0, [4.0, 5.0]]])

    def test_clean_parse_yields_one_chain(self):
        for source in (
            _program("noise(scale: (((((1 + 2)))) )).write(o0)"),
            _program("noise(points: [[1, 2], [3, [4, 5]]]).write(o0)"),
        ):
            with self.subTest(source=source):
                self.assertEqual(len(parse_dsl(source)["chains"]), 1)


class TestUnmatchedDelimiters(unittest.TestCase):
    def test_unclosed_grouped_paren(self):
        source = _program("noise(scale: (1 + 2).write(o0))")
        error = _raises(source)
        self.assertEqual((error.line, error.column), (2, 21))
        self.assertEqual(str(error), '<dsl>:2:21: Expected ")"')
        self.assertEqual(format_diagnostic(source, error).splitlines()[-1], " " * 20 + "^")

    def test_extra_closing_paren(self):
        source = _program("noise(scale: 1)).write(o0)")
        error = _raises(source)
        self.assertEqual((error.line, error.column), (2, 16))
        self.assertEqual(str(error), "<dsl>:2:16: Expected effect or IO function name")

    def test_unclosed_array_bracket(self):
        source = _program("noise(color: [1, 2).write(o0)")
        error = _raises(source)
        self.assertEqual((error.line, error.column), (2, 19))
        self.assertEqual(str(error), '<dsl>:2:19: Expected "]"')

    def test_unclosed_object_brace(self):
        # No object-literal production: the brace itself is the error site, so
        # the diagnostic lands on `{` rather than on the unmatched `)`.
        source = _program("noise(cfg: { a: 1 ).write(o0)")
        error = _raises(source)
        self.assertEqual((error.line, error.column), (2, 12))
        self.assertEqual(str(error), "<dsl>:2:12: Expected DSL value")

    def test_rejections_are_stable_across_parses(self):
        for source in (
            _program("noise(scale: (1 + 2).write(o0))"),
            _program("noise(scale: 1)).write(o0)"),
            _program("noise(color: [1, 2).write(o0)"),
            _program("noise(cfg: { a: 1 ).write(o0)"),
        ):
            with self.subTest(source=source):
                first, second = _raises(source), _raises(source)
                self.assertEqual(
                    (first.line, first.column, str(first), first.code),
                    (second.line, second.column, str(second), second.code),
                )


if __name__ == "__main__":
    unittest.main()
