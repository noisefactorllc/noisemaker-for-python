"""``subchain(...) { ... }`` argument, body and diagnostic contract (2.x DSL).

Pinned from ``parse_dsl`` in this checkout, matching the canonical 2.x rules
(``shaders/src/lang/parser.js`` — ``parseSubchain``):

* a positional name (``subchain("finish")``) and the keyword form
  (``subchain(name: "n", id: "i")``) both parse into one ``Subchain`` node;
* a trailing comma is accepted for keyword arguments only — the positional form
  ``subchain("n",)`` is rejected at the comma with ``Expected ")"``;
* comments may sit around the key, the colon, the value, the separating commas
  and between body elements;
* the chain continues after the body (``.subchain(...) { ... }.invert()``);
* unknown keys are discarded (P008) and a repeated ``name``/``id`` binds the
  last value (P009) without an error;
* a missing comma between keyword arguments (P010) is non-fatal: both
  arguments bind and parsing continues, exactly like the canonical
  ``reportArgIssue`` warning path;
* hard errors (P006 unless noted): a non-string argument value, an empty body,
  a body call without its leading ``.``, and an unclosed ``{`` (also reported as
  ``Expected "."``);
* a value in positional position — a numeral (``subchain(1)``) or a quoted
  string after keyword arguments (``subchain(name: "a", "b")``) — is an
  unexpected token, so it is blamed as ``Expected ")"`` at that value and is
  never routed through the ``Subchain name and id must be strings`` branch;

Diagnostic codes: this port raises parser-level errors with ``code is None``
here; the ``P00x`` labels belong to the JS engine and only line, column and
message are observable, so those are pinned.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl  # noqa: E402
from noisemaker_cpu.renderer import _meta  # noqa: E402

_HEADER = "search synth\n"
_FOOTER = "\nrender(o0)\n"


def _program(body):
    return _HEADER + body + _FOOTER


def _subchain(source):
    """Return the single Subchain node of a program's first chain."""
    ast = parse_dsl(_program(source))
    found = [
        call
        for chain in ast["chains"]
        for call in chain.get("calls") or ()
        if isinstance(call, dict) and call.get("kind") == "Subchain"
    ]
    if len(found) != 1:
        raise AssertionError("expected one Subchain, got %d" % (len(found),))
    return found[0]


def _raises(source):
    try:
        parse_dsl(_program(source))
    except DslError as error:
        return error
    raise AssertionError("expected DslError from %r" % (source,))


def _raw_raises(source):
    """Raise-then-inspect helper for sources that must not gain the footer."""
    try:
        parse_dsl(source)
    except DslError as error:
        return error
    raise AssertionError("expected DslError from %r" % (source,))


def _position(source, marker):
    """Line/column of ``marker``'s first character, derived from its index."""
    index = source.index(marker)
    before = source[:index]
    return before.count("\n") + 1, index - before.rfind("\n")


def _end_position(source):
    """Line/column just past the last character — where EOF sits."""
    return source.count("\n") + 1, len(source) - source.rfind("\n")


