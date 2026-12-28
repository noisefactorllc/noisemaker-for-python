"""Diagnostic caret alignment on tabbed LF/CRLF source lines (2.x DSL front-end).

Mirrors noisemaker 2.x ``shaders/src/lang/error-formatter.js`` (80406018): the
diagnostic echoes the offending source row with tabs expanded to 4-column stops
and places the caret under the column the lexer reported. ``DslError`` itself
only carries ``source:line:column: message``, so ``format_source_line`` /
``format_diagnostic`` add the row and the caret, and ``cli run`` renders them.

Line-break semantics are the lexer's (tests/test_dsl_line_endings.py): only LF
ends a line, a CRLF terminator contributes no character to the row, and a bare
CR is one ordinary column — it never resets a tab stop.

For tab-only rows the expected text and caret index are computed with CPython's
``str.expandtabs(4)``, an implementation independent of the formatter's own
tab-stop loop, so the two are checked against each other. Bucket boundaries are
pinned as literals.

All cases are offline and do no rendering.
"""

import unittest

from click.testing import CliRunner

from noisemaker_cpu import cli
from noisemaker_cpu.dsl.error import TAB_WIDTH, DslError, format_diagnostic, format_source_line
from noisemaker_cpu.dsl.parser import parse_dsl
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl

BAD = "@"


def split_rows(source):
    """Rows of ``source`` split on LF, with a CRLF terminator CR removed."""
    rows = source.split("\n")
    trimmed = []
    for index, row in enumerate(rows):
        if row.endswith("\r") and index + 1 < len(rows):
            row = row[:-1]
        trimmed.append(row)
    return trimmed


def raw_line(source, line):
    rows = split_rows(source)
    index = int(line) - 1
    return rows[index] if 0 <= index < len(rows) else None


def expand_cr(row):
    """A bare CR prints as one blank column and never resets a tab stop."""
    return "".join(" " if char == "\r" else char for char in row)


def _pos(line, column):
    return DslError("boom", {"line": line, "column": column})


def caret_row(source, error):
    """The rendered row plus the caret index, from the formatter."""
    row, marker = format_source_line(source, error.line, error.column)
    assert marker == " " * marker.index("^") + "^", marker
    return row, marker.index("^")


def parse_error(source):
    try:
        parse_dsl(source)
    except DslError as exc:
        return exc
    raise AssertionError(f"expected a DslError from {source!r}")


def tokenize_error(source):
    try:
        tokenize_dsl(source)
    except DslError as exc:
        return exc
    raise AssertionError(f"expected a DslError from {source!r}")


class TabStopOracleTest(unittest.TestCase):
    """Formatted rows must equal ``expandtabs(TAB_WIDTH)`` for tab-only lines."""

    CASES = [
        ("\t\t" + BAD + "\n", (1, 3), 8),
        ("\t\t" + BAD + "\r\n", (1, 3), 8),
        ("ab\t" + BAD + "\n", (1, 4), 4),
        ("ab\t" + BAD + "\r\n", (1, 4), 4),
        ("abc\t" + BAD + "\n", (1, 5), 4),
        ("a\t\tb" + BAD + "\n", (1, 5), 9),
        ("a\t\tb" + BAD + "\r\n", (1, 5), 9),
        ("x\r\n\t\t" + BAD + "\r\n", (2, 3), 8),
        ("\t" + BAD + "\r\n", (1, 2), 4),
    ]

    def test_rows_and_carets_match_expandtabs(self):
        for source, position, caret in self.CASES:
            with self.subTest(source=source):
                error = tokenize_error(source)
                self.assertEqual((error.line, error.column), position)
                row, index = caret_row(source, error)
                expected = expand_cr(raw_line(source, error.line)).expandtabs(TAB_WIDTH)
                self.assertEqual(row, expected)
                self.assertEqual(index, caret)
                # The caret must sit on the character the lexer flagged.
                self.assertEqual(row[index], BAD)

    def test_caret_index_is_width_of_expanded_prefix(self):
        for source, _, _ in self.CASES:
            with self.subTest(source=source):
                error = tokenize_error(source)
                row, index = caret_row(source, error)
                prefix = raw_line(source, error.line)[: error.column - 1]
                self.assertEqual(index, len(prefix.expandtabs(TAB_WIDTH)))
                self.assertEqual(row, expand_cr(raw_line(source, error.line)).expandtabs(TAB_WIDTH))

    def test_lf_and_crlf_render_identically(self):
        body = "search synth\n\tlet\tx = 1\n\tnoise\t"
        lf = format_source_line(body + BAD + "\n", 3, 8)
        crlf = format_source_line(body.replace("\n", "\r\n") + BAD + "\r\n", 3, 8)
        self.assertEqual(lf, crlf)
        self.assertEqual(lf, ("    noise   " + BAD, " " * 12 + "^"))


