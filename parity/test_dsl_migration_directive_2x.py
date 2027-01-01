"""Migration directive contract for the 2.x DSL parser.

Pins the ``migration <revision>`` header directive against the canonical
noisemaker 2.x grammar:

* it is a directive only when ``migration`` is not followed by ``(`` or ``.``
  (so ``migration()`` / ``migration.foo`` stay ordinary statements);
* revisions are whole integers 1..4294967295, with optional trailing
  semicolons and comments allowed between the keyword and the revision;
* the guards fire in a fixed order: duplicate, then after other statements,
  then before ``search``, then invalid revision -- every one a P013 located
  ``DslError``.

Stdlib unittest only; no pytest, no reference checkout.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl  # noqa: E402
from noisemaker_cpu.dsl.error import DslError  # noqa: E402
from noisemaker_cpu.dsl.parser import parse_dsl  # noqa: E402
from noisemaker_cpu.renderer import _meta  # noqa: E402

EFFECTS = _meta()["effects"]

DUPLICATE = "Only one migration directive is allowed per program"
PLACEMENT = "'migration' directive must appear before other statements"
AFTER_SEARCH = "'migration' directive must follow the search directive"
BAD_REVISION = "The migration revision must be a whole number from 1 to 4294967295"


def _accept(source):
    ast = parse_dsl(source)
    plan = compile_dsl(source + "solid().write(o0)\nrender(o0)\n", EFFECTS)
    return ast["migration"]["value"], plan["migration"]


class _Rejects(unittest.TestCase):
    def assert_p013(self, source, message, line, column):
        with self.assertRaises(DslError) as ctx:
            parse_dsl(source)
        error = ctx.exception
        self.assertEqual(error.code, "P013")
        self.assertEqual(str(error), f"{error.source_name}:{line}:{column}: {message}")
        self.assertEqual((error.line, error.column), (line, column))
        self.assertIsInstance(error, SyntaxError)
        return error


class DirectiveRecognitionTests(_Rejects):
    def test_valid_revisions_reach_the_plan(self):
        for revision in (1, 42, 4294967295):
            with self.subTest(revision=revision):
                self.assertEqual(
                    _accept(f"search synth\nmigration {revision}\n"),
                    (revision, revision),
                )

    def test_optional_trailing_semicolons_are_consumed(self):
        self.assertEqual(_accept("search synth\nmigration 42;;;\n"), (42, 42))
        self.assertEqual(_accept("search synth\nmigration 42;\n"), (42, 42))

    def test_comments_between_keyword_and_revision_are_skipped(self):
        self.assertEqual(_accept("search synth\nmigration /* rev */ 5\n"), (5, 5))
        self.assertEqual(_accept("search synth\nmigration // rev\n7\n"), (7, 7))

    def test_revision_may_follow_on_the_next_line(self):
        self.assertEqual(_accept("search synth\nmigration\n7\n"), (7, 7))

    def test_migration_call_is_not_a_directive(self):
        for source in ("search synth\nmigration()\n", "search synth\nmigration /* c */ (o0)\n"):
            with self.subTest(source=source):
                self.assertIsNone(parse_dsl(source)["migration"])

    def test_migration_member_access_is_not_a_directive(self):
        with self.assertRaises(DslError) as ctx:
            parse_dsl("search synth\nmigration.foo\n")
        self.assertNotEqual(ctx.exception.code, "P013")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 10))

    def test_dotted_or_called_forms_are_not_reported_as_bad_revisions(self):
        for source in ("migration.\n", "migration /* c */ .foo\n"):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    parse_dsl(source)
                self.assertNotIn(BAD_REVISION, str(ctx.exception))


class GuardOrderTests(_Rejects):
    def test_duplicate_beats_invalid_revision_and_placement(self):
        for source, line in (
            ("search synth\nmigration 1\nmigration 0\n", 3),
            ("search synth\nmigration 1\nsolid().write(o0)\nmigration 0\n", 4),
        ):
            with self.subTest(source=source):
                self.assert_p013(source, DUPLICATE, line, 1)

    def test_placement_beats_invalid_revision_and_missing_search(self):
        self.assert_p013("solid().write(o0)\nmigration 0\n", PLACEMENT, 2, 1)

    def test_missing_search_precedes_revision_validation(self):
        self.assert_p013("migration 0\n", AFTER_SEARCH, 1, 1)
        self.assert_p013("migration 1\nsearch synth\n", AFTER_SEARCH, 1, 1)

    def test_invalid_revisions_point_at_the_value_token(self):
        for literal in ("0", "-1", "4294967296", "1.5", "abc", "+1", "0x10"):
            with self.subTest(literal=literal):
                self.assert_p013(
                    f"search synth\nmigration {literal}\n", BAD_REVISION, 2, 11
                )

    def test_in_range_decimal_digits_still_reach_the_plan(self):
        # Positive control: the guard reads decimal digits, so a plain digit
        # run in range is a valid revision under the split grammar too.
        self.assertEqual(_accept("search synth\nmigration 1000\n"), (1000, 1000))

    def test_split_exponent_suffix_is_a_syntax_error_not_a_revision_guard(self):
        # `1e3` is no longer one literal: the number ends at `1` and `e3` is a
        # suffix identifier, so the statement is malformed before the revision
        # guard runs. The guard on decimal digits is unchanged (see above).
        with self.assertRaises(DslError) as ctx:
            parse_dsl("search synth\nmigration 1e3\n")
        error = ctx.exception
        self.assertIsNone(error.code)
        self.assertEqual((error.line, error.column), (3, 1))
        self.assertIn('Expected "("', str(error))

    def test_missing_revision_is_reported_at_the_eof_token(self):
        for source in ("search synth\nmigration\n", "search synth\nmigration /* c */\n"):
            with self.subTest(source=source):
                self.assert_p013(source, BAD_REVISION, 3, 1)

    def test_guard_errors_do_not_leak_into_a_second_parse(self):
        self.assert_p013("migration 0\n", AFTER_SEARCH, 1, 1)
        self.assertEqual(_accept("search synth\nmigration 3\n"), (3, 3))


if __name__ == "__main__":
    unittest.main()