class SubchainAcceptedFormsTest(unittest.TestCase):
    def test_positional_name_with_two_body_calls(self):
        node = _subchain(
            'solid(color: #36a).subchain("finish") { .invert() .posterize(levels: 3) }'
        )
        self.assertEqual(node["name"], "finish")
        self.assertIsNone(node["id"])
        self.assertEqual([call["name"] for call in node["body"]], ["invert", "posterize"])

    def test_keyword_name_and_id(self):
        node = _subchain('solid(color: #36a).subchain(name: "n", id: "i") { .invert() }')
        self.assertEqual((node["name"], node["id"]), ("n", "i"))

    def test_keyword_arguments_in_reverse_order(self):
        node = _subchain('solid(color: #36a).subchain(id: "i", name: "n") { .invert() }')
        self.assertEqual((node["name"], node["id"]), ("n", "i"))

    def test_trailing_comma_after_keyword_arguments_is_allowed(self):
        node = _subchain('solid(color: #36a).subchain(name: "n", id: "i",) { .invert() }')
        self.assertEqual((node["name"], node["id"]), ("n", "i"))
        single = _subchain('solid(color: #36a).subchain(name: "n",) { .invert() }')
        self.assertEqual(single["name"], "n")

    def test_comments_around_keys_colons_commas_and_body_elements(self):
        source = (
            'solid(color: #36a).subchain(name /*k*/ : /*c*/ "n" /*v*/ , /*,*/ '
            "id // line comment\n"
            ': "i") { /*open*/ .invert() /*between*/ .posterize(levels: 2) /*close*/ }'
        )
        node = _subchain(source)
        self.assertEqual((node["name"], node["id"]), ("n", "i"))
        self.assertEqual([call["name"] for call in node["body"]], ["invert", "posterize"])

    def test_chain_continues_after_the_body(self):
        ast = parse_dsl(_program('solid(color: #36a).subchain("n") { .invert() }.invert().write(o0)'))
        calls = ast["chains"][0]["calls"]
        self.assertEqual([call["kind"] for call in calls], ["Call", "Subchain", "Call", "Call"])
        self.assertEqual([call.get("name") for call in calls], ["solid", "n", "invert", "write"])

    def test_body_calls_compile_into_the_enclosing_chain(self):
        source = "search synth, filter\n" + (
            'solid(color: #36a).subchain("n") { .invert() .posterize(levels: 3) }.write(o0)'
        ) + _FOOTER
        steps = compile_dsl(source, _meta()["effects"])["chains"][0]["steps"]
        self.assertEqual(
            [step.get("effect_id") or step["kind"] for step in steps],
            ["synth/solid", "filter/invert", "filter/posterize", "write"],
        )


class SubchainArgumentDiagnosticsTest(unittest.TestCase):
    def test_unknown_key_is_discarded(self):
        node = _subchain('solid(color: #36a).subchain(bogus: "x", name: "n") { .invert() }')
        self.assertEqual((node["name"], node["id"]), ("n", None))
        self.assertEqual(sorted(node), ["body", "id", "kind", "loc", "name"])
        only_unknown = _subchain('solid(color: #36a).subchain(id: "i", bogus: "x") { .invert() }')
        self.assertEqual((only_unknown["name"], only_unknown["id"]), (None, "i"))

    def test_duplicate_name_and_id_bind_the_last_value(self):
        node = _subchain('solid(color: #36a).subchain(name: "a", name: "b") { .invert() }')
        self.assertEqual(node["name"], "b")
        ids = _subchain('solid(color: #36a).subchain(id: "a", id: "b") { .invert() }')
        self.assertEqual(ids["id"], "b")

    def test_missing_comma_between_keyword_arguments_is_not_fatal(self):
        # Canonical P010: a warning only, both arguments still bind.
        node = _subchain('solid(color: #36a).subchain(name: "a" id: "b") { .invert() }')
        self.assertEqual((node["name"], node["id"]), ("a", "b"))
        self.assertEqual([call["name"] for call in node["body"]], ["invert"])
        # Also when a comment sits where the comma should have been.
        commented = _subchain(
            'solid(color: #36a).subchain(name: "a" /*c*/ id: "b") { .invert() }'
        )
        self.assertEqual((commented["name"], commented["id"]), ("a", "b"))

    def test_missing_comma_keeps_the_chain_parsing(self):
        ast = parse_dsl(
            _program('solid(color: #36a).subchain(name: "a" id: "b") { .invert() }.invert().write(o0)')
        )
        calls = ast["chains"][0]["calls"]
        self.assertEqual([call["kind"] for call in calls], ["Call", "Subchain", "Call", "Call"])

    def test_empty_argument_list_binds_nothing(self):
        node = _subchain('solid(color: #36a).subchain() { .invert() }')
        self.assertEqual((node["name"], node["id"]), (None, None))