class BareCarriageReturnTest(unittest.TestCase):
    """A lone CR is a column, not a line break, and must not reset tab stops."""

    def test_bare_cr_keeps_its_column(self):
        source = "a\r" + BAD + "\r"
        error = tokenize_error(source)
        self.assertEqual((error.line, error.column), (1, 3))
        row, index = caret_row(source, error)
        self.assertEqual(row, "a " + BAD + " ")
        self.assertEqual(index, 2)

    def test_bare_cr_before_crlf_terminator_is_content(self):
        source = "a\r\r\n\t" + BAD + "\n"
        error = tokenize_error(source)
        self.assertEqual((error.line, error.column), (2, 2))
        row, index = caret_row(source, error)
        self.assertEqual(row, " " * TAB_WIDTH + BAD)
        self.assertEqual(index, TAB_WIDTH)

    def test_tab_after_bare_cr_advances_from_running_width(self):
        # "a\r" occupies two display columns, so the tab spans stops 2..3.
        row, index = caret_row("a\r\t" + BAD, _pos(1, 4))
        self.assertEqual(row, "a " + "  " + BAD)
        self.assertEqual(index, 4)

    def test_trailing_bare_cr_on_last_line_is_not_stripped(self):
        row, index = caret_row("a\r", _pos(1, 3))
        self.assertEqual((row, index), ("a ", 2))

    def test_crlf_terminator_cr_is_dropped(self):
        row, index = caret_row("\t\t" + BAD + "\r\n", _pos(1, 3))
        self.assertEqual(row, " " * (2 * TAB_WIDTH) + BAD)
        self.assertEqual(index, 2 * TAB_WIDTH)


class ReportedPositionTest(unittest.TestCase):
    """Locations stay 1-based and CRLF-invariant on tabbed lines."""

    def test_tabbed_programs_match_lf_and_crlf(self):
        lf = parse_error("search synth\n\t\t" + BAD + "\n")
        crlf = parse_error("search synth\r\n\t\t" + BAD + "\r\n")
        self.assertEqual((lf.line, lf.column), (2, 3))
        self.assertEqual((crlf.line, crlf.column), (2, 3))

    def test_inline_tab_after_code_column(self):
        error = parse_error("search synth\r\n\tnoise\t" + BAD + "\r\n")
        self.assertEqual((error.line, error.column), (2, 8))

    def test_message_carries_one_based_line_and_column(self):
        error = parse_error("search synth\r\n\t" + BAD + "\r\n")
        self.assertEqual(str(error).split(": ")[0], "<dsl>:2:2")


class EdgeCaseTest(unittest.TestCase):
    """EOF, out-of-range lines and columns past the row end."""

    def test_line_past_end_renders_empty(self):
        self.assertEqual(format_source_line("a\n", 5, 1), ("", "^"))

    def test_line_zero_renders_empty(self):
        self.assertEqual(format_source_line("a\n", 0, 1), ("", "^"))

    def test_empty_source_renders_empty(self):
        self.assertEqual(format_source_line("", 1, 1), ("", "^"))

    def test_column_past_row_end_clamps_to_row_end(self):
        row, index = caret_row("\ta", DslError("boom", {"line": 1, "column": 99}))
        self.assertEqual((row, index), (" " * TAB_WIDTH + "a", TAB_WIDTH + 1))

    def test_column_zero_clamps_to_row_start(self):
        row, index = caret_row("\ta", DslError("boom", {"line": 1, "column": 0}))
        self.assertEqual((row, index), (" " * TAB_WIDTH + "a", 0))

    def test_eof_on_trailing_tabbed_line_keeps_message_only(self):
        # EOF is reported on the empty row after the final LF: nothing to point
        # at, so the diagnostic stays message-only.
        source = "search synth\r\n\tnoise(o0\r\n"
        error = parse_error(source)
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertEqual(format_source_line(source, error.line, error.column), ("", "^"))
        self.assertEqual(format_diagnostic(source, error), str(error))

    def test_eof_without_trailing_newline_points_at_row_end(self):
        source = "search synth\n\tnoise(o0"
        error = parse_error(source)
        row, index = caret_row(source, error)
        self.assertEqual((error.line, error.column), (2, 10))
        self.assertEqual(row, "    noise(o0")
        self.assertEqual(index, len(row))


class DiagnosticRenderingTest(unittest.TestCase):
    """The row and caret must reach the user through ``cli run``."""

    def test_format_diagnostic_appends_row_and_caret(self):
        source = "search synth\r\n\t\t" + BAD + "\r\n"
        lines = format_diagnostic(source, parse_error(source)).splitlines()
        self.assertEqual(lines[0], '<dsl>:2:3: Unexpected character "@"')
        self.assertEqual(lines[1], " " * (2 * TAB_WIDTH) + BAD)
        self.assertEqual(lines[2], " " * (2 * TAB_WIDTH) + "^")

    def test_format_diagnostic_on_empty_line_stays_message_only(self):
        error = DslError("boom", {"line": 3, "column": 1})
        self.assertEqual(format_diagnostic("a\nb\n", error), str(error))

    def test_cli_run_prints_caret_under_tabbed_lf_column(self):
        self.assert_cli_caret("search synth\n\t\t" + BAD + "\n", " " * 8 + BAD)

    def test_cli_run_prints_caret_under_tabbed_crlf_column(self):
        self.assert_cli_caret("search synth\r\n\t\t" + BAD + "\r\n", " " * 8 + BAD)

    def test_cli_run_prints_caret_under_inline_tab(self):
        self.assert_cli_caret("search synth\r\n\tnoise\t" + BAD + "\r\n", "    noise   " + BAD)

    def assert_cli_caret(self, program, expected_row):
        result = CliRunner().invoke(cli.main, ["run", "--width", "8", "--height", "8"], input=program)
        self.assertNotEqual(result.exit_code, 0)
        lines = result.output.splitlines()
        self.assertTrue(lines[0].startswith("Error: <" + "dsl>:"), lines[0])
        self.assertIn("Unexpected character", lines[0])
        row = next(line for line in lines if BAD in line and "Unexpected" not in line)
        self.assertEqual(row, expected_row)
        marker = lines[lines.index(row) + 1]
        self.assertEqual(marker, " " * expected_row.index(BAD) + "^")


if __name__ == "__main__":
    unittest.main()
