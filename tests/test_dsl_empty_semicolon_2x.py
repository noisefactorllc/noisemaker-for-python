"""Empty/whitespace-only programs and `;` separators in the 2.x DSL.

Canonical 2.x contract (noisemaker-2.x shaders/src/lang/parser.js):

* `""`, a whitespace/newline-only source, and a comment-only source parse
  cleanly into a program with zero plans (compiling still reports the missing
  `search` directive instead of crashing).
* Standalone `;` / `;;;` and statement-trailing `;` / `;;;` are empty
  statements: they parse cleanly and add no plans and no diagnostics.
* `;` also separates a directive from a following statement
  (`search synth; noise().write(o0)`), yielding search=[synth] and one plan.

Only `unittest` is used; the pure-Python front-end is exercised directly.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import compile_dsl, parse_dsl, tokenize_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

EMPTY_SOURCES = ("", "   \t\r\n  ", "\n", "// c\n", "/* b */", "// c\n/* b */\t\r\n")

SEMICOLON_ONLY_SOURCES = (";", ";;", ";;;", " ; ; ;; ", ";\n;\n;")

STATEMENT = "noise().write(o0)"


def _strip(node):
    """Drop `loc` spans so two parses can be compared structurally."""
    if isinstance(node, dict):
        return {key: _strip(value) for key, value in node.items() if key != "loc"}
    if isinstance(node, list):
        return [_strip(value) for value in node]
    return node


class EmptyProgramTest(unittest.TestCase):
    def test_empty_whitespace_and_comment_only_sources_parse_clean(self):
        for source in EMPTY_SOURCES:
            with self.subTest(source=source):
                ast = parse_dsl(source)
                self.assertEqual(ast["kind"], "DslProgram")
                self.assertEqual(ast["search"], [])
                self.assertEqual(ast["chains"], [])
                self.assertEqual(ast["parts"], [])
                self.assertIsNone(ast["render"])

    def test_empty_sources_tokenize_to_a_lone_eof(self):
        for source in EMPTY_SOURCES:
            with self.subTest(source=source):
                self.assertEqual([token["type"] for token in tokenize_dsl(source)], ["eof"])

    def test_empty_source_compiles_to_a_search_diagnostic_not_a_crash(self):
        for source in EMPTY_SOURCES:
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    compile_dsl(source, EFFECTS)
                self.assertIn("Missing required search directive", str(ctx.exception))


class SemicolonOnlyTest(unittest.TestCase):
    def test_standalone_semicolons_parse_as_an_empty_program(self):
        for source in SEMICOLON_ONLY_SOURCES:
            with self.subTest(source=source):
                ast = parse_dsl(source)
                self.assertEqual(ast["chains"], [])
                self.assertEqual(ast["parts"], [])
                self.assertEqual(ast["search"], [])
                self.assertIsNone(ast["render"])

    def test_standalone_semicolons_compile_to_the_search_diagnostic(self):
        for source in SEMICOLON_ONLY_SOURCES:
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    compile_dsl(source, EFFECTS)
                self.assertIn("Missing required search directive", str(ctx.exception))


class TrailingSemicolonTest(unittest.TestCase):
    def test_trailing_semicolons_parse_like_the_bare_statement(self):
        plain = "search synth\n" + STATEMENT + "\n"
        for tail in (";", ";;;", "; ; ;"):
            with self.subTest(tail=tail):
                noisy = "search synth\n" + STATEMENT + tail + "\n"
                self.assertEqual(_strip(parse_dsl(noisy)), _strip(parse_dsl(plain)))

    def test_trailing_semicolons_keep_exactly_one_plan(self):
        for tail in ("", ";", ";;;", ";" * 8):
            with self.subTest(tail=tail):
                plan = compile_dsl("search synth\n" + STATEMENT + tail, EFFECTS)
                self.assertEqual(plan["search"], ["synth"])
                self.assertEqual(len(plan["chains"]), 1)
                steps = plan["chains"][0]["steps"]
                self.assertEqual([step["kind"] for step in steps], ["effect", "write"])
                self.assertEqual(steps[0]["effect_id"], "synth/noise")
                self.assertEqual(steps[1]["surface"], "o0")
                self.assertEqual(plan["diagnostics"], [])

    def test_trailing_semicolons_do_not_move_the_chain_span(self):
        source = "search synth\n" + STATEMENT + ";;;"
        ast = parse_dsl(source)
        self.assertEqual(len(ast["chains"]), 1)
        loc = ast["chains"][0]["loc"]
        self.assertEqual((loc["line"], loc["column"], loc["index"]),
                         (2, 1, source.index("noise")))
        self.assertEqual(source[loc["index"]:], STATEMENT + ";;;")


class SemicolonSeparatedStatementTest(unittest.TestCase):
    def test_directive_and_statement_separated_by_a_semicolon(self):
        source = "search synth; noise().write(o0)"
        ast = parse_dsl(source)
        self.assertEqual(ast["search"], ["synth"])
        self.assertEqual(len(ast["chains"]), 1)
        self.assertEqual([call["name"] for call in ast["chains"][0]["calls"]], ["noise", "write"])
        self.assertIsNone(ast["render"])

    def test_semicolon_separated_form_matches_the_newline_form(self):
        semicolon = "search synth; " + STATEMENT + "\n"
        newline = "search synth\n" + STATEMENT + "\n"
        self.assertEqual(_strip(parse_dsl(semicolon)), _strip(parse_dsl(newline)))

    def test_semicolon_separated_program_compiles_to_one_plan(self):
        plan = compile_dsl("search synth; noise().write(o0)", EFFECTS)
        self.assertEqual(plan["search"], ["synth"])
        self.assertEqual(len(plan["chains"]), 1)
        self.assertEqual(plan["chains"][0]["steps"][0]["effect_id"], "synth/noise")
        self.assertEqual(plan["diagnostics"], [])

    def test_runs_of_semicolons_between_directive_and_statement(self):
        source = "search synth;;;" + STATEMENT
        ast = parse_dsl(source)
        self.assertEqual(ast["search"], ["synth"])
        self.assertEqual(len(ast["chains"]), 1)
        self.assertEqual(_strip(parse_dsl(source)),
                         _strip(parse_dsl("search synth\n" + STATEMENT + "\n")))

    def test_semicolons_never_fuse_two_statements_into_one_chain(self):
        ast = parse_dsl("search synth\na();;b();")
        self.assertEqual([[call["name"] for call in chain["calls"]] for chain in ast["chains"]],
                         [["a"], ["b"]])


if __name__ == "__main__":
    unittest.main()
