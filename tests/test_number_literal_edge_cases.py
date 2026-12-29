"""Leading-zero fractions and the member dot in the 2.x DSL tokenizer.

Complementary to ``tests/test_dsl_number_literals_2x.py`` (integers,
decimals, exponents) and ``tests/test_number_literals_2x.py`` (multi-dot
splitting, version reassembly).  Two shapes were unpinned there:

* ``00.5`` -- leading zeros stay in the lexeme and the value is ``0.5``;
* ``0.5.foo`` -- the first dot belongs to the literal, the second is member
  punctuation at its own column, followed by the identifier.

Both are tokenizer contracts only: no exponent and no trailing-dot cases.
Stdlib unittest only; no pytest.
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


if __name__ == "__main__":
    unittest.main()
