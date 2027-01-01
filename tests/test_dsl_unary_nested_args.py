"""Unary minus/plus and nested call arguments in the 2.x DSL (stdlib unittest).

The tokenizer keeps a sign as its own operator token (never folded into the
numeric literal), including the sign attached to an exponent. The parser's
unary rule therefore has to consume every ``-``/``+`` before a literal, a
parenthesized group, ``Math.PI`` or a signed vector component, and a run of
signs that is not followed by a value must surface as a located DslError
rather than an uncaught Python error.

Verified against the runtime contracts this port already holds: signs stay
separate tokens (as noisemaker 2.x lexer.js emits them), unary binds tighter
than ``*``/``/``, and a dangling sign is a located error. A direct comparison
run against lexer.js/parser.js was not checked — the JavaScript tree is not in
this checkout.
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


def _offset(expression, prologue=""):
    """Compile `expression` as channel's ``offset`` and return its value."""
    source = (
        "search synth, filter\n"
        "%ssolid(color: #336699).channel(offset: %s).write(o0)\n"
        "render(o0)"
    ) % (prologue, expression)
    return compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]["offset"]


def _params(expression, prologue=""):
    source = (
        "search synth, filter\n"
        "%ssolid(color: #336699).channel(offset: %s).write(o0)\n"
        "render(o0)"
    ) % (prologue, expression)
    return compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]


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


class SignIsASeparateTokenTest(unittest.TestCase):
    def test_sign_stays_out_of_the_literal(self):
        self.assertEqual(_lexemes("-0.5"), ["-", "0.5"])
        self.assertEqual(_lexemes("+2.0"), ["+", "2.0"])
        self.assertEqual(_lexemes("--1"), ["-", "-", "1"])

    def test_exponent_keeps_its_own_sign(self):
        # The literal ends before the exponent, so the exponent's sign is an
        # operator token of its own, like the leading sign.
        self.assertEqual(_lexemes("-1e-3"), ["-", "1", "e", "-", "3"])
        self.assertEqual(_lexemes("1.e-3"), ["1", ".", "e", "-", "3"])


class UnaryOnLiteralsTest(unittest.TestCase):
    def test_minus_and_plus(self):
        self.assertEqual(_offset("-0.5"), -0.5)
        self.assertEqual(_offset("+2.0"), 2.0)
        self.assertEqual(_offset("-.5"), -0.5)
        self.assertEqual(_offset("+.5"), 0.5)

    def test_stacked_signs(self):
        self.assertEqual(_offset("--1"), 1.0)
        self.assertEqual(_offset("-+1"), -1.0)
        self.assertEqual(_offset("+-+-1"), 1.0)
        self.assertEqual(_offset("- - -1"), -1.0)

    def test_sign_survives_space_comment_and_newline(self):
        self.assertEqual(_offset("- 0.5"), -0.5)
        self.assertEqual(_offset("-/*c*/0.5"), -0.5)
        self.assertEqual(_offset("-\n 0.25"), -0.25)

    def test_negative_zero_and_exponent(self):
        self.assertEqual(math.copysign(1.0, _offset("-0")), -1.0)
        # Exponent spellings are not literals any more; the decimal-digit
        # form carries the same values (see the rejection tests below).
        self.assertEqual(_offset("-0.001"), -0.001)
        self.assertEqual(_offset("-1000.0"), -1000.0)
        self.assertEqual(_offset("-0.001*0.001"), -1e-06)

    def test_signed_constants_and_groups(self):
        self.assertEqual(_offset("-Math.PI"), -math.pi)
        self.assertEqual(_offset("+Math.PI"), math.pi)
        self.assertEqual(_offset("- Math.PI"), -math.pi)
        self.assertEqual(_offset("-(Math.PI)"), -math.pi)
        self.assertEqual(_offset("(((-0.5)))"), -0.5)
        self.assertEqual(_offset("-(-(-(-1)))"), 1.0)


