"""String-literal positions, backslash parity and empty literals (2.x DSL).

Contract under test, read off ``src/noisemaker_cpu/dsl/tokenizer.py`` (the
triple-quote branch at lines 97-121 and the single/double-quote branch 122-142):
a backslash and the character after it are appended verbatim, so no escape is
decoded and no backslash is dropped. A quote is closed only by an unescaped
delimiter; an unescaped LF or end of input raises
``DslError("Unterminated string", location)`` where ``location`` is the opening
quote's own line/column.

``src/noisemaker_cpu/dsl/error.py:13-22`` takes ``code=None`` by default and
never sets one for this diagnostic, and this checkout defines no ``L0xx`` rule
codes at all (``grep -rnE "L0[0-9]{2}" src/`` finds none). The assertions below
therefore pin ``code is None`` and a message with no rule code: that is what
this port emits, not a coded diagnostic.

``tests/test_string_escapes_2x.py`` and ``tests/test_dsl_quotes.py`` already
cover escaped quotes, escaped LF/CRLF and basic EOF diagnostics, and
``tests/test_dsl_line_endings.py`` covers LF/CRLF accounting. This file adds
the cases they do not: opener line/column after a BOM, tabs and CRLF, caret
rendering under the opening quote, even- versus odd-count trailing backslashes,
empty literals, quote runs, and parser-level argument preservation.

Stdlib unittest only, offline, no rendering.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import parse_dsl
from noisemaker_cpu.dsl.error import DslError, format_diagnostic
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl

BS = "\\"  # one literal backslash
Q = '"'
SQ = "'"


def tokens(source):
    return [t for t in tokenize_dsl(source) if t["type"] != "eof"]


def located(source):
    return [(t["type"], t["value"], t["line"], t["column"]) for t in tokens(source)]


def unterminated(source):
    try:
        tokenize_dsl(source)
    except DslError as error:
        return error
    raise AssertionError("expected DslError for %r" % (source,))


class OpenerLocationTest(unittest.TestCase):
    def test_bom_is_skipped_without_shifting_the_quote_column(self):
        self.assertEqual(located("\ufeff" + Q + "ab" + Q + " q"),
                         [("string", "ab", 1, 1), ("identifier", None, 1, 6)])

    def test_bom_before_an_unterminated_triple_quote_reports_column_one(self):
        error = unterminated("\ufeff" + Q * 3 + "abc")
        self.assertEqual((error.line, error.column), (1, 1))

    def test_crlf_then_tab_and_spaces_counts_only_the_indent(self):
        # Row 2 is "\t  \"abc": the tab is one column, so the quote is column 4
        # and neither the CR nor the BOM of the first line moves it.
        error = unterminated("x\r\n\t  " + Q + "abc")
        self.assertEqual((error.line, error.column), (2, 4))

    def test_tab_at_line_start_puts_a_single_quote_in_column_two(self):
        error = unterminated("\t" + SQ + "abc")
        self.assertEqual((error.line, error.column), (1, 2))

    def test_crlf_tabbed_triple_quote_points_at_the_delimiter(self):
        error = unterminated("a\r\n\t  " + Q * 3 + "abc")
        self.assertEqual((error.line, error.column), (2, 4))


class DiagnosticCaretTest(unittest.TestCase):
    def test_caret_sits_under_the_quote_after_a_tab(self):
        source = "a\r\n\t\"abc"
        rendered = format_diagnostic(source, unterminated(source)).splitlines()
        self.assertEqual(rendered[0], "<dsl>:2:2: Unterminated string")
        self.assertEqual(rendered[1], " " * 4 + Q + "abc")
        self.assertEqual(rendered[2], " " * 4 + "^")

    def test_caret_column_is_the_expanded_indent_width(self):
        source = "\ufeffa\r\n\t  " + Q + "abc"
        error = unterminated(source)
        row, caret = format_diagnostic(source, error).splitlines()[1:]
        self.assertEqual(row.index(Q), caret.index("^"))
        self.assertEqual(caret.index("^"), 6)

    def test_message_carries_the_same_line_and_column(self):
        error = unterminated("x\r\n\t  " + Q + "abc")
        self.assertEqual(str(error), "<dsl>:2:4: Unterminated string")


class TrailingBackslashParityTest(unittest.TestCase):
    """Backslash pairs consume both characters; an odd one eats the delimiter."""

    def test_even_runs_before_a_closing_quote_close_the_string(self):
        for count, next_column in ((2, 7), (4, 9), (6, 11)):
            with self.subTest(count=count):
                found = located(Q + "a" + BS * count + Q + " k")
                self.assertEqual(found[0], ("string", "a" + BS * count, 1, 1))
                self.assertEqual(found[1], ("identifier", None, 1, next_column))

    def test_odd_runs_before_a_closing_quote_leave_it_open(self):
        for count in (1, 3, 5, 7):
            with self.subTest(count=count):
                error = unterminated(Q + "a" + BS * count + Q + " k")
                self.assertEqual((error.line, error.column), (1, 1))

    def test_even_runs_at_end_of_input_are_still_unterminated(self):
        # The pair is consumed verbatim, then the closing quote never arrives.
        for count in (2, 4, 6):
            with self.subTest(count=count):
                error = unterminated(Q + "a" + BS * count)
                self.assertEqual((error.line, error.column), (1, 1))

    def test_odd_runs_at_end_of_input_are_unterminated(self):
        for count in (1, 3, 5):
            with self.subTest(count=count):
                error = unterminated(Q + "a" + BS * count)
                self.assertEqual((error.line, error.column), (1, 1))

    def test_single_quoted_even_run_closes_at_the_apostrophe(self):
        self.assertEqual(located(SQ + "a" + BS * 2 + SQ + "z"),
                         [("string", "a" + BS * 2, 1, 1), ("identifier", None, 1, 6)])

    def test_triple_quoted_even_run_closes_at_the_delimiter(self):
        found = located(Q * 3 + "a" + BS * 2 + Q * 3 + " k")
        self.assertEqual(found[0], ("string", "a" + BS * 2, 1, 1))
        self.assertEqual(found[1], ("identifier", None, 1, 11))


class EmptyLiteralTest(unittest.TestCase):
    def test_empty_double_quoted_keeps_its_column(self):
        self.assertEqual(located("x " + Q + Q), [("identifier", None, 1, 1), ("string", "", 1, 3)])

    def test_empty_single_quoted_keeps_its_column(self):
        self.assertEqual(located("x " + Q + Q + " " + SQ + SQ),
                         [("identifier", None, 1, 1), ("string", "", 1, 3), ("string", "", 1, 6)])

    def test_empty_triple_quoted_pair_is_one_string_with_an_empty_value(self):
        self.assertEqual(located("x " + Q * 3 + Q * 3),
                         [("identifier", None, 1, 1), ("string", "", 1, 3)])


class QuoteRunTest(unittest.TestCase):
    def test_six_quotes_are_one_empty_triple_quoted_string(self):
        self.assertEqual(located(Q * 6), [("string", "", 1, 1)])

    def test_four_quotes_open_a_triple_quote_that_never_closes(self):
        # The triple-quote test wins over the empty `""`: the fourth quote is
        # body text and input ends before a closing delimiter.
        error = unterminated(Q * 4)
        self.assertEqual((error.line, error.column), (1, 1))

    def test_five_quotes_leave_the_triple_quote_open(self):
        # `"""` opens, the fourth quote is body text, input ends before the
        # closing delimiter, so the diagnostic points at the opener.
        error = unterminated(Q * 5)
        self.assertEqual((error.line, error.column), (1, 1))

    def test_seven_quotes_open_a_second_triple_quote(self):
        error = unterminated(Q * 7)
        self.assertEqual((error.line, error.column), (1, 7))


class ParserPreservationTest(unittest.TestCase):
    def test_triple_quoted_multiline_argument_keeps_quotes_and_escapes(self):
        body = "a\r\nb " + BS + Q + " c"
        source = ("search synth, filter\n"
                  "solid(color: #336699).text(text: " + Q * 3 + body + Q * 3 + ").write(o0)\n"
                  "render(o0)")
        arg = parse_dsl(source)["chains"][0]["calls"][1]["args"][0]
        self.assertEqual((arg["name"], arg["value"]), ("text", body))
        self.assertEqual((arg["loc"]["line"], arg["loc"]["column"]), (2, 34))

    def test_crlf_program_single_quoted_argument_keeps_apostrophe_and_quotes(self):
        raw = "it" + BS + SQ + "s " + Q + "q" + Q
        source = ("search synth, filter\r\n"
                  "\t  solid(color: #336699).text(text: " + SQ + raw + SQ + ").write(o0)\r\n"
                  "render(o0)")
        arg = parse_dsl(source)["chains"][0]["calls"][1]["args"][0]
        self.assertEqual(arg["value"], raw)
        self.assertEqual((arg["loc"]["line"], arg["loc"]["column"]), (2, 37))


class NoRuleCodeTest(unittest.TestCase):
    def test_unterminated_string_carries_no_rule_code(self):
        error = unterminated(Q + "abc")
        self.assertIsNone(error.code)
        self.assertEqual(str(error), "<dsl>:1:1: Unterminated string")
        self.assertNotIn("L0", str(error))


if __name__ == "__main__":
    unittest.main()
