"""Escaped quotes and unterminated strings in the 2.x DSL front-end.

Escapes are preserved verbatim (no decoding, no backslash removal): a backslash
and the character after it both stay part of the token, so `\\"` never closes a
quoted string and `\\\\` is two literal backslashes. An unterminated string —
end of input or an unescaped newline — is a non-crashing DslError pointing at
the opening quote.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import compile_dsl, parse_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.tokenizer import tokenize_dsl
from noisemaker_cpu.renderer import _meta

BS = "\\"  # one literal backslash
Q = '"'


def tokens(source):
    return [t for t in tokenize_dsl(source) if t["type"] != "eof"]


class EscapedQuoteTest(unittest.TestCase):
    def test_escaped_double_quote_stays_in_the_string(self):
        found = tokens(Q + "say " + BS + Q + "hi" + BS + Q + Q)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["type"], "string")
        self.assertEqual(found[0]["value"], "say " + BS + Q + "hi" + BS + Q)
        self.assertEqual(found[0]["lexeme"], found[0]["value"])
        self.assertEqual((found[0]["line"], found[0]["column"]), (1, 1))

    def test_escaped_quote_does_not_swallow_following_tokens(self):
        found = tokens(Q + "a" + BS + Q + "b" + Q + " x")
        self.assertEqual([t["type"] for t in found], ["string", "identifier"])
        self.assertEqual((found[1]["lexeme"], found[1]["column"]), ("x", 8))

    def test_escaped_backslash_pair_survives(self):
        found = tokens(Q + "c:" + BS + BS + "tmp" + Q)
        self.assertEqual(found[0]["value"], "c:" + BS + BS + "tmp")
        self.assertEqual(found[0]["lexeme"], "c:" + BS + BS + "tmp")

    def test_escaped_apostrophe_in_single_quoted(self):
        found = tokens("'it" + BS + "'s'")
        self.assertEqual(found[0]["value"], "it" + BS + "'s")
        self.assertEqual(len(found), 1)

    def test_triple_quoted_string_keeps_escaped_quote(self):
        src = Q * 3 + "a " + BS + Q + "b" + Q * 3
        self.assertEqual(tokens(src)[0]["value"], "a " + BS + Q + "b")

    def test_triple_quoted_escaped_quote_at_the_end(self):
        src = Q * 3 + "a" + BS + Q + Q * 3
        found = tokens(src)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["value"], "a" + BS + Q)
        self.assertEqual(found[0]["lexeme"], "a" + BS + Q)

    def test_triple_quoted_escaped_backslash_before_the_delimiter(self):
        src = Q * 3 + "a" + BS + BS + Q * 3
        self.assertEqual(tokens(src)[0]["value"], "a" + BS + BS)

    def test_triple_quoted_escaped_delimiter_then_closing(self):
        src = Q * 3 + "a " + BS + Q * 3 + "b" + Q * 3
        self.assertEqual(tokens(src)[0]["value"], "a " + BS + Q + Q + Q + "b")

    def test_triple_quoted_trailing_backslash_at_eof(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("x\n  " + Q * 3 + "abc" + BS)
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 3))
        self.assertEqual(str(ctx.exception), "<dsl>:2:3: Unterminated triple-quoted string")

    def test_triple_quoted_escaped_quote_argument_reaches_the_parser(self):
        raw = "say " + BS + Q + "hi" + BS + Q
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q * 3 + raw + Q * 3 + ").write(o0)\n"
            "render(o0)"
        )
        ast = parse_dsl(source)
        arg = ast["chains"][0]["calls"][1]["args"][0]
        self.assertEqual((arg["name"], arg["value"]), ("text", raw))


class ParsedArgumentTest(unittest.TestCase):
    def test_text_parameter_keeps_escaped_quotes(self):
        raw = "say " + BS + Q + "hi" + BS + Q + " and " + BS + BS + " end"
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q + raw + Q + ").write(o0)\n"
            "render(o0)"
        )
        ast = parse_dsl(source)
        arg = ast["chains"][0]["calls"][1]["args"][0]
        self.assertEqual((arg["name"], arg["value"]), ("text", raw))
        self.assertEqual((arg["loc"]["line"], arg["loc"]["column"]), (2, 34))

    def test_compiled_plan_keeps_escaped_text_verbatim(self):
        raw = "c:" + BS + BS + "tmp" + BS + Q + "x"
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q + raw + Q + ").write(o0)\n"
            "render(o0)"
        )
        plan = compile_dsl(source, _meta()["effects"])
        self.assertEqual(plan["chains"][0]["steps"][1]["params"]["text"], raw)

    def test_escaped_quote_does_not_start_a_comment_or_chain(self):
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q + BS + Q + Q + ").write(o0)\n"
            "render(o0)"
        )
        plan = compile_dsl(source, _meta()["effects"])
        self.assertEqual([s["kind"] for s in plan["chains"][0]["steps"]], ["effect", "effect", "write"])


class UnterminatedStringTest(unittest.TestCase):
    def diagnose(self, source):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl(source)
        error = ctx.exception
        self.assertIsInstance(error, SyntaxError)
        self.assertIn("Unterminated string", str(error))
        self.assertGreaterEqual(error.line, 1)
        self.assertGreaterEqual(error.column, 1)
        return error

    def test_unterminated_at_eof_points_at_opening_quote(self):
        error = self.diagnose("x\n  " + Q + "abc")
        self.assertEqual((error.line, error.column), (2, 3))
        self.assertEqual(str(error), "<dsl>:2:3: Unterminated string")

    def test_unterminated_after_escaped_quote_at_eof(self):
        error = self.diagnose('y\n let a = "abc' + BS + Q)
        self.assertEqual((error.line, error.column), (2, 10))

    def test_unterminated_trailing_backslash_at_eof(self):
        self.assertEqual(self.diagnose("  'abc" + BS).column, 3)

    def test_unescaped_newline_ends_the_string(self):
        error = self.diagnose('x\n  "a' + "\n" + 'b"')
        self.assertEqual((error.line, error.column), (2, 3))

    def test_unescaped_crlf_is_passed_over_as_a_continuation(self):
        self.assertEqual(tokens("'a" + BS + "\r\nb'")[0]["value"], "a" + BS + "\r\nb")

    def test_unterminated_triple_quoted_at_eof(self):
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl(Q * 3 + "abc")
        error = ctx.exception
        self.assertEqual((error.line, error.column), (1, 1))
        self.assertEqual(str(error), "<dsl>:1:1: Unterminated triple-quoted string")

    def test_parser_surfaces_the_diagnostic_without_crashing(self):
        source = (
            "search synth, filter\n"
            "solid(color: #336699).text(text: " + Q + "abc).write(o0)\n"
            "render(o0)"
        )
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 34))
        self.assertIn("Unterminated string", str(ctx.exception))

    def test_escaped_lf_does_not_end_the_string(self):
        found = tokens('"a' + BS + "\n" + 'b"')
        self.assertEqual(found[0]["value"], "a" + BS + "\n" + "b")
        self.assertEqual(len(found), 1)


if __name__ == "__main__":
    unittest.main()
