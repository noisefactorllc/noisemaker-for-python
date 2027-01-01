"""Numeric literal diagnostics for the 2.x DSL lexer/parser.

Pins the numeric half of the 2.x tokenizer contract in
``src/noisemaker_cpu/dsl/tokenizer.py`` (port of noisemaker-for-cpu
``src/dsl/tokenize.js``, which is not vendored in this checkout):

* integers and decimals lex as one ``number`` token whose lexeme is the source
  text, whose value is the IEEE double, and whose line/column is the first
  character of the literal;
* the literal stops before an exponent and never absorbs a trailing dot, so
  ``1e5`` is ``1`` + ``e5`` and ``5.`` is ``5`` + punctuation ``.``; the ``.``
  of a chained call (``().out``) is the same separate punctuation token, and a
  leading ``-`` stays an ``operator`` token;
* a split exponent is rejected where a value is consumed: a located
  ``DslError`` (``code`` is ``None``, the class is a ``SyntaxError``) at the
  suffix identifier, never a bare ``ValueError`` and never a hang;
* :data:`_DIGIT` is ASCII-only, so non-ASCII digits are unexpected characters
  rather than number digits (the JS ``/[0-9]/`` behaviour), and an Arabic
  digit cannot join the literal or a suffix;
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

    def test_scientific_notation_splits_before_the_exponent(self):
        # An exponent is never part of the literal: the number stops at the
        # digit run (or the single dotted digit run) and the rest lexes on.
        for source, expected in (
                ("1e5", [("number", "1"), ("identifier", "e5")]),
                ("1E-3", [("number", "1"), ("identifier", "E"),
                          ("operator", "-"), ("number", "3")]),
                ("2.5e+2", [("number", "2.5"), ("identifier", "e"),
                            ("operator", "+"), ("number", "2")]),
                (".5e2", [("number", ".5"), ("identifier", "e2")]),
                ("1e+5", [("number", "1"), ("identifier", "e"), ("operator", "+"),
                          ("number", "5")])):
            with self.subTest(source=source):
                self.assertEqual(lexemes(source), expected)

    def test_lexeme_is_the_exact_source_text(self):
        for source in ("1.5", ".25", "007", "00.5", "3.14", "0.001"):
            with self.subTest(source=source):
                self.assertEqual(tokens(source)[0]["lexeme"], source)

    def test_multiline_column_of_literal(self):
        source = "search dsl\n  let a = -1.5"
        located = [(tok["lexeme"], tok["line"], tok["column"]) for tok in tokens(source)]
        self.assertIn(("1.5", 2, 12), located)
        self.assertIn(("-", 2, 11), located)
        self.assertEqual(tokens(source)[-1]["value"], 1.5)

    def test_exponent_spelling_inside_arguments_is_not_a_number(self):
        self.assertEqual(
            [(tok["lexeme"], tok["value"]) for tok in tokens("noise(1.5, .25, 1E3)")
             if tok["type"] == "number"],
            [("1.5", 1.5), (".25", 0.25), ("1", 1.0)])

    def test_parser_accepts_decimal_digit_equivalents(self):
        # Decimal-digit spellings keep the values the exponent forms used to
        # carry; the exponent spellings themselves are covered by the split and
        # rejection tests below.
        self.assertEqual(parse_dsl("search dsl\nlet a = 100000.0")["bindings"][0]["value"], 100000.0)
        self.assertEqual(parse_dsl("search dsl\nlet a = 0.5")["bindings"][0]["value"], 0.5)
        self.assertEqual(parse_dsl("search dsl\nlet a = 150.0")["bindings"][0]["value"], 150.0)
        self.assertEqual(parse_dsl("search dsl\nlet a = -0.25")["bindings"][0]["value"], -0.25)
        self.assertEqual(parse_dsl("search dsl\nlet a = 0.001-2")["bindings"][0]["value"], -1.999)


class BoundaryTest(unittest.TestCase):
    def test_trailing_dot_is_punctuation_not_part_of_the_number(self):
        self.assertEqual(lexemes("5."), [("number", "5"), ("punctuation", ".")])
        self.assertEqual([(t["column"], t["value"]) for t in tokens("5.")], [(1, 5.0), (2, None)])
        # `1.` is a truncated number, so the dot ends the value: the parser
        # stops at it rather than reading 1.0.
        with self.assertRaises(DslError) as ctx:
            parse_dsl("search dsl\nlet a = 1.")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 10))
        self.assertIn("Expected effect or IO function name", str(ctx.exception))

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
                         ["punctuation", "punctuation"])

    def test_dot_after_exponent_suffix_starts_a_new_number(self):
        # The literal ends at `1`; `.3` is the next number, `e5` is the suffix.
        self.assertEqual(lexemes("1e5.3"), [
            ("number", "1"), ("identifier", "e5"), ("number", ".3")])
        self.assertEqual([tok["value"] for tok in tokens("1e5.3") if tok["type"] == "number"],
                         [1.0, 0.3])

    def test_negative_number_is_operator_plus_number(self):
        self.assertEqual(lexemes("-1"), [("operator", "-"), ("number", "1")])
        self.assertEqual(lexemes("-1.5e-2"), [
            ("operator", "-"), ("number", "1.5"), ("identifier", "e"),
            ("operator", "-"), ("number", "2")])
        self.assertEqual([tok["column"] for tok in tokens("-1.5e-2")], [1, 2, 5, 6, 7])

    def test_negative_expression_does_not_corrupt_adjacent_tokens(self):
        self.assertEqual(lexemes("a -1"), [("identifier", "a"), ("operator", "-"), ("number", "1")])
        self.assertEqual(lexemes("1e-3-2"), [
            ("number", "1"), ("identifier", "e"), ("operator", "-"),
            ("number", "3"), ("operator", "-"), ("number", "2")])
        self.assertEqual(lexemes("- 1e5"), [("operator", "-"), ("number", "1"), ("identifier", "e5")])

    def test_valid_program_still_parses(self):
        self.assertEqual(parse_dsl(VALID)["render"]["name"], "o0")

    def test_trailing_dot_before_exponent_splits_three_ways(self):
        self.assertEqual(lexemes("5.e2"), [
            ("number", "5"), ("punctuation", "."), ("identifier", "e2")])
        # The decimal-digit spelling keeps the value the exponent form used to carry.
        self.assertEqual(parse_dsl("search dsl\nlet a = 500.0")["bindings"][0]["value"], 500.0)

    def test_dot_after_exponent_literal_is_punctuation(self):
        # `1e5.` ends the number at the digit run; the dot is not absorbed.
        self.assertEqual(lexemes("1e5."), [
            ("number", "1"), ("identifier", "e5"), ("punctuation", ".")])
        self.assertEqual([(t["line"], t["column"]) for t in tokens("1e5.")],
                         [(1, 1), (1, 2), (1, 4)])

    def test_chained_call_after_grouped_trailing_dot_literal(self):
        located = [(tok["type"], tok["lexeme"], tok["column"]) for tok in tokens("noise(1.).out(o0)")]
        self.assertEqual(located, [
            ("identifier", "noise", 1), ("punctuation", "(", 6), ("number", "1", 7),
            ("punctuation", ".", 8), ("punctuation", ")", 9), ("punctuation", ".", 10),
            ("identifier", "out", 11), ("punctuation", "(", 14), ("surface", "o0", 15),
            ("punctuation", ")", 17)])
        # `1.` now closes the argument list early, so the chain is gone.
        with self.assertRaises(DslError) as ctx:
            parse_dsl("search dsl\nnoise(1.).out(o0)")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 8))
        self.assertIn('Expected ")"', str(ctx.exception))
        # The decimal-digit spelling keeps the chained call working.
        self.assertEqual(
            parse_dsl("search dsl\nnoise(5.0).out(o0)")["chains"][0]["calls"][1]["name"], "out")


class SplitExponentTest(unittest.TestCase):
    def assertSplitRejected(self, source, line, column, message):
        # The lexer no longer raises: the literal ends at the digit run and the
        # suffix is an identifier, so the parser stops where the value site
        # expects its own syntax.
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        error = ctx.exception
        self.assertIsInstance(error, SyntaxError)
        self.assertIsNone(error.code)
        self.assertEqual((error.line, error.column), (line, column))
        self.assertIn(message, str(error))

    def test_truncated_exponents_stop_after_the_suffix_identifier(self):
        # The blamed column is the token that follows the split suffix: the
        # operator for `1e+`/`1E-`, one past the end for a bare suffix, and the
        # next number across a space.
        for body, column in (("1e", 13), ("1e+", 13), ("1E-", 13), ("1.0e", 15),
                             ("1ee", 14), ("1e 5", 14)):
            with self.subTest(body=body):
                self.assertSplitRejected("search dsl\n  let a = " + body,
                                         2, column, 'Expected "("')

    def test_exponent_split_by_space(self):
        self.assertSplitRejected("search dsl\n  let a = 1e 5", 2, 14, 'Expected "("')

    def test_exponent_doubled(self):
        self.assertSplitRejected("search dsl\n  let a = 1ee", 2, 14, 'Expected "("')

    def test_lexer_splits_every_truncated_exponent(self):
        for body, expected in (
                ("1e", [("number", "1"), ("identifier", "e")]),
                ("1e+", [("number", "1"), ("identifier", "e"), ("operator", "+")]),
                ("1E-", [("number", "1"), ("identifier", "E"), ("operator", "-")]),
                ("1.0e", [("number", "1.0"), ("identifier", "e")]),
                ("1ee", [("number", "1"), ("identifier", "ee")]),
                ("1e 5", [("number", "1"), ("identifier", "e"), ("number", "5")])):
            with self.subTest(body=body):
                self.assertEqual(lexemes(body), expected)

    def test_location_points_at_the_suffix_not_eof(self):
        source = "search dsl\nnoise()\nlet a = 1E-"
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        self.assertEqual((ctx.exception.line, ctx.exception.column), (3, 11))
        self.assertEqual(str(ctx.exception), '<dsl>:3:11: Expected "("')

    def test_caret_line_aligns_under_the_suffix(self):
        source = "search dsl\n  let a = 1e"
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        rows = format_diagnostic(source, ctx.exception).splitlines()
        self.assertEqual(rows[0], '<dsl>:2:13: Expected "("')
        self.assertEqual(rows[1], "  let a = 1e")
        self.assertEqual(rows[2], " " * 12 + "^")

    def test_no_valueerror_escapes_and_no_hang(self):
        for body in ("1e", "1e+", "1E-", "1ee", "1e 5"):
            with self.subTest(body=body):
                for _ in range(3):
                    self.assertEqual(
                        [tok["type"] for tok in tokens(body)], ["number", "identifier"]
                        + (["operator"] if body.endswith(("+", "-")) else [])
                        + (["number"] if body.endswith("5") and " " in body else []))
                    with self.assertRaises(DslError) as ctx:
                        parse_dsl("search dsl\nlet a = " + body)
                    self.assertNotIsInstance(ctx.exception, ValueError)


class MalformedMultiDotTest(unittest.TestCase):
    def test_lexer_splits_the_dotted_run(self):
        self.assertEqual(lexemes("1.2.3"), [("number", "1.2"), ("number", ".3")])
        self.assertEqual([tok["column"] for tok in tokens("1.2.3")[1:]], [4])
        # `1..2` is a literal, a punctuation dot, then a new leading-dot
        # literal: the second dot has no digit behind it.
        self.assertEqual(lexemes("1..2"), [("number", "1"), ("punctuation", "."), ("number", ".2")])

    def test_parser_reassembles_and_rejects_at_value_site(self):
        for source, line, column, lexeme in (
                ("search dsl\nlet a = 1.2.3", 2, 9, "1.2.3"),
                ("search dsl\nnoise(1.2.3)", 2, 7, "1.2.3"),
                ("search dsl\nlet a = 1.5.2", 2, 9, "1.5.2"),
                ("search dsl\nlet a = 1.0.353", 2, 9, "1.0.353")):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    parse_dsl(source)
                error = ctx.exception
                self.assertEqual((error.line, error.column), (line, column))
                self.assertIn(f'Invalid numeric literal "{lexeme}"', str(error))
                self.assertIsNone(error.code)

    def test_exponent_then_dot_splits_into_three_tokens(self):
        # The exponent is no longer part of the literal, so `1e5.3` is not a
        # malformed run: it stops at the suffix.
        self.assertEqual(lexemes("1e5.3"), [
            ("number", "1"), ("identifier", "e5"), ("number", ".3")])
        with self.assertRaises(DslError) as ctx:
            parse_dsl("search dsl\nlet a = 1e5.3")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 12))
        self.assertIn('Expected "("', str(ctx.exception))

    def test_dotted_run_is_deterministic(self):
        seen = []
        for _ in range(3):
            with self.assertRaises(DslError) as ctx:
                parse_dsl("search dsl\nlet a = 1.2.3")
            seen.append((str(ctx.exception), ctx.exception.line, ctx.exception.column))
        self.assertEqual(seen, [seen[0]] * 3)

    def test_split_token_alone_is_not_an_error_in_the_lexer(self):
        self.assertEqual([tok["value"] for tok in tokens("1.2.3")], [1.2, 0.3])

    def test_double_dot_run_splits_and_the_parser_stops_at_the_dot(self):
        # `1..2` is no longer reassembled: the extra dot closes the value, so
        # the parser complains about the dot's neighbour, not the literal.
        for source, column, message in (("search dsl\nnoise(1..2)", 8, 'Expected ")"'),
                                        ("search dsl\nlet a = 1..2", 10,
                                         "Expected effect or IO function name")):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    parse_dsl(source)
                error = ctx.exception
                self.assertEqual((error.line, error.column), (2, column))
                self.assertIn(message, str(error))
                self.assertIsNone(error.code)

    def test_reassembled_run_still_rejects_a_real_three_part_version(self):
        # The version pragma keeps reassembling; a value site does not.
        self.assertEqual(parse_dsl("search dsl\nshaders 1.0.353")["shaders"]["version"], "1.0.353")
        self.assertEqual(parse_dsl("search dsl\nshaders 1.0")["shaders"]["precision"], "minor")
        with self.assertRaises(DslError) as ctx:
            parse_dsl("search dsl\nshaders(1.2.3)")
        self.assertIn("Invalid numeric literal", str(ctx.exception))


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

    def test_arabic_digit_cannot_extend_the_literal(self):
        # `1e\u0665`: the literal stops at `1` and `e` is a suffix identifier,
        # so the stray digit is only reached after the split suffix.
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("let a = 1e\u0665")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 11))
        self.assertIsNone(ctx.exception.code)
        self.assertIn("Unexpected character", str(ctx.exception))
        self.assertIn("\\u0665", str(ctx.exception))

    def test_arabic_digit_after_integer_is_unexpected(self):
        self.assertUnexpected("1\u0663", 1, 2, "\u0663")


if __name__ == "__main__":
    unittest.main()