class SubchainHardErrorTest(unittest.TestCase):
    def test_non_string_keyword_value(self):
        error = _raises('solid(color: #36a).subchain(name: 123) { .invert() }')
        self.assertEqual((error.line, error.column), (2, 35))
        self.assertEqual(str(error), "<dsl>:2:35: Subchain name and id must be strings")

    def test_non_string_id_value(self):
        error = _raises('solid(color: #36a).subchain(id: true) { .invert() }')
        self.assertEqual((error.line, error.column), (2, 33))

    def test_positional_trailing_comma_is_rejected(self):
        error = _raises('solid(color: #36a).subchain("n",) { .invert() }')
        self.assertEqual((error.line, error.column), (2, 32))
        self.assertEqual(str(error), '<dsl>:2:32: Expected ")"')

    def test_positional_name_cannot_be_followed_by_keyword_args(self):
        error = _raises('solid(color: #36a).subchain("n", id: "i") { .invert() }')
        self.assertEqual((error.line, error.column), (2, 32))
        self.assertEqual(str(error), '<dsl>:2:32: Expected ")"')

    def test_value_followed_by_bare_word(self):
        error = _raises('solid(color: #36a).subchain(name: "a" bogus) { .invert() }')
        self.assertEqual((error.line, error.column), (2, 39))
        self.assertEqual(str(error), '<dsl>:2:39: Expected ")"')

    def test_numeric_positional_argument_is_rejected_at_the_number(self):
        # A numeral is not a string value and not a `key:` pair, so the
        # positional branch never runs: the closing-parenthesis diagnostic
        # blames the number, exactly like the JS parser's `Expected ")"`.
        error = _raises('solid(color: #36a).subchain(1) { .invert() }')
        self.assertEqual((error.line, error.column), (2, 29))
        self.assertEqual(str(error), '<dsl>:2:29: Expected ")"')
        # Negative and fractional numerals are single value tokens, so their
        # diagnostic sits on the same column as the bare number.
        for source in ('subchain(-1)', 'subchain(1.5)'):
            with self.subTest(source=source):
                error = _raises('solid(color: #36a).' + source + ' { .invert() }')
                self.assertEqual((error.line, error.column), (2, 29))
                self.assertEqual(str(error), '<dsl>:2:29: Expected ")"')

    def test_quoted_value_after_keyword_arguments_is_rejected_at_the_value(self):
        # Reverse ordering of `test_positional_name_cannot_be_followed_by_keyword_args`:
        # the quoted string lands where a keyword or `)` is required, so it is
        # blamed at the string, not with the string-value message.
        error = _raises('solid(color: #36a).subchain(name: "a", "b") { .invert() }')
        self.assertEqual((error.line, error.column), (2, 40))
        self.assertEqual(str(error), '<dsl>:2:40: Expected ")"')
        numeric = _raises('solid(color: #36a).subchain(name: "a", 7) { .invert() }')
        self.assertEqual((numeric.line, numeric.column), (2, 40))
        self.assertEqual(str(numeric), '<dsl>:2:40: Expected ")"')
        other_key = _raises('solid(color: #36a).subchain(id: "i", "b") { .invert() }')
        self.assertEqual((other_key.line, other_key.column), (2, 38))
        self.assertEqual(str(other_key), '<dsl>:2:38: Expected ")"')

    def test_body_call_missing_leading_dot(self):
        error = _raises('solid(color: #36a).subchain("n") { bloom() }')
        self.assertEqual((error.line, error.column), (2, 36))
        self.assertEqual(str(error), '<dsl>:2:36: Expected "."')

    def test_empty_body_is_rejected(self):
        error = _raises('solid(color: #36a).subchain("n") {}')
        self.assertEqual((error.line, error.column), (2, 35))
        self.assertEqual(str(error), '<dsl>:2:35: Expected "."')
        spaced = _raises('solid(color: #36a).subchain("n") {   }')
        self.assertEqual((spaced.line, spaced.column), (2, 38))
        commented = _raises('solid(color: #36a).subchain("n") { /*c*/ }')
        self.assertEqual((commented.line, commented.column), (2, 42))

    def test_missing_opening_brace(self):
        error = _raises('solid(color: #36a).subchain("n").invert().write(o0)')
        self.assertEqual((error.line, error.column), (2, 33))
        self.assertEqual(str(error), '<dsl>:2:33: Expected "{"')
        # Whitespace before the next `.` is the same missing brace.
        spaced = _raises('solid(color: #36a).subchain(name: "n") .invert()')
        self.assertEqual((spaced.line, spaced.column), (2, 40))


