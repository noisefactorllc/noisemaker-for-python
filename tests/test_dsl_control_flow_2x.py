"""`let` bindings and mid-program `search` placement in the 2.x DSL.

Every case here matches the canonical 2.x engine
(``shaders/src/lang/parser.js``, statement/binding contract):

* ``let name = <value>`` binds the value; the RHS may be a literal, a bare
  call (stored as a ``Call``) or a chain (stored as a ``Chain``);
* ``true`` and ``false`` are values, so a boolean RHS is accepted even when it
  sits on the line after the ``=`` (``let flag =\\ntrue``);
* a ``let`` with no right-hand side reports ``Expected expression after "="``
  at the token that would have started the expression -- the following
  statement's first token on a later line, or EOF -- never at the ``=``;
* a non-expression keyword (``render``, ``let``, ``search``, ``subchain``)
  cannot start a right-hand side, on the same line or on a later one, and
  fails the same way at that keyword;
* a second ``search`` is a ``P004`` placement error at the keyword, keeping
  the keyword's own line and column (3:1, and 3:5 when indented).

Stdlib unittest only; no pytest, no reference checkout.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import parse_dsl  # noqa: E402
from noisemaker_cpu.dsl.error import DslError  # noqa: E402

PREFIX = "search synth\n"
BODY = "noise().write(o0)\n"
TAIL = "render(o0)\n"


def _binding(source):
    return parse_dsl(source)["bindings"][0]


def _rejection(source):
    with unittest.TestCase().assertRaises(DslError) as ctx:
        parse_dsl(source)
    return ctx.exception


class LetBindingTest(unittest.TestCase):
    def test_let_binds_a_number(self):
        binding = _binding(PREFIX + "let x = 1\n" + TAIL)
        self.assertEqual((binding["kind"], binding["name"], binding["value"]),
                         ("Binding", "x", 1.0))

    def test_let_binds_a_same_line_boolean(self):
        for source, expected in (("let flag = true\n", True),
                                 ("let flag = false\n", False)):
            with self.subTest(source=source):
                binding = _binding(PREFIX + source + TAIL)
                self.assertEqual((binding["name"], binding["value"]), ("flag", expected))
                self.assertIs(type(binding["value"]), bool)

    def test_let_accepts_a_boolean_on_the_next_line(self):
        # `true`/`false` are values, not statements, so they may follow the
        # `=` on the next line just as a number or a call may.
        for source, expected in (("let flag =\ntrue\n", True),
                                 ("let flag =\nfalse\n", False)):
            with self.subTest(source=source):
                binding = _binding(PREFIX + source + TAIL)
                self.assertEqual((binding["name"], binding["value"]), ("flag", expected))
                self.assertIs(type(binding["value"]), bool)

    def test_let_binds_a_call(self):
        binding = _binding(PREFIX + "let x = noise()\n" + TAIL)
        # A `let` whose RHS is a bare call stores the call itself, not a Chain
        # wrapper.
        self.assertEqual((binding["value"]["kind"], binding["value"]["name"]),
                         ("Call", "noise"))

    def test_let_binds_a_chained_right_hand_side(self):
        binding = _binding(PREFIX + "let x = noise().blur()\n" + TAIL)
        self.assertEqual(binding["value"]["kind"], "Chain")
        self.assertEqual([call["name"] for call in binding["value"]["calls"]],
                         ["noise", "blur"])

    def test_let_keeps_a_multiline_call_untouched(self):
        binding = _binding(PREFIX + "let x = noise(\n)\n" + TAIL)
        self.assertEqual((binding["value"]["kind"], binding["value"]["name"]),
                         ("Call", "noise"))

    def test_a_missing_right_hand_side_reports_the_next_token(self):
        for source, location in (("let x =", (2, 8)),
                                 ("let x =\n" + TAIL, (3, 1)),
                                 ("let x =\nlet y = 1\n", (3, 1))):
            with self.subTest(source=source):
                error = _rejection(PREFIX + source)
                self.assertEqual(str(error),
                                 "<dsl>:%d:%d: Expected expression after '='" % location)
                self.assertEqual((error.line, error.column), location)

    def test_a_keyword_cannot_start_a_right_hand_side(self):
        for source, location in (("let x = render(o0)\n", (2, 9)),
                                 ("let x =\nrender(o0)\n", (3, 1)),
                                 ("let x = search filter\n", (2, 9)),
                                 ("let x = subchain\n", (2, 9)),
                                 ("let x = let y = 1\n", (2, 9))):
            with self.subTest(source=source):
                error = _rejection(PREFIX + source)
                self.assertEqual(str(error),
                                 "<dsl>:%d:%d: Expected expression after '='" % location)
                self.assertEqual((error.line, error.column), location)


class SearchPlacementTest(unittest.TestCase):
    def test_a_mid_program_search_is_a_p004_placement_error(self):
        error = _rejection(PREFIX + BODY + "search filter\n" + TAIL)
        self.assertEqual(str(error),
                         "<dsl>:3:1: Only one search directive is allowed per program")
        self.assertEqual((error.line, error.column, error.code), (3, 1, "P004"))

    def test_an_indented_mid_program_search_keeps_its_column(self):
        error = _rejection(PREFIX + BODY + "    search filter\n")
        self.assertEqual((error.line, error.column, error.code), (3, 5, "P004"))

    def test_a_search_after_a_let_is_a_placement_error(self):
        error = _rejection(PREFIX + "let x = 1\nsearch filter\n")
        self.assertEqual((error.line, error.column, error.code), (3, 1, "P004"))


if __name__ == "__main__":
    unittest.main()
