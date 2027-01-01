"""Hex color and vec2/vec3/vec4 literal edge cases in the 2.x DSL.

Pins what this checkout ships (measured from ``tokenize_dsl``/``parse_dsl``/
``compile_dsl``, no fixtures):

* ``#RGB``, ``#RRGGBB`` and ``#RRGGBBAA`` tokenize as one ``color`` token in
  either hex case, with the leading ``#`` as the token location;
* every other ``#...`` shape (``#``, ``#1``, ``#12``, ``#1234``, ``#12345``,
  ``#1234567``, ``#123456789``, ``#1234567890``, ``#ggg``, ``#12g``,
  ``#12345g``) raises the canonical unexpected-character diagnostic
  ``DslError('Unexpected character "#"', location)`` whose line/column is the
  ``#`` and whose ``code`` is ``None``;
* ``vec2``/``vec3``/``vec4`` keep their written values verbatim (no 8-bit or
  float32 truncation at parse time), and malformed literals (trailing comma,
  doubled comma, bare ``-``, missing ``)``, space-separated, adjacent calls)
  fail with a located ``DslError``.

Vector arity is not checked at parse time: ``vec2(1)`` / ``vec4(1,2,3,4,5)``
parse into ``width`` plus the exact ``values`` list. That is asserted as-is,
not as an error, because the parser here has no arity contract to keep.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import math
import unittest

from noisemaker_cpu.dsl import compile_dsl, parse_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl
from noisemaker_cpu.renderer import _meta

COLOR_MSG = 'Unexpected character "#"'
EFFECTS = _meta()["effects"]


def _tokens(source):
    return [t for t in tokenize_dsl(source) if t["type"] != "eof"]


def _color_arg(hex_text):
    """Parse ``solid(color: <hex_text>)`` and return the color argument."""
    source = "search synth\nsolid(color: %s).write(o0)\nrender(o0)\n" % hex_text
    calls = parse_dsl(source)["chains"][0]["calls"]
    return [c for c in calls if c["name"] == "solid"][0]["args"][0]


def _binding(expr):
    source = "search synth\nlet c = %s\nrender(o0)\n" % expr
    return parse_dsl(source)["bindings"][0]["value"]


def _raises(source):
    try:
        parse_dsl(source)
    except DslError as error:
        return error
    raise AssertionError("expected DslError from %r" % (source,))


class HexColorLiteralTest(unittest.TestCase):
    def test_valid_lengths_tokenize_as_one_color_token(self):
        for text in ("#abc", "#ABC", "#a1b2c3", "#A1B2C3", "#11223344", "#aAbBcCdD"):
            with self.subTest(color=text):
                tokens = _tokens("x = %s" % text)
                self.assertEqual([t["type"] for t in tokens], ["identifier", "punctuation", "color"])
                self.assertEqual(tokens[-1]["lexeme"], text)
                # Location is the '#' itself.
                self.assertEqual((tokens[-1]["line"], tokens[-1]["column"]), (1, 5))

    def test_valid_colors_parse_into_unit_range_components(self):
        self.assertEqual(_color_arg("#fff")["value"], [1.0, 1.0, 1.0])
        self.assertEqual(_color_arg("#000")["value"], [0.0, 0.0, 0.0])
        for text, expected in (
            ("#A1B2C3", [161 / 255.0, 178 / 255.0, 195 / 255.0]),
            ("#a1b2c3", [161 / 255.0, 178 / 255.0, 195 / 255.0]),
            ("#ff000080", [1.0, 0.0, 0.0, 128 / 255.0]),
            ("#FF000080", [1.0, 0.0, 0.0, 128 / 255.0]),
        ):
            with self.subTest(color=text):
                self.assertEqual(_color_arg(text)["value"], expected)

    def test_hex_case_does_not_change_the_value(self):
        for lower, upper in (("#abc", "#ABC"), ("#12ab34", "#12AB34"), ("#12345678", "#12345678")):
            with self.subTest(lower=lower):
                self.assertEqual(_color_arg(lower)["value"], _color_arg(upper)["value"])

    def test_malformed_lengths_and_non_hex_raise_located_error(self):
        for text in (
            "#", "#1", "#12", "#1234", "#12345", "#1234567", "#123456789",
            "#1234567890", "#ggg", "#12g", "#12345g",
        ):
            with self.subTest(color=text):
                error = _raises("x = %s" % text)
                self.assertEqual(str(error), "<dsl>:1:5: " + COLOR_MSG)
                self.assertEqual((error.line, error.column), (1, 5))
                self.assertEqual(error.code, None)

    def test_malformed_color_location_survives_indentation_and_later_lines(self):
        source = "search synth\n\tsolid(color: #ggg).write(o0)\nrender(o0)\n"
        error = _raises(source)
        self.assertEqual((error.line, error.column), (2, 15))
        self.assertEqual(str(error), "<dsl>:2:15: " + COLOR_MSG)
        self.assertTrue(str(error).endswith(COLOR_MSG))

        trailing = _raises("search synth\nsolid(color: #fff).write(o0)\nrender(o0)\nsolid(color: #12345)")
        self.assertEqual((trailing.line, trailing.column), (4, 14))
        self.assertEqual(trailing.code, None)

    def test_color_token_carries_index_and_source_name(self):
        tokens = _tokens("solid(color:#ABCDEF12)")
        color = [t for t in tokens if t["type"] == "color"][0]
        self.assertEqual((color["lexeme"], color["line"], color["column"], color["index"]), ("#ABCDEF12", 1, 13, 12))
        self.assertEqual(color["sourceName"], "<dsl>")
        named = [t for t in tokenize_dsl("#fff", {"sourceName": "prog.dsl"}) if t["type"] == "color"][0]
        self.assertEqual(named["sourceName"], "prog.dsl")

    def test_trailing_identifier_character_invalidates_the_color(self):
        # `#abcg` is not a color token plus an identifier: the hex run stops
        # against `g`, so the whole literal is the unexpected-character error
        # at the '#' (canonical 2.x), never a silent split.
        with self.assertRaises(DslError) as caught:
            tokenize_dsl("#abcg")
        self.assertEqual(str(caught.exception), "<dsl>:1:1: " + COLOR_MSG)
        error = _raises("solid(color: #abcdefg).write(o0)")
        self.assertEqual((error.line, error.column), (1, 14))
        self.assertEqual(str(error), "<dsl>:1:14: " + COLOR_MSG)

    def test_compile_accepts_hex_colors(self):
        source = "search synth\nsolid(color: #ff000080).write(o0)\nrender(o0)\n"
        plan = compile_dsl(source, EFFECTS)
        self.assertEqual(plan["diagnostics"], [])
        self.assertEqual(
            plan["chains"][0]["steps"][0]["params"]["color"],
            [1.0, 0.0, 0.0, 128 / 255.0],
        )


class VectorLiteralTest(unittest.TestCase):
    def test_values_are_kept_verbatim(self):
        # 0.1 as an 8-bit color would be 26/255 == 0.1019607843; keep the double.
        value = _binding("vec3(0.1, 0.25, 0.75)")
        self.assertEqual((value["kind"], value["width"]), ("vector", 3))
        self.assertEqual(value["values"], [0.1, 0.25, 0.75])
        self.assertNotEqual(value["values"][0], 26 / 255.0)

        wide = _binding("vec2(1.2345678901234567, -3.25)")
        self.assertEqual(wide["values"], [1.2345678901234567, -3.25])

        four = _binding("vec4(0.1, 0.2, 0.3, 0.4)")
        self.assertEqual((four["width"], four["values"]), (4, [0.1, 0.2, 0.3, 0.4]))

    def test_components_may_be_arithmetic_and_keep_expression_results(self):
        value = _binding("vec3(1 + 2 * 3, (4 - 1) / 2, 1 / 3)")
        self.assertEqual(value["values"][:2], [7.0, 1.5])
        self.assertEqual(value["values"][2], 1 / 3)

    def test_arity_is_not_enforced_by_the_parser(self):
        # No arity contract exists at parse time; the written list is kept as-is.
        self.assertEqual(_binding("vec2(1)")["values"], [1.0])
        self.assertEqual(_binding("vec2()")["values"], [])
        self.assertEqual(_binding("vec4(1, 2, 3, 4, 5)")["values"], [1.0, 2.0, 3.0, 4.0, 5.0])

    def test_extreme_and_signed_zero_components_survive(self):
        # Exponent spellings are not literals; each is respelled as the decimal
        # digit run that float() reads back bit-exactly (1e-300 and 1e-7).
        tiny = "0." + "0" * 299 + "1"
        self.assertEqual(float(tiny), 1e-300)
        value = _binding(f"vec2({tiny}, -0.0)")
        self.assertEqual(value["values"][0], 1e-300)
        self.assertNotEqual(value["values"][0], 0.0)
        self.assertTrue(math.copysign(1.0, value["values"][1]) < 0)
        # A long mantissa keeps every bit the lexer read (float() round-trip).
        long_value = _binding("vec3(123456789.123456789, 2.718281828459045, 0.0000001)")
        self.assertEqual(long_value["values"], [123456789.123456789, 2.718281828459045, 1e-07])

    def test_values_are_distinct_from_8_bit_quantization(self):
        value = _binding("vec4(1 / 255, 2 / 255, 3 / 255, 254 / 255)")
        for got, integral in zip(value["values"], (1, 2, 3, 254)):
            self.assertEqual(got, integral / 255)
            self.assertNotEqual(got, round(integral))

    def test_malformed_vector_literals_raise_located_error(self):
        cases = (
            ("vec2(1,)", 2, 21, 'Expected DSL value'),
            ("vec4(1,,2)", 2, 21, 'Expected DSL value'),
            ("vec2(-)", 2, 20, 'Expected DSL value'),
            ("vec2(1, 2", 2, 24, 'Expected ")"'),
            ("vec3(1 2 3)", 2, 21, 'Expected ")"'),
            ("vec2(1)(2)", 2, 21, 'Expected ")"'),
            ("vec2(1.2.3, 4)", 2, 19, 'Invalid numeric literal "1.2.3"'),
        )
        for expr, line, column, message in cases:
            with self.subTest(expr=expr):
                error = _raises("search synth\nsolid(color: %s).write(o0)" % expr)
                self.assertEqual((error.line, error.column), (line, column), str(error))
                self.assertIn(message, str(error))

    def test_wrong_arity_reaches_the_compiler_as_a_diagnostic(self):
        # Arity is a parameter-shape concern: compile keeps going but reports S002
        # and substitutes the parameter default instead of binding a bad vector.
        source = "search synth\nremap(zone0_bounds: vec4(0, 0, 1, 1, 2)).write(o0)\nrender(o0)\n"
        plan = compile_dsl(source, EFFECTS)
        self.assertEqual([d.get("code") for d in plan["diagnostics"]], ["S002"])
        self.assertNotEqual(plan["chains"][0]["steps"][0]["params"]["zone0_bounds"], [0, 0, 1, 1, 2])

        ok_source = "search synth\nremap(zone0_bounds: vec4(0, 0, 1, 1)).write(o0)\nrender(o0)\n"
        ok_plan = compile_dsl(ok_source, EFFECTS)
        self.assertEqual(ok_plan["diagnostics"], [])
        self.assertEqual(ok_plan["chains"][0]["steps"][0]["params"]["zone0_bounds"], [0, 0, 1, 1])

    def test_vector_colors_compile_without_quantization(self):
        source = "search synth\nsolid(color: vec3(0.1, 0.25, 0.75)).write(o0)\nrender(o0)\n"
        plan = compile_dsl(source, EFFECTS)
        self.assertEqual(plan["diagnostics"], [])
        color = plan["chains"][0]["steps"][0]["params"]["color"]
        self.assertEqual([float(v) for v in color], [0.1, 0.25, 0.75])
        self.assertNotEqual(float(color[0]), 26 / 255.0)


if __name__ == "__main__":
    unittest.main()
