"""LF/CRLF line-break and diagnostic-position tests for the DSL tokenizer.

Mirrors noisemaker 2.x DSL lexer semantics (test_diagnostic_locations.js:10-11,
f03c7769): only LF (\\n) advances the line counter, so CRLF (\\r\\n) is one line
break at the LF, while a bare CR (\\r) is an ordinary column-advancing character
(CR-only line breaks are NOT equivalent to LF).
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl


def located(source):
    return [(t["type"], t["lexeme"], t["line"], t["column"]) for t in tokenize_dsl(source)]


def lexemes(source):
    return [(t["lexeme"], t["line"], t["column"]) for t in tokenize_dsl(source) if t["type"] != "eof"]


def error_at(source):
    try:
        tokenize_dsl(source)
    except DslError as exc:
        return (exc.line, exc.column)
    raise AssertionError(f"expected DslError for {source!r}")


class LfAdvancesLineTest(unittest.TestCase):
    def test_lf_starts_next_line_at_column_one(self):
        self.assertEqual(located("a\nb"), [("identifier", "a", 1, 1), ("identifier", "b", 2, 1), ("eof", "", 2, 2)])

    def test_lf_moves_diagnostic_to_new_line(self):
        self.assertEqual(error_at("a\n@"), (2, 1))
        self.assertEqual(error_at("// c\n@"), (2, 1))

    def test_lf_after_cr_advances_exactly_once(self):
        self.assertEqual(lexemes("a\r\r\nb"), [("a", 1, 1), ("b", 2, 1)])
        self.assertEqual(error_at("a\r\r\n@"), (2, 1))


class CrLfTest(unittest.TestCase):
    def test_crlf_is_one_break_at_the_lf(self):
        self.assertEqual(lexemes("a\r\nb"), [("a", 1, 1), ("b", 2, 1)])

    def test_cr_before_crlf_counts_a_column(self):
        # CR is a column, the following CRLF still advances a single line.
        self.assertEqual(lexemes("a\r\r\nb"), [("a", 1, 1), ("b", 2, 1)])
        self.assertEqual(located("a\r\r\nb")[-1], ("eof", "", 2, 2))

    def test_crlf_positions_match_lf_positions(self):
        lf = "search synth\nsolid(color: #336699).write(o0)\nrender(o0)"
        crlf = lf.replace("\n", "\r\n")
        # Byte offsets differ (CRLF is two characters); positions must not.
        self.assertEqual(located(lf), located(crlf))
        self.assertEqual(lexemes(crlf), [("search", 1, 1), ("synth", 1, 8), ("solid", 2, 1), ("(", 2, 6), ("color", 2, 7),
                                         (":", 2, 12), ("#336699", 2, 14), (")", 2, 21), (".", 2, 22), ("write", 2, 23),
                                         ("(", 2, 28), ("o0", 2, 29), (")", 2, 31), ("render", 3, 1), ("(", 3, 7),
                                         ("o0", 3, 8), (")", 3, 10)])

    def test_crlf_diagnostic_positions(self):
        self.assertEqual(error_at("a\r\n@"), (2, 1))
        self.assertEqual(error_at("search synth\r\nsolid(color: 1).write(o0)\r\n@"), (3, 1))
        self.assertEqual(error_at("// c\r\n@"), (2, 1))

    def test_crlf_compiles_cleanly(self):
        from noisemaker_cpu import renderer
        from noisemaker_cpu.dsl import compile_dsl

        plan = compile_dsl(
            "search synth\r\nsolid(color: #336699).write(o0)\r\nrender(o0)",
            renderer._meta()["effects"],
        )
        self.assertEqual(plan["render_surface"], "o0")
        self.assertEqual([step["kind"] for step in plan["chains"][0]["steps"]], ["effect", "write"])
        self.assertEqual(plan["chains"][0]["steps"][-1]["surface"], "o0")


class CrOnlyIsSingleColumnTest(unittest.TestCase):
    def test_cr_is_not_a_line_break(self):
        self.assertEqual(located("a\rb"), [("identifier", "a", 1, 1), ("identifier", "b", 1, 3), ("eof", "", 1, 4)])

    def test_repeated_cr_keeps_line_one(self):
        self.assertEqual(lexemes("a\rb\rc"), [("a", 1, 1), ("b", 1, 3), ("c", 1, 5)])

    def test_diagnostic_after_cr_stays_on_line_one(self):
        self.assertEqual(error_at("a\r@"), (1, 3))
        self.assertEqual(located("a\rb")[1], ("identifier", "b", 1, 3))

    def test_line_comment_after_cr_runs_to_eof(self):
        # A // comment consumes everything up to a LF, never up to a CR.
        self.assertEqual(located("// note\ra"), [("eof", "", 1, 10)])
        self.assertEqual(located("a // note\rb"), [("identifier", "a", 1, 1), ("eof", "", 1, 12)])

    def test_line_comment_resumes_on_next_line_after_crlf(self):
        self.assertEqual(lexemes("// note\r\na"), [("a", 2, 1)])

    def test_line_comment_swallows_crlf_terminator_only(self):
        self.assertEqual(lexemes("a // x\r\nb"), [("a", 1, 1), ("b", 2, 1)])


class EscapedCrLfTest(unittest.TestCase):
    def test_escaped_lf_stays_in_the_string(self):
        # "\\" + LF is one escaped, literal LF inside the quoted string: the
        # string closes at the final quote, and its trailing position lands on
        # line 2 (the LF advanced exactly one line).
        self.assertEqual(located("'a\\\nb'"), [("string", "a\\\nb", 1, 1), ("eof", "", 2, 3)])

    def test_escaped_crlf_in_quoted_string_is_one_continuation(self):
        # "\\" + CRLF is a single line continuation: all three characters stay
        # in the value and the string keeps going on the next line.
        self.assertEqual(located("'a\\\r\nb'"),
                         [("string", "a\\\r\nb", 1, 1), ("eof", "", 2, 3)])

    def test_escaped_cr_inside_quoted_string_keeps_following_tokens_located(self):
        # CR alone never ends a quoted string; the token's own location and the
        # next token after it stay on line 1 with columns advanced by the CR.
        tokens = located("'a\\\rb' c")
        self.assertEqual(tokens[0], ("string", "a\\\rb", 1, 1))
        self.assertEqual(tokens[1], ("identifier", "c", 1, 8))

    def test_single_quoted_escaped_lf_keeps_following_tokens_located(self):
        # "\\" + LF is consumed verbatim and still advances the line once; the
        # string ends at the next quote and the following "'b'" is a token.
        tokens = located("'a\\\n'b\n")
        self.assertEqual(tokens[0], ("string", "a\\\n", 1, 1))
        self.assertEqual(tokens[1], ("identifier", "b", 2, 2))
        self.assertEqual(tokens[2], ("eof", "", 3, 1))

    def test_triple_quoted_crlf_keeps_following_tokens_located(self):
        tokens = located('"""a\r\nb""" c')
        self.assertEqual(tokens[0], ("string", "a\r\nb", 1, 1))
        self.assertEqual(tokens[1], ("identifier", "c", 2, 6))
        self.assertEqual(tokens[2], ("eof", "", 2, 7))

    def test_no_arrow_token_in_this_port(self):
        # The port lexer defines no arrow token: "=>" is "=" then a location
        # error for ">", and a CRLF before it does not shift that diagnostic.
        self.assertEqual(error_at("=>"), (1, 2))
        self.assertEqual(error_at("a\r\n=> b"), (2, 2))


class BlockCommentTest(unittest.TestCase):
    def test_block_comment_cr_counts_a_column(self):
        self.assertEqual(lexemes("/*a\rb*/c"), [("c", 1, 8)])

    def test_block_comment_crlf_advances_a_line(self):
        self.assertEqual(lexemes("/*a\r\nb*/c"), [("c", 2, 4)])


if __name__ == "__main__":
    unittest.main()
