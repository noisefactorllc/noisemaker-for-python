"""Numeric literal diagnostics for the 2.x DSL lexer/parser.

Pins the numeric half of the 2.x tokenizer contract in
``src/noisemaker_cpu/dsl/tokenizer.py`` (port of noisemaker-for-cpu
``src/dsl/tokenize.js``, which is not vendored in this checkout):

* integers, decimals and scientific notation lex as one ``number`` token whose
  lexeme is the source text, whose value is the IEEE double, and whose
  line/column is the first character of the literal;
* a trailing dot (``5.``) is absorbed into the number, the ``.`` of a chained
  call (``().out``) is a separate punctuation token, and a leading ``-`` stays
  an ``operator`` token;
* a broken exponent is a located ``DslError`` (``code`` is ``None``, the class
  is a ``SyntaxError``) pointing at the literal, never a bare ``ValueError``
  and never a hang;
* :data:`_DIGIT` is ASCII-only, so non-ASCII digits are unexpected characters
  rather than number digits (the JS ``/[0-9]/`` behaviour), and an Arabic
  digit cannot extend an exponent;
* ``1.2.3`` is split by the lexer into ``1.2`` + ``.3`` -- the parser
  reassembles and rejects the whole run at a value site;
* ``12abc`` lexes as ``12`` then ``abc`` and the parser stops deterministically.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import itertools
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl
from noisemaker_cpu.dsl.error import format_diagnostic

VALID = "search dsl\nnoise()\nrender(o0)"


def tokens(source):
    return [tok for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokens(source)]


class ValidNumberTest(unittest.TestCase):
    def assertNumber(self, source, lexeme, value, column=1):
        found = tokens(source)
        self.assertEqual(len(found), 1, found)
        token = found[0]
        self.assertEqual((token["type"], token["lexeme"]), ("number", lexeme))
        self.assertEqual(token["value"], value)
        self.assertEqual((token["line"], token["column"]), (1, column))

    def test_integers_and_decimals(self):
        for source, lexeme, value in (
                ("0", "0", 0.0), ("12", "12", 12.0), ("00012", "00012", 12.0),
                ("0.5", "0.5", 0.5), (".5", ".5", 0.5), ("5.0", "5.0", 5.0)):
            with self.subTest(source=source):
                self.assertNumber(source, lexeme, value)

    def test_scientific_notation(self):
        for source, lexeme, value in (
                ("1e5", "1e5", 100000.0), ("1E-3", "1E-3", 0.001),
                ("2.5e+2", "2.5e+2", 250.0), (".5e2", ".5e2", 50.0),
                ("1e+5", "1e+5", 100000.0)):
            with self.subTest(source=source):
                self.assertNumber(source, lexeme, value)

    def test_lexeme_is_the_exact_source_text(self):
        for source in ("1e5", "2.5e+2", ".5e2", "1E-3"):
            with self.subTest(source=source):
                self.assertEqual(tokens(source)[0]["lexeme"], source)

    def test_multiline_column_of_literal(self):
        source = "search dsl\n  let a = -1.5e-2"
        located = [(tok["lexeme"], tok["line"], tok["column"]) for tok in tokens(source)]
        self.assertIn(("1.5e-2", 2, 12), located)
        self.assertIn(("-", 2, 11), located)

    def test_scientific_literals_inside_arguments(self):
        self.assertEqual(
            [(tok["lexeme"], tok["value"]) for tok in tokens("noise(1e5, .5e2, 1E-3)") if tok["type"] == "number"],
            [("1e5", 100000.0), (".5e2", 50.0), ("1E-3", 0.001)])

    def test_parser_accepts_scientific_values(self):
        self.assertEqual(parse_dsl("search dsl\nlet a = 1e5")["bindings"][0]["value"], 100000.0)
        self.assertEqual(parse_dsl("search dsl\nlet a = .5e2")["bindings"][0]["value"], 50.0)
        self.assertEqual(parse_dsl("search dsl\nlet a = 1.5e2")["bindings"][0]["value"], 150.0)
        self.assertEqual(parse_dsl("search dsl\nlet a = -2.5e-1")["bindings"][0]["value"], -0.25)
        self.assertEqual(parse_dsl("search dsl\nlet a = 1e-3-2")["bindings"][0]["value"], -1.999)


class BoundaryTest(unittest.TestCase):
    def test_trailing_dot_belongs_to_the_number(self):
        self.assertEqual(lexemes("5."), [("number", "5.")])
        self.assertEqual(tokens("5.")[0]["value"], 5.0)
        self.assertEqual(parse_dsl("search dsl\nlet a = 1.")["bindings"][0]["value"], 1.0)

    def test_chained_call_dot_is_punctuation(self):
        self.assertEqual(lexemes("noise().out(o0)"), [
            ("identifier", "noise"), ("punctuation", "("), ("punctuation", ")"),
            ("punctuation", "."), ("identifier", "out"), ("punctuation", "("),
            ("surface", "o0"), ("punctuation", ")")])
        located = [tok["column"] for tok in tokens("noise().out(o0)")]
        self.assertEqual(located, [1, 6, 7, 8, 9, 12, 13, 15])
        self.assertEqual(parse_dsl("search dsl\nnoise().out(o0)")["chains"][0]["calls"][1]["name"], "out")

    def test_dot_after_grouped_literal_is_punctuation(self):
        self.assertEqual(lexemes("(5).out(o0)"), [
            ("punctuation", "("), ("number", "5"), ("punctuation", ")"),
            ("punctuation", "."), ("identifier", "out"), ("punctuation", "("),
            ("surface", "o0"), ("punctuation", ")")])
        self.assertEqual([tok["type"] for tok in tokens("noise(5.).out(o0)") if tok["lexeme"] == "."],
                         ["punctuation"])

    def test_dot_after_exponent_starts_a_new_number(self):
        self.assertEqual(lexemes("1e5.3"), [("number", "1e5"), ("number", ".3")])

    def test_negative_number_is_operator_plus_number(self):
        self.assertEqual(lexemes("-1"), [("operator", "-"), ("number", "1")])
        self.assertEqual(lexemes("-1.5e-2"), [("operator", "-"), ("number", "1.5e-2")])
        self.assertEqual([tok["column"] for tok in tokens("-1.5e-2")], [1, 2])

    def test_negative_expression_does_not_corrupt_adjacent_tokens(self):
        self.assertEqual(lexemes("a -1"), [("identifier", "a"), ("operator", "-"), ("number", "1")])
        self.assertEqual(lexemes("1e-3-2"), [("number", "1e-3"), ("operator", "-"), ("number", "2")])
        self.assertEqual(lexemes("- 1e5"), [("operator", "-"), ("number", "1e5")])

    def test_valid_program_still_parses(self):
        self.assertEqual(parse_dsl(VALID)["render"]["name"], "o0")

    def test_trailing_dot_before_exponent_stays_one_number(self):
        self.assertEqual(lexemes("5.e2"), [("number", "5.e2")])
        self.assertEqual(tokens("5.e2")[0]["value"], 500.0)
        self.assertEqual(parse_dsl("search dsl\nlet a = 5.e2")["bindings"][0]["value"], 500.0)

    def test_dot_after_exponent_literal_is_punctuation(self):
        # `1e5.` ends the number at the exponent; the dot is not absorbed.
        self.assertEqual(lexemes("1e5."), [("number", "1e5"), ("punctuation", ".")])
        self.assertEqual([(t["line"], t["column"]) for t in tokens("1e5.")], [(1, 1), (1, 4)])

    def test_chained_call_after_grouped_trailing_dot_literal(self):
        located = [(tok["type"], tok["lexeme"], tok["column"]) for tok in tokens("noise(1.).out(o0)")]
        self.assertEqual(located, [
            ("identifier", "noise", 1), ("punctuation", "(", 6), ("number", "1.", 7),
            ("punctuation", ")", 9), ("punctuation", ".", 10), ("identifier", "out", 11),
            ("punctuation", "(", 14), ("surface", "o0", 15), ("punctuation", ")", 17)])
        self.assertEqual(parse_dsl("search dsl\nnoise(1.).out(o0)")["chains"][0]["calls"][1]["name"], "out")


class MalformedExponentTest(unittest.TestCase):
    def assertInvalid(self, source, lexeme, line=1, column=1):
        for entry in (tokenize_dsl, parse_dsl):
            with self.subTest(entry=entry.__name__, source=source):
                with self.assertRaises(DslError) as ctx:
                    entry(source)
                error = ctx.exception
                self.assertIsInstance(error, SyntaxError)
                self.assertIsNone(error.code)
                self.assertEqual((error.line, error.column), (line, column))
                self.assertIn(f'Invalid numeric literal "{lexeme}"', str(error))

    def test_truncated_exponents(self):
        self.assertInvalid("1e", "1e")
        self.assertInvalid("1e+", "1e+")
        self.assertInvalid("1E-", "1E-")
        self.assertInvalid("1.0e", "1.0e")

    def test_exponent_split_by_space(self):
        self.assertInvalid("1e 5", "1e")

    def test_exponent_doubled(self):
        self.assertInvalid("1ee", "1e")

    def test_location_points_at_literal_not_eof(self):
        source = "search dsl\nnoise()\nlet a = 1E-"
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        self.assertEqual((ctx.exception.line, ctx.exception.column), (3, 9))
        self.assertEqual(str(ctx.exception), '<dsl>:3:9: Invalid numeric literal "1E-"')

    def test_caret_line_aligns_under_literal(self):
        source = "search dsl\n  let a = 1e"
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        rows = format_diagnostic(source, ctx.exception).splitlines()
        self.assertEqual(rows[0], '<dsl>:2:11: Invalid numeric literal "1e"')
        self.assertEqual(rows[1], "  let a = 1e")
        self.assertEqual(rows[2], " " * 10 + "^")

    def test_no_valueerror_escapes_and_no_hang(self):
        for source in ("1e", "1e+", "1E-", "1ee", "1e 5"):
            with self.subTest(source=source):
                for _ in range(3):
                    with self.assertRaises(DslError) as ctx:
                        tokenize_dsl(source)
                    self.assertNotIsInstance(ctx.exception, ValueError)


class MalformedMultiDotTest(unittest.TestCase):
    def test_lexer_splits_the_dotted_run(self):
        self.assertEqual(lexemes("1.2.3"), [("number", "1.2"), ("number", ".3")])
        self.assertEqual([tok["column"] for tok in tokens("1.2.3")[1:]], [4])
        self.assertEqual(lexemes("1..2"), [("number", "1."), ("number", ".2")])

    def test_parser_reassembles_and_rejects_at_value_site(self):
        for source, line, column, lexeme in (
                ("search dsl\nlet a = 1.2.3", 2, 9, "1.2.3"),
                ("search dsl\nnoise(1.2.3)", 2, 7, "1.2.3"),
                ("search dsl\nshaders(1.2.3)", 2, 9, "1.2.3"),
                ("search dsl\nlet a = 1e5.3", 2, 9, "1e5.3")):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    parse_dsl(source)
                error = ctx.exception
                self.assertEqual((error.line, error.column), (line, column))
                self.assertIn(f'Invalid numeric literal "{lexeme}"', str(error))
                self.assertIsNone(error.code)

    def test_dotted_run_is_deterministic(self):
        seen = []
        for _ in range(3):
            with self.assertRaises(DslError) as ctx:
                parse_dsl("search dsl\nlet a = 1.2.3")
            seen.append((str(ctx.exception), ctx.exception.line, ctx.exception.column))
        self.assertEqual(seen, [seen[0]] * 3)

    def test_split_token_alone_is_not_an_error_in_the_lexer(self):
        self.assertEqual([tok["value"] for tok in tokens("1.2.3")], [1.2, 0.3])

    def test_double_dot_run_rejected_at_argument_site(self):
        for source, column in (("search dsl\nnoise(1..2)", 7),
                               ("search dsl\nlet a = 1..2", 9),
                               ("search dsl\nlet a = 1.5.2", 9)):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    parse_dsl(source)
                error = ctx.exception
                self.assertEqual((error.line, error.column), (2, column))
                self.assertIn("Invalid numeric literal", str(error))
                self.assertIsNone(error.code)


class IdentifierGluedNumberTest(unittest.TestCase):
    def test_lexer_splits_number_then_identifier(self):
        self.assertEqual(lexemes("12abc"), [("number", "12"), ("identifier", "abc")])
        self.assertEqual([(tok["line"], tok["column"]) for tok in tokens("12abc")], [(1, 1), (1, 3)])

    def test_parser_fails_deterministically_without_hang(self):
        for source, line, column, message in (
                ("search dsl\n12abc", 2, 1, "Expected effect or IO function name"),
                ("search dsl\nlet a = 12abc", 2, 14, 'Expected "("')):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    parse_dsl(source)
                error = ctx.exception
                self.assertEqual((error.line, error.column), (line, column))
                self.assertIn(message, str(error))
                self.assertIsNone(error.code)
                for _ in range(3):
                    with self.assertRaises(DslError) as again:
                        parse_dsl(source)
                    self.assertEqual(str(again.exception), str(error))


class AdversarialSweepTest(unittest.TestCase):
    """Every short string over the numeric alphabet fails cleanly or lexes.

    No unhandled ``ValueError``/``IndexError`` and no hang: each case either
    tokenizes or raises a located ``DslError``, for both entry points.
    """

    ALPHABET = "1.eE+-5"

    def test_short_permutations_never_raise_a_bare_exception(self):
        for length in (1, 2, 3):
            for combo in itertools.product(self.ALPHABET, repeat=length):
                body = "".join(combo)
                for source in (body, "search dsl\nlet a = " + body,
                               "search dsl\nnoise(" + body + ")"):
                    for entry in (tokenize_dsl, parse_dsl):
                        with self.subTest(source=source, entry=entry.__name__):
                            try:
                                entry(source)
                            except DslError as error:
                                self.assertIsInstance(error, SyntaxError)
                                self.assertIsNone(error.code)
                                self.assertGreaterEqual(error.line, 1)
                                self.assertGreaterEqual(error.column, 1)


class NonAsciiDigitTest(unittest.TestCase):
    """``_DIGIT`` is ``[0-9]``, matching the JS ``/[0-9]/`` lexer.

    ``\\d`` would also match U+0661/U+FF11; the tokenizer deliberately does
    not, so those stay unexpected characters and cannot extend a number, an
    exponent, or a surface reference.
    """

    def assertUnexpected(self, source, line, column, char):
        # The lexer json-escapes the offending character, so a non-ASCII digit
        # shows up as its \uXXXX escape.
        expected = "<dsl>:%d:%d: Unexpected character %s" % (line, column, json.dumps(char))
        for entry in (tokenize_dsl, parse_dsl):
            with self.subTest(entry=entry.__name__, source=source):
                with self.assertRaises(DslError) as ctx:
                    entry(source)
                error = ctx.exception
                self.assertEqual((error.line, error.column), (line, column))
                self.assertEqual(str(error), expected)
                self.assertIsNone(error.code)

    def test_arabic_digits_are_not_number_digits(self):
        self.assertUnexpected("\u0661\u0662", 1, 1, "\u0661")

    def test_fullwidth_digit_is_not_a_number_digit(self):
        self.assertUnexpected("\uff11\uff12", 1, 1, "\uff11")

    def test_arabic_digit_cannot_extend_an_exponent(self):
        # 1e\u0665: the exponent stops at 'e' -> truncated-exponent diagnostic,
        # which fires before the stray digit is ever reached.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("let a = 1e\u0665")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 9))
        self.assertIn('Invalid numeric literal "1e"', str(ctx.exception))

    def test_arabic_digit_after_integer_is_unexpected(self):
        self.assertUnexpected("1\u0663", 1, 2, "\u0663")


if __name__ == "__main__":
    unittest.main()
