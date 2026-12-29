"""Output-surface range parity for the 2.x DSL: o0..o7 in, everything else out.

Pins the canonical 2.x output-surface contract of ``noisemaker_cpu.dsl``:

* the two boundary surfaces ``o0`` and ``o7`` compile cleanly in every DSL
  position (``read`` source, ``write`` target, ``render`` target), and the
  program ``search synth\\nread(o0).write(o7)\\nrender(o7)`` builds a plan whose
  render surface is ``o7``;
* a whole ``o<digits>`` surface outside o0..o7 is refused by the range check at
  the *offending token*, in every position: ``render(o8)`` at 2:8,
  ``read(o99)`` at 2:6 and ``write(o10)`` at 2:16;
* an output-shaped segment after ``.`` (``foo.o0``, ``foo.o7``, ``foo.o8``,
  ``foo.o99``) is never the subject of the range check: all four get the same
  member-shape diagnostic and none mentions the o0..o7 range. (The port's
  member-access grammar itself is pinned by tests/test_dsl_l003_l004_2x.py and
  is untouched here.)
* the other reference families (``s99``, ``vol99``, ``geo99``, ``xyz99``,
  ``vel99``, ``rgba99``, ``mesh99``) stay valid surface/resource tokens: they
  lex as plain identifiers and parse in read, write and member positions.

This port raises ``DslError`` with ``code is None`` for the range diagnostic
(no L004 label is attached anywhere in ``src/``), so the tests pin the located
message text instead of an invented code.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu import renderer  # noqa: E402
from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl, tokenize_dsl  # noqa: E402

SEARCH = "search synth\n"
RANGE = "Surface reference must be o0 through o7"
MEMBER = "Expected enum member"
FAMILIES = ("s99", "vol99", "geo99", "xyz99", "vel99", "rgba99", "mesh99")

BOUNDARY_PROGRAM = "search synth\nread(o0).write(o7)\nrender(o7)"


def _tokens(source):
    return [token for token in tokenize_dsl(source) if token["type"] != "eof"]


def _error(source):
    with unittest.TestCase().assertRaises(DslError) as caught:
        parse_dsl(source)
    return caught.exception


def _effects():
    return renderer._meta()["effects"]


class BoundarySurfacesCompileTest(unittest.TestCase):
    """o0 and o7 are legal output surfaces in read, write and render."""

    def test_boundary_program_parses_and_plans_render_o7(self):
        ast = parse_dsl(BOUNDARY_PROGRAM)
        self.assertEqual(ast["render"]["name"], "o7")
        plan = compile_dsl(BOUNDARY_PROGRAM, _effects())
        self.assertEqual(plan["render_surface"], "o7")

    def test_each_boundary_compiles_in_every_position(self):
        for name in ("o0", "o7"):
            with self.subTest(surface=name):
                for source in (
                    f"{SEARCH}solid(color: #ff0000).write({name})\nrender({name})",
                    f"{SEARCH}solid(color: #ff0000).write({name})\nread({name}).write(o0)\nrender(o0)",
                    f"{SEARCH}solid(color: #ff0000).write({name})\nrender({name})",
                ):
                    compile_dsl(source, _effects())

    def test_whole_range_o0_through_o7_compiles_in_every_position(self):
        for index in range(8):
            name = f"o{index}"
            with self.subTest(surface=name):
                ast = parse_dsl(f"{SEARCH}read({name}).write({name})\nrender({name})")
                self.assertEqual(ast["render"]["name"], name)
                plan = compile_dsl(f"{SEARCH}read({name}).write({name})\nrender({name})", _effects())
                self.assertEqual(plan["render_surface"], name)

    def test_boundaries_lex_as_surface_tokens_at_their_own_position(self):
        tokens = [(token["type"], token["lexeme"], token["line"], token["column"]) for token in _tokens(BOUNDARY_PROGRAM)]
        self.assertEqual(
            tokens,
            [
                ("keyword", "search", 1, 1),
                ("identifier", "synth", 1, 8),
                ("identifier", "read", 2, 1),
                ("punctuation", "(", 2, 5),
                ("surface", "o0", 2, 6),
                ("punctuation", ")", 2, 8),
                ("punctuation", ".", 2, 9),
                ("identifier", "write", 2, 10),
                ("punctuation", "(", 2, 15),
                ("surface", "o7", 2, 16),
                ("punctuation", ")", 2, 18),
                ("keyword", "render", 3, 1),
                ("punctuation", "(", 3, 7),
                ("surface", "o7", 3, 8),
                ("punctuation", ")", 3, 10),
            ],
        )


class OutOfRangePositionTest(unittest.TestCase):
    """o8+ is refused at the offending token, in every DSL position."""

    def test_render_read_and_write_targets_are_each_rejected(self):
        cases = (
            (f"{SEARCH}render(o8)", 2, 8),
            (f"{SEARCH}read(o99).write(o0)", 2, 6),
            (f"{SEARCH}read(o0).write(o10)", 2, 16),
        )
        for source, line, column in cases:
            with self.subTest(source=source):
                error = _error(source)
                self.assertEqual(str(error), f"<dsl>:{line}:{column}: {RANGE}")
                self.assertEqual((error.line, error.column), (line, column))
                self.assertIsNone(error.code)
                self.assertIn(RANGE, str(error))

    def test_boundary_plus_one_is_rejected_in_every_position(self):
        for source, column in (
            (f"{SEARCH}render(o8)", 8),
            (f"{SEARCH}read(o8).write(o0)", 6),
            (f"{SEARCH}write(o8)", 7),
        ):
            with self.subTest(source=source):
                error = _error(source)
                self.assertEqual((error.line, error.column), (2, column))
                self.assertIn(RANGE, str(error))

    def test_long_digit_run_is_a_located_range_error(self):
        # Beyond int()'s string-conversion limit the parser must still raise a
        # located DslError, not a bare ValueError.
        error = _error(f"{SEARCH}render(o{'9' * 4400})")
        self.assertEqual((error.line, error.column), (2, 8))
        self.assertIn(RANGE, str(error))


class MemberSegmentNotRangeCheckedTest(unittest.TestCase):
    """An output-shaped segment after `.` is member access, never a range error."""

    def test_member_segments_lex_as_surface_tokens(self):
        for name in ("o0", "o7", "o8", "o99"):
            with self.subTest(name=name):
                tokens = [(token["type"], token["lexeme"]) for token in _tokens(f"foo.{name}")]
                self.assertEqual(tokens, [("identifier", "foo"), ("punctuation", "."), ("surface", name)])

    def test_member_segments_never_raise_the_range_diagnostic(self):
        for name in ("o0", "o7", "o8", "o99"):
            with self.subTest(name=name):
                error = _error(f"{SEARCH}let value = foo.{name}")
                self.assertNotIn("o0 through o7", str(error))
                # The diagnostic lands on the segment token after the `.`:
                # "let value = foo." is 16 characters, so `oN` starts at 17.
                self.assertEqual((error.line, error.column), (2, 17))
                self.assertEqual(str(error).split(": ", 1)[1], MEMBER)
                self.assertIn(MEMBER, str(error))


class OtherReferenceFamiliesTest(unittest.TestCase):
    """s/vol/geo/xyz/vel/rgba/mesh refs stay plain, valid tokens."""

    def test_families_lex_as_single_identifiers(self):
        for name in FAMILIES:
            with self.subTest(name=name):
                self.assertEqual([(token["type"], token["lexeme"]) for token in _tokens(name)], [("identifier", name)])

    def test_families_are_accepted_as_read_and_write_refs(self):
        for name in FAMILIES:
            with self.subTest(name=name):
                parse_dsl(f"{SEARCH}read({name}).write(o0)\nrender(o0)")
                parse_dsl(f"{SEARCH}noise().write({name})")

    def test_families_are_accepted_as_member_roots_and_segments(self):
        for name in FAMILIES:
            with self.subTest(name=name):
                self.assertEqual(parse_dsl(f"{SEARCH}let a = foo.{name}")["bindings"][0]["value"]["name"], f"foo.{name}")
                self.assertEqual(parse_dsl(f"{SEARCH}let a = {name}.x")["bindings"][0]["value"]["name"], f"{name}.x")


if __name__ == "__main__":
    unittest.main()
