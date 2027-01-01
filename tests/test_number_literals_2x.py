"""Float, negative, and dotted literals in the 2.x DSL.

The 2.x number literal is a digit run plus at most one dot that has a digit
after it: no exponent and no trailing dot joins the lexeme.  So the tokenizer
must accept `.5`, `.25`, `007`, `00.5` and `3.14` as single number tokens with
the exact IEEE value, must split `1.`/`12.` at the dot, and must split an
exponent spelling such as `1e-3` into `1` + `e` + operator + `3`.  A dotted run
that reaches a value site (`1.2.3`, `1.e2`, `1e1`, `.5e+1`) is a located
DslError instead of a NaN, an Infinity, or a silently truncated number.

Decimal-digit spellings stand in for the removed exponent spellings wherever a
value, an overflow bound or a round trip is being checked.
"""

import math
import unittest

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl


def numbers(source):
    return [tok for tok in tokenize_dsl(source) if tok["type"] == "number"]


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def located(source):
    return [(tok["type"], tok["lexeme"], tok["line"], tok["column"])
            for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def arg_value(source):
    """Compile-time value of the first named argument of the first call."""
    return parse_dsl(source)["chains"][0]["calls"][0]["args"][0]["value"]


PROGRAM = "search synth\nsolid(width: {literal}).write(o0)\nrender(o0)"

# `1` followed by 400 zeros: the decimal spelling of the old `1e999` overflow
# probe, which no longer lexes as one literal.
OVERFLOW = "1" + "0" * 400


class DecimalLiteralTest(unittest.TestCase):
    def test_decimal_forms_are_one_literal(self):
        for literal, expected in (
            (".5", 0.5), (".25", 0.25), ("007", 7.0),
            ("00.5", 0.5), ("3.14", 3.14), ("0.001", 0.001),
        ):
            with self.subTest(literal=literal):
                tokens = numbers(literal)
                self.assertEqual(len(tokens), 1)
                self.assertEqual(tokens[0]["lexeme"], literal)
                self.assertEqual(tokens[0]["value"], expected)

    def test_long_decimal_fraction_keeps_its_value(self):
        tokens = numbers("0.0000000000000000000000001")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0]["value"], 1e-25)

    def test_token_keeps_true_offset(self):
        found = [(tok["lexeme"], tok["line"], tok["column"]) for tok in numbers("0.001 250.0")]
        self.assertEqual(found, [("0.001", 1, 1), ("250.0", 1, 7)])

    def test_negative_literal_is_unary_minus_plus_number(self):
        self.assertEqual(lexemes("-1.5"), [("operator", "-"), ("number", "1.5")])
        self.assertEqual(lexemes("-.25"), [("operator", "-"), ("number", ".25")])

    def test_negative_values_parse_to_the_expected_sign(self):
        ast = parse_dsl("search synth\nlet x = -0.001\nsolid(width: x).write(o0)\nrender(o0)")
        self.assertEqual(ast["bindings"][0]["value"], -0.001)
        self.assertEqual(arg_value(PROGRAM.format(literal="-250.0")), -250.0)

    def test_expression_mixes_decimal_terms(self):
        self.assertEqual(arg_value(PROGRAM.format(literal="250.0 - 0.001")), 249.999)

    def test_overflow_is_infinite_not_nan(self):
        # IEEE overflow, matching the JS engine's Number() semantics.
        ast = parse_dsl("search synth\nlet x = %s\nrender(o0)" % OVERFLOW)
        value = ast["bindings"][0]["value"]
        self.assertTrue(math.isinf(value))
        self.assertFalse(math.isnan(value))


class ExponentAndTrailingDotSplitTest(unittest.TestCase):
    """An exponent or a trailing dot is never absorbed into the lexeme."""

    def test_exponent_is_an_identifier_suffix(self):
        self.assertEqual(located("1e5"), [
            ("number", "1", 1, 1), ("identifier", "e5", 1, 2)])
        self.assertEqual(located("1E3"), [
            ("number", "1", 1, 1), ("identifier", "E3", 1, 2)])

    def test_signed_exponent_splits_into_four_tokens(self):
        self.assertEqual(located("1E-3"), [
            ("number", "1", 1, 1), ("identifier", "E", 1, 2),
            ("operator", "-", 1, 3), ("number", "3", 1, 4)])
        self.assertEqual(located(".5e+1"), [
            ("number", ".5", 1, 1), ("identifier", "e", 1, 3),
            ("operator", "+", 1, 4), ("number", "1", 1, 5)])

    def test_truncated_exponent_is_an_identifier_suffix(self):
        self.assertEqual(located("1e"), [("number", "1", 1, 1), ("identifier", "e", 1, 2)])

    def test_trailing_dot_is_punctuation(self):
        self.assertEqual(located("5."), [("number", "5", 1, 1), ("punctuation", ".", 1, 2)])
        self.assertEqual(numbers("5.")[0]["value"], 5.0)

    def test_trailing_dot_before_exponent(self):
        self.assertEqual(located("5.e2"), [
            ("number", "5", 1, 1), ("punctuation", ".", 1, 2), ("identifier", "e2", 1, 3)])


class SplitLiteralRejectionTest(unittest.TestCase):
    """A split exponent/dotted run at a value site is a located error."""

    def assertRejected(self, literal, column):
        source = PROGRAM.format(literal=literal)
        with self.assertRaises(DslError) as caught:
            parse_dsl(source)
        error = caught.exception
        self.assertIsNone(error.code)
        self.assertEqual(error.source_name, "<dsl>")
        self.assertEqual((error.line, error.column), (2, column), str(error))
        self.assertIn('Expected ")"', str(error))

    def test_trailing_dot_argument_is_rejected(self):
        self.assertRejected("1.", 15)

    def test_trailing_dot_exponent_argument_is_rejected(self):
        self.assertRejected("1.e2", 15)

    def test_exponent_argument_is_rejected(self):
        self.assertRejected("1e1", 15)

    def test_signed_exponent_argument_is_rejected(self):
        self.assertRejected(".5e+1", 16)

    def test_rejection_keeps_its_location_on_a_later_line(self):
        source = "search synth\nsolid(\n    width: 1e1).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            parse_dsl(source)
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 13))

    def test_no_bare_exception_escapes(self):
        for literal in ("1.", "1.e2", "1e1", ".5e+1", "1e", "0x10", "1_000"):
            with self.subTest(literal=literal):
                with self.assertRaises(DslError) as caught:
                    parse_dsl(PROGRAM.format(literal=literal))
                self.assertNotIsInstance(caught.exception, ValueError)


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
        # `1e-3.5` is now `1` `e` `-` `3.5`; the exponent spelling stops the
        # literal at `1`, so the value site fails on the identifier `e`.
        with self.assertRaises(DslError) as caught:
            parse_dsl(PROGRAM.format(literal="1e-3.5"))
        error = caught.exception
        self.assertEqual((error.line, error.column), (2, 15), str(error))
        self.assertIn('Expected ")"', str(error))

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
