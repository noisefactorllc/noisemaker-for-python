"""Float, negative, and scientific-notation literals in the 2.x DSL.

The tokenizer must accept `1e-3`, `2.5e+2`, `.5`, and `5.` as single number
tokens with the exact IEEE value, and must reject malformed spellings such as
`1e`, `1e+`, `1.2.3`, and `1e-3.5` with a located DslError instead of a NaN,
an Infinity, or a silent split into two literals.
"""

import math
import unittest

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl


def numbers(source):
    return [tok for tok in tokenize_dsl(source) if tok["type"] == "number"]


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def arg_value(source):
    """Compile-time value of the first named argument of the first call."""
    return parse_dsl(source)["chains"][0]["calls"][0]["args"][0]["value"]


PROGRAM = "search synth\nsolid(width: {literal}).write(o0)\nrender(o0)"


class ScientificNotationTest(unittest.TestCase):
    def test_lowercase_exponent_with_signs(self):
        for literal, expected in (
            ("1e-3", 0.001),
            ("2.5e+2", 250.0),
            ("1e3", 1000.0),
            ("6.022e23", 6.022e23),
        ):
            with self.subTest(literal=literal):
                tokens = numbers(literal)
                self.assertEqual(len(tokens), 1)
                self.assertEqual(tokens[0]["lexeme"], literal)
                self.assertEqual(tokens[0]["value"], expected)

    def test_uppercase_exponent(self):
        tokens = numbers("1E3")
        self.assertEqual([tok["lexeme"] for tok in tokens], ["1E3"])
        self.assertEqual(tokens[0]["value"], 1000.0)

    def test_fractional_forms(self):
        for literal, expected in ((".5", 0.5), ("5.", 5.0), ("0.25", 0.25)):
            with self.subTest(literal=literal):
                tokens = numbers(literal)
                self.assertEqual(len(tokens), 1)
                self.assertEqual(tokens[0]["value"], expected)

    def test_token_keeps_true_offset(self):
        located = [(tok["lexeme"], tok["line"], tok["column"]) for tok in numbers("1e-3 2.5e+2")]
        self.assertEqual(located, [("1e-3", 1, 1), ("2.5e+2", 1, 6)])

    def test_negative_literal_is_unary_minus_plus_number(self):
        self.assertEqual(lexemes("-1.5"), [("operator", "-"), ("number", "1.5")])
        self.assertEqual(lexemes("-1e-3"), [("operator", "-"), ("number", "1e-3")])

    def test_negative_values_parse_to_the_expected_sign(self):
        ast = parse_dsl("search synth\nlet x = -1e-3\nsolid(width: x).write(o0)\nrender(o0)")
        self.assertEqual(ast["bindings"][0]["value"], -0.001)
        self.assertEqual(arg_value(PROGRAM.format(literal="-2.5e+2")), -250.0)

    def test_expression_mixes_scientific_terms(self):
        self.assertEqual(arg_value(PROGRAM.format(literal="2.5e+2 - 1e-3")), 249.999)

    def test_exponent_overflow_is_infinite_not_nan(self):
        # IEEE overflow, matching the JS engine's Number() semantics.
        token = numbers("1e999")[0]
        self.assertTrue(math.isinf(token["value"]))
        self.assertFalse(math.isnan(token["value"]))


class MalformedExponentTest(unittest.TestCase):
    def test_truncated_exponent_is_rejected(self):
        for literal in ("1e", "1e+", "1e-", "2.5E"):
            with self.subTest(literal=literal):
                with self.assertRaises(DslError) as caught:
                    tokenize_dsl(literal)
                self.assertIn("Invalid numeric literal", str(caught.exception))

    def test_truncated_exponent_points_at_the_literal(self):
        source = "search synth\nsolid(width: 1e).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            parse_dsl(source)
        error = caught.exception
        self.assertEqual(error.source_name, "<dsl>")
        self.assertEqual((error.line, error.column), (2, 14))
        self.assertIn('Invalid numeric literal "1e"', str(error))

    def test_malformed_literal_on_a_later_line_keeps_its_location(self):
        source = "search synth\nsolid(\n    width: 1e+).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            parse_dsl(source)
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 12))


class DoubleDecimalTest(unittest.TestCase):
    """`1.2.3` must be one malformed literal, not two adjacent numbers.

    The tokenizer splits `1.0.353` on purpose so the `shaders` pragma can
    reassemble a version triple, so the rejection has to happen where a value
    is consumed.
    """

    def test_argument_rejects_double_decimal(self):
        with self.assertRaises(DslError) as caught:
            parse_dsl(PROGRAM.format(literal="1.2.3"))
        error = caught.exception
        self.assertIn("Invalid numeric literal \"1.2.3\"", str(error))
        self.assertEqual((error.line, error.column), (2, 14))

    def test_binding_rejects_double_decimal(self):
        with self.assertRaises(DslError) as caught:
            parse_dsl("search synth\nlet x = 1.2.3\nsolid(width: x).write(o0)\nrender(o0)")
        self.assertIn("Invalid numeric literal \"1.2.3\"", str(caught.exception))
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 9))

    def test_array_element_rejects_double_decimal(self):
        with self.assertRaises(DslError) as caught:
            parse_dsl(PROGRAM.format(literal="[1.2.3]"))
        self.assertIn("Invalid numeric literal \"1.2.3\"", str(caught.exception))

    def test_exponent_followed_by_decimal_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            parse_dsl(PROGRAM.format(literal="1e-3.5"))
        self.assertIn("Invalid numeric literal \"1e-3.5\"", str(caught.exception))

    def test_three_part_decimal_is_not_silently_truncated(self):
        with self.assertRaises(DslError):
            arg_value(PROGRAM.format(literal="1.2.3"))

    def test_space_separated_numbers_are_still_two_tokens(self):
        self.assertEqual(
            lexemes("1.2 .3"),
            [("number", "1.2"), ("number", ".3")],
        )


class ShadersVersionRegressionTest(unittest.TestCase):
    def test_reassembled_version_triple_still_parses(self):
        ast = parse_dsl("search synth\nshaders 1.0.353\nsolid().write(o0)\nrender(o0)")
        self.assertEqual(ast["shaders"]["version"], "1.0.353")
        self.assertEqual(ast["shaders"]["precision"], "patch")

    def test_two_part_version_still_parses(self):
        ast = parse_dsl("search synth\nshaders 1.0\nsolid().write(o0)\nrender(o0)")
        self.assertEqual(ast["shaders"]["version"], "1.0")
        self.assertEqual(ast["shaders"]["precision"], "minor")


if __name__ == "__main__":
    unittest.main()
