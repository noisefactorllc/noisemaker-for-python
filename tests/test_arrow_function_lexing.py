"""Arrow-body lexing in the 2.x DSL: delimiters, strings, comments.

``scan_arrow()`` in ``src/noisemaker_cpu/dsl/tokenizer.py`` copies an ``=>``
body as opaque source text into one ``FUNC`` token whose ``value`` is the body.
The body ends at a comma, semicolon, newline or closing bracket that sits at
nesting depth zero, and at end of input; ``(``/``[``/``{`` open a level their
own closer must close. Quoted literals and comments are body text, so a comma,
paren or bracket inside one cannot end the body. An empty body -- only
whitespace and comments -- or a body that leaves a delimiter open or
mismatched is the unexpected-character diagnostic L001, reported at the arrow's
``>`` with ``code is None`` like the other unexpected-character sites.

Stdlib unittest only, offline.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import tokenize_dsl  # noqa: E402
from noisemaker_cpu.dsl.error import DslError  # noqa: E402

L001 = 'Unexpected character ">"'


def lex(source):
    return [t for t in tokenize_dsl(source) if t["type"] != "eof"]


def tokens(source):
    return [(t["type"], t["lexeme"], t["line"], t["column"]) for t in lex(source)]


def func(source):
    found = [t for t in lex(source) if t["type"] == "FUNC"]
    assert len(found) == 1, f"expected exactly one FUNC token in {source!r}, got {found}"
    return found[0]


def error_at(source):
    try:
        tokenize_dsl(source)
    except DslError as exc:
        return (exc.line, exc.column, str(exc).split(": ", 1)[-1], exc.code)
    raise AssertionError(f"expected DslError for {source!r}")


class BalancedBodyTest(unittest.TestCase):
    """Nested delimiters stay in one FUNC token; top-level marks end it."""

    def test_nested_call_body_is_one_func_token(self):
        token = func("() => (time * 2 + Math.sin(time))")
        self.assertEqual(token["line"], 1)
        self.assertEqual(token["column"], 4)
        self.assertEqual(token["lexeme"], "=> (time * 2 + Math.sin(time))")
        self.assertEqual(token["value"], "(time * 2 + Math.sin(time))")

    def test_body_stops_cleanly_at_a_top_level_comma(self):
        self.assertEqual(
            tokens("() => (time * 2 + Math.sin(time)), x"),
            [
                ("punctuation", "(", 1, 1),
                ("punctuation", ")", 1, 2),
                ("FUNC", "=> (time * 2 + Math.sin(time))", 1, 4),
                ("punctuation", ",", 1, 34),
                ("identifier", "x", 1, 36),
            ],
        )

    def test_body_stops_cleanly_at_a_top_level_semicolon(self):
        self.assertEqual(
            tokens("() => (time * 2); x"),
            [
                ("punctuation", "(", 1, 1),
                ("punctuation", ")", 1, 2),
                ("FUNC", "=> (time * 2)", 1, 4),
                ("punctuation", ";", 1, 17),
                ("identifier", "x", 1, 19),
            ],
        )

    def test_body_stops_cleanly_at_a_newline(self):
        self.assertEqual(func("() => (time * 2)\nx")["value"], "(time * 2)")
        self.assertEqual(tokens("() => (time * 2)\nx")[-1], ("identifier", "x", 2, 1))

    def test_indexed_array_body_keeps_its_inner_comma(self):
        self.assertEqual(func("() => [1, 2][0]")["value"], "[1, 2][0]")

    def test_body_stops_at_the_closing_paren_of_an_enclosing_call(self):
        self.assertEqual(
            tokens("f(() => (a, b))"),
            [
                ("identifier", "f", 1, 1),
                ("punctuation", "(", 1, 2),
                ("punctuation", "(", 1, 3),
                ("punctuation", ")", 1, 4),
                ("FUNC", "=> (a, b)", 1, 6),
                ("punctuation", ")", 1, 15),
            ],
        )

    def test_nested_brackets_and_index_are_balanced(self):
        self.assertEqual(func("() => [1, [2, 3]][0]")["value"], "[1, [2, 3]][0]")
        self.assertEqual(func("() => f(a)[b]")["value"], "f(a)[b]")

    def test_curly_body_is_balanced(self):
        self.assertEqual(func('() => {"a": 1}')["value"], '{"a": 1}')

    def test_curly_body_hides_inner_comma_and_paren(self):
        self.assertEqual(func('() => {a: "x,y", b: f(1)}')["value"], '{a: "x,y", b: f(1)}')

    def test_func_index_points_at_the_start_of_its_lexeme(self):
        # index and lexeme must agree: index is the "=" the lexeme starts at,
        # not the ">" the L001 diagnostic names.
        for source in ("() => (a, b)", "x = () => 1", "f(\n  () => [1]\n)"):
            token = func(source)
            self.assertEqual(token["index"], source.index(token["lexeme"]), source)


class StringInsideBodyTest(unittest.TestCase):
    """A comma or paren inside a quoted literal never ends the arrow body."""

    def test_quoted_comma_and_paren_stay_in_the_body(self):
        token = func('() => "a,b(c)"')
        self.assertEqual(token["value"], '"a,b(c)"')
        self.assertEqual(tokens('() => "a,b(c)"')[-1][0], "FUNC")

    def test_escaped_quote_hides_its_comma_and_paren(self):
        self.assertEqual(func('() => "a\\"b,(c"')["value"], '"a\\"b,(c"')

    def test_escaped_single_quote_hides_its_comma_and_paren(self):
        self.assertEqual(func("() => 'a\\'b,(c'")["value"], "'a\\'b,(c'")

    def test_quoted_closer_is_not_a_delimiter(self):
        self.assertEqual(func('() => ")" + "("')["value"], '")" + "("')

    def test_single_quoted_body_literal(self):
        self.assertEqual(func("() => 'a,b(c)'")["value"], "'a,b(c)'")

    def test_triple_quoted_body_literal_matching_the_top_level_reader(self):
        self.assertEqual(func('() => """a,b(c)"""')["value"], '"""a,b(c)"""')

    def test_triple_quoted_body_literal_may_span_a_newline(self):
        # The top-level reader accepts a newline inside """; the arrow body
        # must read the same literal, not stop at the first quote.
        self.assertEqual(func('() => """a\nb"""')["value"], '"""a\nb"""')

    def test_triple_quoted_body_hides_an_embedded_quote_and_comma(self):
        # """a"",b""" is one literal: the inner "" is not a closer, so the
        # comma after it is string text and the body must not split there.
        self.assertEqual(func('() => """a"",b"""')["value"], '"""a"",b"""')

    def test_body_stops_after_a_complete_triple_quoted_literal(self):
        # The closer is the third quote; the very next comma is a top-level
        # comma, not part of the literal.
        self.assertEqual(
            tokens('() => """a""","b"'),
            [
                ("punctuation", "(", 1, 1),
                ("punctuation", ")", 1, 2),
                ("FUNC", '=> """a"""', 1, 4),
                ("punctuation", ",", 1, 14),
                ("string", "b", 1, 15),
            ],
        )

    def test_body_stops_at_a_comma_after_the_closing_quote(self):
        self.assertEqual(
            tokens('() => "a,b", x'),
            [
                ("punctuation", "(", 1, 1),
                ("punctuation", ")", 1, 2),
                ("FUNC", '=> "a,b"', 1, 4),
                ("punctuation", ",", 1, 12),
                ("identifier", "x", 1, 14),
            ],
        )