class SubchainUnclosedDelimiterTest(unittest.TestCase):
    def test_unclosed_paren(self):
        error = _raises('solid(color: #36a).subchain(name: "a"')
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertEqual(str(error), '<dsl>:3:1: Expected ")"')

    def test_unclosed_brace_after_body_call(self):
        error = _raises('solid(color: #36a).subchain("n") { .invert()')
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertEqual(str(error), '<dsl>:3:1: Expected "."')

    def test_unclosed_brace_after_two_body_calls(self):
        error = _raises('solid(color: #36a).subchain("n") { .invert() .invert()')
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertEqual(str(error), '<dsl>:3:1: Expected "."')

    def test_bare_brace_then_eof(self):
        error = _raises('solid(color: #36a).subchain("n") {')
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertEqual(str(error), '<dsl>:3:1: Expected "."')

    def test_trailing_comment_then_eof(self):
        error = _raises('solid(color: #36a).subchain("n") { .invert() // trailing')
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertEqual(str(error), '<dsl>:3:1: Expected "."')


class SubchainUnclosedParenLocationTest(unittest.TestCase):
    """Where ``Expected ")"`` lands when ``(` is not closed before a body/EOF.

    Line 1 is ``search synth`` and line 2 opens the chain with no implicit
    footer, so the reported position is the source's own geometry.
    """

    PREFIX = 'read(o0).subchain(name: "a", id: "b"'

    def _source(self, tail):
        return "search synth\n" + self.PREFIX + tail

    def test_bare_eof_reports_past_the_last_argument(self):
        source = self._source("")
        self.assertFalse(source.endswith("\n"))
        self.assertEqual(source.count("\n"), 1)
        error = _raw_raises(source)
        line, column = _end_position(source)
        self.assertEqual((line, column), (2, len(self.PREFIX) + 1))
        self.assertEqual((error.line, error.column), (line, column))
        self.assertEqual(str(error), '<dsl>:2:%d: Expected ")"' % (len(self.PREFIX) + 1,))

    def test_line_comment_then_body_blames_the_brace(self):
        source = self._source(" // tail\n{ .blur() }")
        error = _raw_raises(source)
        self.assertEqual((error.line, error.column), _position(source, "{ .blur() }"))
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertEqual(str(error), '<dsl>:3:1: Expected ")"')

    def test_block_comment_then_body_blames_the_brace(self):
        source = self._source(" /*x*/ { .blur() }")
        error = _raw_raises(source)
        self.assertEqual((error.line, error.column), _position(source, "{ .blur() }"))
        self.assertEqual((error.line, error.column), (2, 44))
        self.assertEqual(str(error), '<dsl>:2:44: Expected ")"')

    def test_closed_paren_same_arguments_and_body_parses(self):
        node = _subchain('read(o0).subchain(name: "a", id: "b") { .blur() }')
        self.assertEqual((node["name"], node["id"]), ("a", "b"))
        self.assertEqual([call["name"] for call in node["body"]], ["blur"])


def _index_position(source, index):
    """Line/column of a character index, using the tokenizer's own duties."""
    before = source[:index]
    return before.count("\n") + 1, index - before.rfind("\n")


def _after_comments(source, start):
    """Scan ``source`` from ``start`` the way the lexer classifies trivia.

    Returns ``(first_comment, trailing_token)``: the index of the first comment
    opener, and the index of the first character that is neither whitespace nor
    inside a comment (``None`` when the tail ends after comments). Comment
    markers are recognised only outside ``start``.., which callers place just
    past the last argument token, so literal text is never rescanned.
    """
    index, length = start, len(source)
    first = None
    while index < length:
        char = source[index]
        if char.isspace():
            index += 1
            continue
        if source.startswith("//", index):
            if first is None:
                first = index
            while index < length and source[index] != "\n":
                index += 1
            continue
        if source.startswith("/*", index):
            if first is None:
                first = index
            close = source.find("*/", index + 2)
            index = length if close < 0 else close + 2
            continue
        return first, index
    return first, None


