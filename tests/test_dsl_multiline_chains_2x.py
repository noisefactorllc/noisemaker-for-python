"""Multiline call-chain whitespace/newline parity for the 2.x DSL parser.

A chain may be broken at any point around a `.` — before it, after it, at column
one, with blank lines or comments between links — and a call's argument list may
span lines. Each layout must compile exactly like the same chain written on one
line. A newline also ends a top-level statement: two chains on consecutive lines
stay two statements and never fuse into one chain.

Locations are stripped before comparison so only the lowered program is checked.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]
SEARCH = "search synth, filter\n"


def _without_locations(node):
    if isinstance(node, dict):
        return {key: _without_locations(value) for key, value in node.items() if key != "loc"}
    if isinstance(node, list):
        return [_without_locations(value) for value in node]
    return node


def _plan(source):
    return _without_locations(compile_dsl(source, EFFECTS))


def _chain_names(source):
    return [[call["name"] for call in chain["calls"]] for chain in parse_dsl(source)["chains"]]


def _render_surface(source):
    render = parse_dsl(source)["render"]
    return None if render is None else render["name"]


class MultilineChainLayoutTest(unittest.TestCase):
    def assert_compiles_like(self, single_line, broken):
        self.assertEqual(_chain_names(broken), _chain_names(SEARCH + single_line))
        self.assertEqual(_plan(SEARCH + broken), _plan(SEARCH + single_line))

    def test_newline_before_dot(self):
        self.assert_compiles_like(
            "noise().blur().write(o0)\nrender(o0)",
            "noise()\n  .blur()\n  .write(o0)\nrender(o0)",
        )

    def test_newline_after_dot(self):
        self.assert_compiles_like(
            "noise().blur().write(o0)\nrender(o0)",
            "noise().\n  blur().\n  write(o0)\nrender(o0)",
        )

    def test_mixed_break_positions_per_link(self):
        self.assert_compiles_like(
            "noise().blur().invert().write(o0)\nrender(o0)",
            "noise()\n  .blur().invert()\n      .\n      write(o0)\nrender(o0)",
        )

    def test_blank_lines_and_comments_between_links(self):
        self.assert_compiles_like(
            "noise().blur().write(o0)\nrender(o0)",
            "// generator\nnoise()  // first link\n\n/* gap */\n  .blur()\n\n  .write(o0)\nrender(o0)",
        )

    def test_leading_dot_at_column_one(self):
        self.assert_compiles_like(
            "noise().write(o0)\nrender(o0)",
            "noise()\n.write(o0)\nrender(o0)",
        )

    def test_tab_indented_links(self):
        self.assert_compiles_like(
            "noise().blur().write(o0)\nrender(o0)",
            "noise()\n\t.blur(\n\t)\n\t.write(o0)\nrender(o0)",
        )

    def test_crlf_breaks_match_lf(self):
        self.assert_compiles_like(
            "noise().blur().write(o0)\nrender(o0)",
            ("noise()\n  .blur()\n  .write(o0)\nrender(o0)").replace("\n", "\r\n"),
        )

    def test_multiline_argument_list(self):
        self.assert_compiles_like(
            "noise(scaleX: 8).blur(radiusX: 2, radiusY: 3).write(o0)\nrender(o0)",
            "noise(\n  scaleX: 8\n).blur(\n  radiusX: 2,\n  radiusY: 3\n).write(o0)\nrender(o0)",
        )

    def test_argument_expression_split_across_lines(self):
        self.assert_compiles_like(
            "noise(scaleX: 4 + 4).invert().write(o0)\nrender(o0)",
            "noise(\n  scaleX:\n    4 +\n    4\n).invert()\n  .write(o0)\nrender(o0)",
        )

    def test_nested_call_argument_split_across_lines(self):
        self.assert_compiles_like(
            "noise(scaleX: 1, scaleY: 2).write(o0)\nrender(o0)",
            "noise(\n  scaleX:\n    1,\n  scaleY: 2\n).write(o0)\nrender(o0)",
        )

    def test_read_reference_chain_broken_before_dot(self):
        self.assert_compiles_like(
            "noise().write(o0)\nread(o0).invert().write(o1)\nrender(o1)",
            "noise().write(o0)\nread(o0)\n  .invert()\n  .write(o1)\nrender(o1)",
        )

    def test_render_call_split_across_lines(self):
        self.assert_compiles_like(
            "noise().write(o0)\nrender(o0)",
            "noise().write(o0)\nrender(\no0\n)",
        )


def _chain_locs(source):
    return [
        [(call["name"], call["loc"]["line"], call["loc"]["column"]) for call in chain["calls"]]
        for chain in parse_dsl(source)["chains"]
    ]


class ChainLocationParityTest(unittest.TestCase):
    """Splitting a chain must move locations to the real lines, never fuse or drop."""

    def test_newline_before_dot_reports_each_link_line(self):
        self.assertEqual(
            _chain_locs(SEARCH + "noise()\n  .blur()\n  .write(o0)\nrender(o0)"),
            [[("noise", 2, 1), ("blur", 3, 4), ("write", 4, 4)]],
        )

    def test_newline_after_dot_reports_each_link_line(self):
        self.assertEqual(
            _chain_locs(SEARCH + "noise().\n  blur().\n  write(o0)\nrender(o0)"),
            [[("noise", 2, 1), ("blur", 3, 3), ("write", 4, 3)]],
        )

    def test_comments_between_links_shift_locations_past_them(self):
        self.assertEqual(
            _chain_locs(SEARCH + "noise()\n  // mid\n  .blur()\n  /* block */\n  .write(o0)\nrender(o0)"),
            [[("noise", 2, 1), ("blur", 4, 4), ("write", 6, 4)]],
        )

    def test_multiline_arguments_shift_following_links(self):
        source = SEARCH + "noise(\n  scaleX: 8\n)\n  .blur(\n  radiusX: 2\n)\n  .write(o0)\nrender(o0)"
        self.assertEqual(
            _chain_locs(source),
            [[("noise", 2, 1), ("blur", 5, 4), ("write", 8, 4)]],
        )

    def test_render_location_after_multiline_chain(self):
        source = SEARCH + "noise()\n  .blur()\n  .write(o0)\nrender(o0)"
        self.assertEqual(parse_dsl(source)["render"]["loc"]["line"], 5)


class CrlfChainParityTest(unittest.TestCase):
    def test_crlf_comments_between_links_match_lf_locations_and_plan(self):
        lf = SEARCH + "noise()\n  // mid\n  .blur()\n  /* block */\n  .write(o0)\nrender(o0)"
        crlf = lf.replace("\n", "\r\n")
        self.assertEqual(_chain_locs(crlf), _chain_locs(lf))
        self.assertEqual(_plan(crlf), _plan(lf))

    def test_crlf_trailing_dot_locations_match_lf(self):
        lf = SEARCH + "noise().\n  blur().\n  write(o0)\nrender(o0)"
        crlf = lf.replace("\n", "\r\n")
        self.assertEqual(_chain_locs(crlf), _chain_locs(lf))
        self.assertEqual(_chain_locs(crlf), [[("noise", 2, 1), ("blur", 3, 3), ("write", 4, 3)]])

    def test_crlf_multiline_arguments_match_lf(self):
        lf = SEARCH + "noise(\n  scaleX: 8\n)\n  .blur(\n  radiusX: 2\n)\n  .write(o0)\nrender(o0)"
        crlf = lf.replace("\n", "\r\n")
        self.assertEqual(_chain_locs(crlf), _chain_locs(lf))
        self.assertEqual(_plan(crlf), _plan(lf))
        self.assertEqual(len(parse_dsl(crlf)["chains"]), 1)


class DanglingChainDotTest(unittest.TestCase):
    def test_trailing_dot_at_eof_is_rejected_not_silently_dropped(self):
        with self.assertRaises(DslError) as caught:
            parse_dsl(SEARCH + "noise().\n")
        self.assertEqual(caught.exception.line, 3)
        self.assertEqual(caught.exception.column, 1)
        self.assertIn("Expected effect or IO function name", caught.exception.msg)


class StatementSeparationTest(unittest.TestCase):
    def test_chain_and_render_on_consecutive_lines_stay_distinct(self):
        source = SEARCH + "noise().write(o0)\nrender(o0)"
        self.assertEqual(_chain_names(source), [["noise", "write"]])
        self.assertEqual(_render_surface(source), "o0")

    def test_two_chains_on_consecutive_lines_stay_distinct(self):
        source = SEARCH + "noise().write(o0)\nsolid(color: #336699).write(o1)\nrender(o1)"
        self.assertEqual(
            _chain_names(source),
            [["noise", "write"], ["solid", "write"]],
        )
        self.assertEqual(len(_plan(source)["chains"]), 2)

    def test_semicolon_and_newline_separators_agree(self):
        newline = SEARCH + "noise().write(o0)\nsolid(color: #336699).write(o1)\nrender(o1)"
        semicolon = SEARCH + "noise().write(o0);\nsolid(color: #336699).write(o1);\nrender(o1);"
        self.assertEqual(_plan(semicolon), _plan(newline))
        self.assertEqual(_chain_names(semicolon), [["noise", "write"], ["solid", "write"]])

    def test_blank_lines_do_not_merge_statements(self):
        source = SEARCH + "noise().write(o0)\n\n\nsolid(color: #336699).write(o1)\nrender(o1)"
        self.assertEqual(_chain_names(source), [["noise", "write"], ["solid", "write"]])

    def test_leading_dot_continues_previous_statement_instead_of_starting_one(self):
        source = SEARCH + "noise()\n.write(o0)\nrender(o0)"
        self.assertEqual(_chain_names(source), [["noise", "write"]])
        self.assertEqual(_render_surface(source), "o0")


if __name__ == "__main__":
    unittest.main()