class UnaryPrecedenceTest(unittest.TestCase):
    def test_sign_binds_tighter_than_binary_operators(self):
        self.assertEqual(_offset("-(2+3)*2"), -10.0)
        self.assertEqual(_offset("-2 * 3 + 1"), -5.0)
        self.assertEqual(_offset("2 * -3 + 1"), -5.0)
        self.assertEqual(_offset("-2 * -3"), 6.0)
        self.assertEqual(_offset("- -2 * 3"), 6.0)
        self.assertEqual(_offset("2 * -3 * -4"), 24.0)

    def test_left_associativity_is_unchanged_by_signs(self):
        self.assertEqual(_offset("2 - 3 - 4"), -5.0)
        self.assertEqual(_offset("8 / 4 / 2"), 1.0)
        self.assertEqual(_offset("10 - 2 * 3 - -4"), 8.0)
        self.assertEqual(_offset("1 - -1 - -1"), 3.0)
        self.assertEqual(_offset("-8 / -2 / -2"), -2.0)
        self.assertEqual(_offset("2 - - 3"), 5.0)

    def test_grouped_division_and_negation(self):
        self.assertEqual(_offset("-(6 / -3) * -1"), -2.0)
        self.assertEqual(_offset("6 / -3"), -2.0)
        self.assertEqual(_offset("-6 / 3"), -2.0)


class SignedVectorElementTest(unittest.TestCase):
    def test_components_without_spacing(self):
        self.assertEqual(_offset("vec2(-1,-0.5)"), [-1.0, -0.5])
        self.assertEqual(_offset("vec3(-1,+2,-3)"), [-1.0, 2.0, -3.0])
        self.assertEqual(_offset("vec2(.5, -.25)"), [0.5, -0.25])

    def test_stacked_and_spaced_components(self):
        self.assertEqual(_offset("vec2(--1, -+-2)"), [1.0, 2.0])
        self.assertEqual(_offset("vec2(-1, - 2)"), [-1.0, -2.0])
        self.assertEqual(_offset("vec2(-1,\n -2)"), [-1.0, -2.0])

    def test_components_may_be_constants_or_arithmetic(self):
        self.assertEqual(_offset("vec2(Math.PI, -Math.PI)"), [math.pi, -math.pi])
        self.assertEqual(_offset("vec3(-1,+2,-0.035)"), [-1.0, 2.0, -0.035])

    def test_signed_arrays_keep_grouping(self):
        self.assertEqual(_offset("[-1,-2]"), [-1.0, -2.0])
        self.assertEqual(_offset("[1, -2, --3]"), [1.0, -2.0, 3.0])
        self.assertEqual(_offset("[1 - -1, -(2) * 2]"), [2.0, -4.0])