class SubchainUnclosedParenTrailingCommentTest(unittest.TestCase):
    """``Expected ")"`` for a ``subchain(`` left open by only comments.

    Line 1 is ``search synth`` and line 2 holds the chain, so every reported
    position is the source's own geometry. The contract, restated: a tail of
    nothing but whitespace and comments reports at the *first* comment opener;
    a tail that reaches another token reports at that token; an empty or
    whitespace-only tail keeps the ``eof`` position.

    Expected positions are derived from the input by ``_after_comments``, never
    hardcoded, so a parser that blames EOF (or a later comment) fails here.
    """

    PREFIX = 'read(o0).subchain(name: "a", id: "b"'
    _header = "search synth\n"

    def _source(self, tail, prefix=None):
        return self._header + (prefix or self.PREFIX) + tail

    def _assert_location(self, tail, prefix=None):
        prefix = prefix or self.PREFIX
        source = self._source(tail, prefix)
        comment, token = _after_comments(source, len(self._header) + len(prefix))
        if token is not None:
            expected, why = token, "the first non-comment token"
        elif comment is not None:
            expected, why = comment, "the first trailing comment opener"
        else:
            expected, why = len(source), "the eof position"
        error = _raw_raises(source)
        self.assertEqual(
            (error.line, error.column),
            _index_position(source, expected),
            "expected blame at %s for tail %r" % (why, tail),
        )
        self.assertEqual(
            str(error),
            '<dsl>:%d:%d: Expected ")"' % _index_position(source, expected),
        )
        return source, error, comment, token

    def test_bare_eof_reports_the_eof_position(self):
        source, error, comment, token = self._assert_location("")
        self.assertIsNone(comment)
        self.assertIsNone(token)
        self.assertEqual((error.line, error.column), _end_position(source))

    def test_whitespace_only_tail_reports_the_eof_position(self):
        source, error, _, _ = self._assert_location("   ")
        self.assertEqual((error.line, error.column), _end_position(source))

    def test_line_comment_at_eof_reports_its_opener(self):
        source, error, comment, token = self._assert_location(" // tail")
        self.assertIsNone(token)
        self.assertEqual((error.line, error.column), _position(source, "// tail"))
        self.assertEqual((error.line, error.column), (2, 38))
        self.assertNotEqual((error.line, error.column), _end_position(source))

    def test_line_comment_before_final_newline_reports_its_opener(self):
        source, error, _, _ = self._assert_location(" // tail\n")
        self.assertEqual((error.line, error.column), (2, 38))
        self.assertNotEqual((error.line, error.column), _end_position(source))
        self.assertEqual(_end_position(source), (3, 1))

    def test_block_comment_at_eof_reports_its_opener(self):
        source, error, _, _ = self._assert_location(" /* tail */")
        self.assertEqual((error.line, error.column), _position(source, "/* tail */"))
        self.assertEqual((error.line, error.column), (2, 38))
        self.assertNotEqual((error.line, error.column), _end_position(source))

    def test_two_block_comments_reports_the_first(self):
        source, error, _, _ = self._assert_location(" /*a*/ /*b*/")
        self.assertEqual((error.line, error.column), _position(source, "/*a*/"))
        self.assertNotEqual((error.line, error.column), _position(source, "/*b*/"))

    def test_two_line_comments_across_a_newline_report_the_first(self):
        source, error, _, _ = self._assert_location(" // a\n// b")
        self.assertEqual((error.line, error.column), _position(source, "// a"))
        self.assertEqual((error.line, error.column), (2, 38))
        self.assertEqual(_position(source, "// b"), (3, 1))
        self.assertNotEqual((error.line, error.column), _position(source, "// b"))

    def test_three_mixed_comments_report_the_first(self):
        for tail, first, later in (
            (" // a\n/*b*/ /*c*/", "// a", "/*b*/"),
            (" /*a*/ // b\n// c", "/*a*/", "// c"),
            (" /*a*/\n\n/*b*/", "/*a*/", "/*b*/"),
        ):
            with self.subTest(tail=tail):
                source, error, _, _ = self._assert_location(tail)
                self.assertEqual((error.line, error.column), _position(source, first))
                self.assertNotEqual((error.line, error.column), _position(source, later))

    def test_comments_then_body_blame_the_brace(self):
        for tail in (" /*a*/ // b\n{ .blur() }", " // a\n/*b*/ /*c*/ { .blur() }"):
            with self.subTest(tail=tail):
                source, error, comment, token = self._assert_location(tail)
                self.assertIsNotNone(comment)
                self.assertEqual((error.line, error.column), _position(source, "{"))
                self.assertEqual(str(error), '<dsl>:%d:%d: Expected ")"'
                                 % _position(source, "{"))

    def test_line_comment_after_a_positional_argument(self):
        source, error, _, _ = self._assert_location(
            " // tail", prefix='read(o0).subchain("n"')
        self.assertEqual((error.line, error.column), _position(source, "// tail"))
        self.assertEqual((error.line, error.column), (2, 23))

    def test_marker_inside_a_literal_is_not_the_blamed_comment(self):
        for prefix, literal_marker, opener in (
            ('read(o0).subchain(name: "a//b", id: "c"', "//b", "// c"),
            ('read(o0).subchain(name: "a/*x*/b", id: "c"', "/*x*/", "/* c */"),
        ):
            with self.subTest(prefix=prefix):
                source, error, _, _ = self._assert_location(" " + opener, prefix=prefix)
                self.assertEqual((error.line, error.column), _position(source, opener))
                # The marker spelled inside the literal is not a comment, so it
                # is never the blamed position even though it comes first.
                self.assertLess(source.index(literal_marker), source.index(opener))
                self.assertNotEqual((error.line, error.column),
                                    _position(source, literal_marker))

    def test_string_literal_ending_in_a_continuation_before_the_comment(self):
        # The last argument's literal ends with a backslash-CRLF continuation,
        # so the argument tokens' raw span is longer than the decoded value.
        # The scanner must start past the literal's real terminator and still
        # blame the `//` opener, not the eof after it.
        prefix = 'read(o0).subchain(name: "a", id: "b\\\r\nc"'
        source, error, comment, token = self._assert_location(" // tail", prefix=prefix)
        self.assertIsNone(token)
        # The continuation's CRLF puts the comment on line 3, column 4.
        self.assertEqual((error.line, error.column), _position(source, "// tail"))
        self.assertEqual((error.line, error.column), (3, 4))
        self.assertNotEqual((error.line, error.column), _end_position(source))

    def test_bare_cr_inside_a_line_comment_does_not_end_it(self):
        # The lexer ends `//` only at a LF, so a bare CR keeps `{ .blur() }`
        # inside the comment: there is no brace token, and the blame is the
        # comment opener rather than a token on the "next" line.
        source, error, comment, token = self._assert_location(" // a\r{ .blur() }")
        self.assertIsNone(token)
        self.assertIsNotNone(comment)
        self.assertEqual((error.line, error.column), _position(source, "// a"))
        self.assertEqual((error.line, error.column), (2, 38))
        self.assertNotEqual((error.line, error.column), _position(source, "{"))
        # The LF-only control does end the comment, so the brace is blamed.
        lf_source, lf_error, _, lf_token = self._assert_location(" // a\n{ .blur() }")
        self.assertIsNotNone(lf_token)
        self.assertEqual((lf_error.line, lf_error.column), (3, 1))

    def test_closed_paren_with_trailing_comments_still_parses(self):
        for tail in (" // tail\n{ .blur() }", " /*a*/ /*b*/ { .blur() }",
                     " { .blur() } // tail", " { .blur() } /* t */",
                     " // a\n// b\n{ .blur() }"):
            with self.subTest(tail=tail):
                node = _subchain('read(o0).subchain(name: "a", id: "b")' + tail)
                self.assertEqual((node["name"], node["id"]), ("a", "b"))
                self.assertEqual([call["name"] for call in node["body"]], ["blur"])


if __name__ == "__main__":
    unittest.main()