class CommentInsideBodyTest(unittest.TestCase):
    """Comments are body text: a comma or paren inside one cannot end it."""

    def test_block_comment_hides_its_comma(self):
        self.assertEqual(func("() => a /* ,( */ + b")["value"], "a /* ,( */ + b")

    def test_block_comment_hides_a_closing_bracket(self):
        self.assertEqual(func("() => (a /* ) */)")["value"], "(a /* ) */)")

    def test_block_comment_with_newline_stays_in_the_body(self):
        self.assertEqual(func("() => a /* \n,( */ + b")["value"], "a /* \n,( */ + b")

    def test_line_comment_does_not_end_the_body_before_the_newline(self):
        # The body ends at the newline, so the comment is body text up to it.
        self.assertEqual(func("() => a // ,(\nb")["value"], "a // ,(")

    def test_unterminated_block_comment_inside_body_is_l003(self):
        # Reported at the opening '/', the same location the top-level loop
        # uses for the identical diagnostic.
        self.assertEqual(error_at("() => a /* x"), (1, 9, "Unterminated block comment", "L003"))

    def test_crlf_inside_body_leaves_no_stray_cr_in_the_body_text(self):
        # A CRLF ends the body exactly like a LF: the CR belongs to the line
        # break, so the body text must not carry it, and the next token starts
        # line 2 column 1.
        self.assertEqual(tokens("() => a // c\r\nx")[-2:],
                         [("FUNC", "=> a // c", 1, 4), ("identifier", "x", 2, 1)])


class EmptyBodyTest(unittest.TestCase):
    """An arrow with no expression is L001 at the arrow's '>'."""

    def test_empty_body_rejects(self):
        self.assertEqual(error_at("() => "), (1, 5, L001, None))

    def test_whitespace_only_body_rejects(self):
        self.assertEqual(error_at("() =>   \n"), (1, 5, L001, None))

    def test_comment_only_body_rejects(self):
        self.assertEqual(error_at("() => /* c */"), (1, 5, L001, None))

    def test_line_comment_only_body_rejects(self):
        self.assertEqual(error_at("() => // c\n"), (1, 5, L001, None))


class BrokenBodyTest(unittest.TestCase):
    """Unclosed or mismatched delimiters in the body are L001."""

    def test_unclosed_paren_rejects(self):
        self.assertEqual(error_at("() => (time + 1"), (1, 5, L001, None))

    def test_mismatched_bracket_rejects(self):
        self.assertEqual(error_at("() => (time]"), (1, 5, L001, None))

    def test_unclosed_bracket_rejects(self):
        self.assertEqual(error_at("() => [1, 2"), (1, 5, L001, None))

    def test_unclosed_curly_rejects(self):
        self.assertEqual(error_at('() => {"a": 1'), (1, 5, L001, None))

    def test_mismatched_curly_rejects(self):
        self.assertEqual(error_at('() => {"a": 1]'), (1, 5, L001, None))

    def test_mismatched_closer_after_a_nested_body_rejects(self):
        self.assertEqual(error_at("() => f([1, 2)"), (1, 5, L001, None))

    def test_stray_closer_ends_the_body_and_lexes(self):
        # Depth zero: the closer belongs to the enclosing grammar, so the body
        # ends there and the ')' is an ordinary punctuation token.
        self.assertEqual(tokens("() => 1)")[-2:], [("FUNC", "=> 1", 1, 4), ("punctuation", ")", 1, 8)])


if __name__ == "__main__":
    unittest.main()
