"""Leading-dot, trailing-dot, multi-dot and leading-zero literals in the 2.x DSL.

Complementary to ``tests/test_dsl_number_literals_2x.py`` (integers,
decimals, exponents) and ``tests/test_number_literals_2x.py`` (multi-dot
splitting, version reassembly).  The boundary shapes pinned here:

* ``.5``/``.25`` -- a leading dot needs a digit behind it to start a literal;
* ``00.5`` -- leading zeros stay in the lexeme and the value is ``0.5``;
* ``1.``/``12.`` -- a trailing dot is not absorbed, it is punctuation;
* ``1.2.3.`` -- every literal boundary splits, and the final dot is its own
  token;
* ``0.5.foo`` -- the first dot belongs to the literal, the second is member
  punctuation at its own column, followed by the identifier;
* ``1e5``/``1E-3``/``.5e+1``/``1.e2`` -- an exponent is never in the literal;
* ``0x10``/``1_000`` -- the literal stops before any suffix.

``tests/test_dsl_numeric_boundaries_2x.py`` pins the same grammar from the
parser side (call-argument rejection, values, controls); this module stays at
the token level.  Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import tokenize_dsl


def tokens(source):
    return [tok for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def located(source):
    return [(tok["type"], tok["lexeme"], tok["line"], tok["column"]) for tok in tokens(source)]


class LeadingZeroFractionTest(unittest.TestCase):
    def test_leading_zeros_stay_in_the_lexeme_and_lower_the_value(self):
        found = tokens("00.5")
        self.assertEqual(len(found), 1, found)
        token = found[0]
        self.assertEqual((token["type"], token["lexeme"]), ("number", "00.5"))
        self.assertEqual(token["value"], 0.5)
        self.assertEqual((token["line"], token["column"]), (1, 1))

    def test_wider_zero_prefix_keeps_every_digit(self):
        self.assertEqual(located("000.50"), [("number", "000.50", 1, 1)])
        self.assertEqual(tokens("000.50")[0]["value"], 0.5)

    def test_column_is_the_first_zero_not_the_dot(self):
        # "-" is an operator at column 9; the literal starts on its first zero.
        self.assertEqual(located("let a = -00.5"), [
            ("keyword", "let", 1, 1), ("identifier", "a", 1, 5),
            ("punctuation", "=", 1, 7), ("operator", "-", 1, 9),
            ("number", "00.5", 1, 10)])

    def test_control_whitespace_still_splits_integer_from_fraction(self):
        # Negative control: the leading-zero merge must not jump whitespace.
        self.assertEqual(located("00 .5"), [("number", "00", 1, 1), ("number", ".5", 1, 4)])
        self.assertEqual([tok["value"] for tok in tokens("00 .5")], [0.0, 0.5])


class DecimalMemberDotTest(unittest.TestCase):
    def test_second_dot_is_punctuation_and_the_identifier_follows(self):
        self.assertEqual(located("0.5.foo"), [
            ("number", "0.5", 1, 1), ("punctuation", ".", 1, 4), ("identifier", "foo", 1, 5)])
        self.assertEqual(tokens("0.5.foo")[0]["value"], 0.5)

    def test_member_separator_columns_survive_a_longer_chain(self):
        self.assertEqual(located("0.5.foo.bar"), [
            ("number", "0.5", 1, 1), ("punctuation", ".", 1, 4), ("identifier", "foo", 1, 5),
            ("punctuation", ".", 1, 8), ("identifier", "bar", 1, 9)])

    def test_control_space_separated_identifier_has_no_punctuation(self):
        # Negative control: the dot is only punctuation when it is written.
        self.assertEqual(located("0.5 foo"), [("number", "0.5", 1, 1), ("identifier", "foo", 1, 5)])
        self.assertNotIn("punctuation", [tok["type"] for tok in tokens("0.5 foo")])

    def test_control_grouped_literal_keeps_its_closing_paren(self):
        # Negative control: area outside the literal is not swallowed.
        self.assertEqual(located("(0.5).foo"), [
            ("punctuation", "(", 1, 1), ("number", "0.5", 1, 2),
            ("punctuation", ")", 1, 5), ("punctuation", ".", 1, 6),
            ("identifier", "foo", 1, 7)])


class LeadingDotTest(unittest.TestCase):
    def test_leading_dot_literal_keeps_the_dot_in_the_lexeme(self):
        self.assertEqual(located(".5"), [("number", ".5", 1, 1)])
        self.assertEqual(located(".25"), [("number", ".25", 1, 1)])
        self.assertEqual([tok["value"] for tok in tokens(".5 .25")], [0.5, 0.25])

    def test_control_bare_dot_is_punctuation_not_a_literal(self):
        # Negative control: the dot alone has no digit behind it.
        self.assertEqual(located("."), [("punctuation", ".", 1, 1)])


class TrailingDotTest(unittest.TestCase):
    def test_trailing_dot_is_punctuation_at_its_own_column(self):
        self.assertEqual(located("1."), [("number", "1", 1, 1), ("punctuation", ".", 1, 2)])
        self.assertEqual(located("12."), [("number", "12", 1, 1), ("punctuation", ".", 1, 3)])
        self.assertEqual([tok["value"] for tok in tokens("1. 12.") if tok["type"] == "number"], [1.0, 12.0])

    def test_control_trailing_dot_does_not_reach_the_next_line(self):
        self.assertEqual(located("1.\n2"), [
            ("number", "1", 1, 1), ("punctuation", ".", 1, 2), ("number", "2", 2, 1)])


class MultiDotTest(unittest.TestCase):
    def test_dotted_run_splits_at_each_literal_boundary(self):
        self.assertEqual(located("1.2.3."), [
            ("number", "1.2", 1, 1), ("number", ".3", 1, 4), ("punctuation", ".", 1, 6)])
        self.assertEqual([tok["value"] for tok in tokens("1.2.3.")[:2]], [1.2, 0.3])

    def test_control_whitespace_stops_the_run(self):
        self.assertEqual(located("1.2.3 ."), [
            ("number", "1.2", 1, 1), ("number", ".3", 1, 4), ("punctuation", ".", 1, 7)])


class ExponentAndSuffixTest(unittest.TestCase):
    def test_exponent_stops_the_literal(self):
        self.assertEqual(located("1e5"), [("number", "1", 1, 1), ("identifier", "e5", 1, 2)])
        self.assertEqual(located("1e"), [("number", "1", 1, 1), ("identifier", "e", 1, 2)])

    def test_signed_exponent_splits_further(self):
        self.assertEqual(located("1E-3"), [
            ("number", "1", 1, 1), ("identifier", "E", 1, 2),
            ("operator", "-", 1, 3), ("number", "3", 1, 4)])
        self.assertEqual(located(".5e+1"), [
            ("number", ".5", 1, 1), ("identifier", "e", 1, 3),
            ("operator", "+", 1, 4), ("number", "1", 1, 5)])

    def test_trailing_dot_before_exponent(self):
        self.assertEqual(located("1.e2"), [
            ("number", "1", 1, 1), ("punctuation", ".", 1, 2), ("identifier", "e2", 1, 3)])

    def test_suffixes_are_not_digits(self):
        self.assertEqual(located("0x10"), [("number", "0", 1, 1), ("identifier", "x10", 1, 2)])
        self.assertEqual(located("1_000"), [("number", "1", 1, 1), ("identifier", "_000", 1, 2)])


class SignTest(unittest.TestCase):
    def test_sign_is_an_operator_token(self):
        self.assertEqual(located("-1.5"), [("operator", "-", 1, 1), ("number", "1.5", 1, 2)])
        self.assertEqual(located("+.5"), [("operator", "+", 1, 1), ("number", ".5", 1, 2)])
        self.assertEqual([tok["value"] for tok in tokens("-1.5") if tok["type"] == "number"], [1.5])


if __name__ == "__main__":
    unittest.main()