class SignedCallArgumentTest(unittest.TestCase):
    def test_keyword_arguments_keep_their_sign(self):
        self.assertEqual(_params("-1, scale: -2"), {"offset": -1.0, "scale": -2.0})
        self.assertEqual(_params("-0.5"), {"offset": -0.5})
        self.assertEqual(_params("  - 0.5 "), {"offset": -0.5})

    def test_named_arguments_over_lines_with_trailing_comment(self):
        self.assertEqual(_params("1,\n scale: -1 /*spaced*/"), {"offset": 1.0, "scale": -1.0})

    def test_signed_constant_argument(self):
        self.assertEqual(_offset("-Math.PI"), -math.pi)
        self.assertEqual(_offset("(-Math.PI) * -2"), 2 * math.pi)

    def test_osc_keeps_signed_offset_and_speed(self):
        source = (
            "search synth, filter\n"
            "noise().threshold(level: osc(type: sine, min: 0, max: 1, offset: -0.25, speed: -2)).write(o0)\n"
            "render(o0)"
        )
        level = compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]["level"]
        self.assertEqual(level["type"], "Oscillator")
        self.assertEqual(level["offset"], -0.25)
        self.assertEqual(level["speed"], -2)

    def test_nested_osc_field_keeps_its_sign_and_binding(self):
        source = (
            "search synth, filter\n"
            "noise().threshold(level: osc(type: sine, min: 0, max: 1, "
            "offset: osc(type: sine, offset: -0.5))).write(o0)\n"
            "render(o0)"
        )
        level = compile_dsl(source, _effects())["chains"][0]["steps"][1]["params"]["level"]
        self.assertEqual(level["offset"]["type"], "Oscillator")
        self.assertEqual(level["offset"]["offset"], -0.5)
        self.assertEqual(level["offset"]["min"], 0.0)

    def test_nested_calls_keep_argument_grouping(self):
        self.assertEqual(_offset("vec2(-(1 - -1), -(2))"), [-2.0, -2.0])
        self.assertEqual(_offset("-(1 - -1)"), -2.0)
        self.assertEqual(_offset("(0.5)"), 0.5)
        self.assertEqual(_offset("-(0.5) * -(0.5)"), 0.25)
        self.assertEqual(_offset("-(Math.PI / 2)"), -math.pi / 2)

    def test_nested_vector_in_vector_keeps_grouping(self):
        self.assertEqual(_offset("vec2(vec2(-1, 2), --3)"), [[-1.0, 2.0], 3.0])
        self.assertEqual(_offset("vec2(1, vec2(-2, 3))"), [1.0, [-2.0, 3.0]])
        self.assertEqual(_offset("vec2(vec2(1, 2), 3)"), [[1.0, 2.0], 3.0])

    def test_group_after_sign_keeps_its_own_binding(self):
        self.assertEqual(_offset("-  (  -1 )"), 1.0)
        self.assertEqual(_offset("-(1)*(2)"), -2.0)
        self.assertEqual(_offset("-(2 + 3) * -(2)"), 10.0)

    def test_positional_argument_keeps_its_sign(self):
        self.assertEqual(_channel("vec2(-1,-2)"), {"channel": [-1.0, -2.0]})
        # A lone positional value binds to the first parameter, `channel`.
        self.assertEqual(
            _channel("osc(type: sine, offset: -0.25)")["channel"],
            {
                "type": "Oscillator",
                "oscType": 0,
                "min": 0,
                "max": 1,
                "speed": 1,
                "offset": -0.25,
                "seed": 1,
            },
        )

    def test_both_positional_and_named_params_keep_their_signs(self):
        self.assertEqual(
            _channel("offset: -0.5, scale: vec2(-1, -2)"),
            {"offset": -0.5, "scale": [-1.0, -2.0]},
        )

    def test_signed_let_binds_before_the_call(self):
        self.assertEqual(_params("v", prologue="let v = vec2(-1, -0.5)\n"), {"offset": [-1.0, -0.5]})
        self.assertEqual(_params("v", prologue="let v = -Math.PI\n"), {"offset": -math.pi})

    def test_effect_call_nested_in_vector_keeps_bindings(self):
        internal = _offset("vec2(osc(type: sine, offset: -0.25), -2)")
        self.assertEqual(internal[1], -2.0)
        self.assertEqual(internal[0]["type"], "Oscillator")
        self.assertEqual(internal[0]["offset"], -0.25)
        self.assertEqual(internal[0]["min"], 0)
        self.assertEqual(internal[0]["max"], 1)

    def test_negated_osc_call_is_a_located_error_not_a_crash(self):
        # A sign over a call node has no numeric value; the port reports it
        # instead of emitting the node, unlike a plain signed literal.
        with self.assertRaises(DslError):
            _offset("vec2(-osc(type: sine, offset: 1), 2)")


class DanglingSignIsADslErrorTest(unittest.TestCase):
    """A sign with no value after it must be a located DslError, never a crash."""

    MALFORMED = [
        "-",
        "+",
        "--",
        "-+",
        "-)",
        "(-)",
        "-()",
        "-(,1)",
        "-,-",
        "vec2(-)",
        "vec2(1,-)",
        "vec2(-,)",
        "vec3(-1, -, 2)",
        "[-]",
        "[-,1]",
        "1 +",
        "1 * -",
        "1 - -",
        "-vec2(1,2)",
        "-true",
        "-#fff",
        "-[1,2]",
        "-o0",
        "-read(o0)",
        "-1.2.3",
        "1e",
        "1e+",
    ]

    def test_every_dangling_sign_raises_dsl_error(self):
        for expression in self.MALFORMED:
            with self.subTest(expression=expression):
                with self.assertRaises(DslError):
                    _offset(expression)

    def test_diagnostics_are_located(self):
        for expression in ("-", "vec2(1,-)", "-(,1)"):
            with self.subTest(expression=expression):
                try:
                    _offset(expression)
                except DslError as error:
                    self.assertEqual(error.line, 2)
                    self.assertGreater(error.column, 1)
                    self.assertIn(":", str(error))
                else:
                    self.fail("expected DslError for %r" % (expression,))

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
