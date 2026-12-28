"""Empty/whitespace-only programs and `;` statement separators in the 2.x DSL.

The lexer must collapse an empty, whitespace-only, or comment-only source to a
single `eof` token, and the parser must return an empty `DslProgram` for it
(compiling still rejects it with the required `search` diagnostic rather than
crashing). Semicolons are statement separators only: leading, trailing, and
repeated ones are empty statements, they never fuse or split statements, and a
`;` inside any string literal stays a character of that string.

Only `unittest` is used; the sources are parsed with the pure-Python front-end.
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
SEARCH = "search synth\n"

EMPTY_SOURCES = (
    "",
    "   \t\n\r\n  ",
    " ",
    "\n\n",
    "// only a line comment",
    "// a\n// b\n",
    "/* block */",
    "/* multi\n   line */\n",
    "// c\n/* b */\t\n",
)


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


def _tokens(source):
    return [(token["type"], token["lexeme"], token["line"], token["column"], token["index"])
            for token in tokenize_dsl(source)]


class EmptyProgramTest(unittest.TestCase):
    def test_every_empty_source_yields_only_eof(self):
        for source in EMPTY_SOURCES:
            with self.subTest(source=source):
                types = [token["type"] for token in tokenize_dsl(source)]
                self.assertEqual(types, ["eof"])

    def test_eof_span_tracks_consumed_whitespace_and_comments(self):
        self.assertEqual(_tokens(""), [("eof", "", 1, 1, 0)])
        # "   \t" + LF -> line 2 col 1, CR -> col 2, LF -> line 3 col 1, "  " -> col 3
        self.assertEqual(_tokens("   \t\n\r\n  "), [("eof", "", 3, 3, 9)])
        self.assertEqual(_tokens("// c\n"), [("eof", "", 2, 1, 5)])
        self.assertEqual(_tokens("/* c */"), [("eof", "", 1, 8, 7)])

    def test_empty_source_parses_to_an_empty_program(self):
        for source in EMPTY_SOURCES:
            with self.subTest(source=source):
                ast = parse_dsl(source)
                self.assertEqual(ast["kind"], "DslProgram")
                self.assertEqual(ast["search"], [])
                self.assertEqual(ast["chains"], [])
                self.assertEqual(ast["bindings"], [])
                self.assertEqual(ast["parts"], [])
                self.assertIsNone(ast["render"])

    def test_empty_source_reports_missing_search_instead_of_crashing(self):
        for source in EMPTY_SOURCES:
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    compile_dsl(source, EFFECTS)
                self.assertIn("Missing required search directive", str(ctx.exception))
                eof = tokenize_dsl(source)[-1]
                self.assertEqual((ctx.exception.line, ctx.exception.column),
                                 (eof["line"], eof["column"]))

    def test_semicolon_only_sources_are_empty_programs(self):
        for source in (";", ";;", ";;;", ";\n;\n;", " ; ; ;; "):
            with self.subTest(source=source):
                self.assertEqual([token["type"] for token in tokenize_dsl(source) if token["type"] == "eof"],
                                 ["eof"])
                ast = parse_dsl(source)
                self.assertEqual(ast["chains"], [])
                self.assertEqual(ast["search"], [])


class SemicolonSeparatorTest(unittest.TestCase):
    def test_repeated_and_trailing_semicolons_do_not_add_statements(self):
        self.assertEqual(_chain_names(SEARCH + ";;;a();;b();;;"), [["a"], ["b"]])
        self.assertEqual(_chain_names(SEARCH + "a()\n;\n;\nb()\n;;"), [["a"], ["b"]])

    def test_semicolon_and_newline_forms_parse_identically(self):
        plain = SEARCH + "noise().write(o0)\nsolid(color: #336699).write(o1)\nrender(o1)\n"
        noisy = SEARCH + ";;noise().write(o0);;\n; solid(color: #336699).write(o1); ;\nrender(o1);;;"
        self.assertEqual(_without_locations(parse_dsl(noisy)),
                         _without_locations(parse_dsl(plain)))
        self.assertEqual(_plan(noisy), _plan(plain))
        self.assertEqual(len(_plan(noisy)["chains"]), 2)

    def test_semicolons_after_directives_and_render_are_consumed(self):
        plain = "search synth;\nshaders 1.0\ngamut p3\nseed 7\nnoise().write(o0)\nrender(o1)\n"
        noisy = "search synth;;;;shaders 1.0;;gamut p3;;seed 7;;noise().write(o0);;render(o1);;;"
        self.assertEqual(_without_locations(parse_dsl(noisy)),
                         _without_locations(parse_dsl(plain)))
        self.assertEqual(_plan(noisy), _plan(plain))

    def test_semicolons_separate_chain_tails_inside_a_part_body(self):
        # Inside `part { }`, `;` ends a chain tail while a newline does not, so
        # the noisy form must equal the explicit two-tail form and add nothing.
        noisy = SEARCH + "part p { ;; .invert();; .blur() ;; }\nuse(p).write(o0);;\nrender(o0);;"
        tails = [[call["name"] for call in tail["calls"]]
                 for tail in parse_dsl(noisy)["parts"][0]["body"]]
        self.assertEqual(tails, [["invert"], ["blur"]])
        self.assertEqual(_without_locations(parse_dsl(noisy)),
                         _without_locations(parse_dsl(
                             SEARCH + "part p { .invert(); .blur() }\nuse(p).write(o0);\nrender(o0);")))

    def test_semicolons_do_not_start_or_continue_a_chain(self):
        with self.assertRaises(DslError):
            parse_dsl(SEARCH + "a();; .b()\n")

    def test_a_leading_semicolon_before_search_is_a_diagnostic_not_a_crash(self):
        # Statements are only parsed after the directive prefix, so an empty
        # statement before `search` is reported as a placement error at the
        # keyword, never as an uncaught exception.
        with self.assertRaises(DslError) as ctx:
            parse_dsl("; search synth\nnoise().write(o0)")
        self.assertIn("'search' directive must appear before other statements", str(ctx.exception))
        self.assertEqual((ctx.exception.line, ctx.exception.column), (1, 3))


class SemicolonInStringTest(unittest.TestCase):
    def test_a_semicolon_inside_a_string_is_one_token(self):
        for source, value in (
            ('"a;b"', "a;b"),
            ("'a;b'", "a;b"),
            ('"a;b;c;;"', "a;b;c;;"),
            ('"\\;"', "\\;"),
        ):
            with self.subTest(source=source):
                tokens = tokenize_dsl(source)
                self.assertEqual([token["type"] for token in tokens], ["string", "eof"])
                self.assertEqual(tokens[0]["value"], value)
                self.assertEqual(tokens[0]["lexeme"], source[1:-1])
                self.assertEqual(tokens[1]["column"], len(source) + 1)
                self.assertEqual(tokens[1]["index"], len(source))

    def test_a_multiline_string_keeps_semicolons_and_updates_the_span(self):
        tokens = tokenize_dsl('"""a;b\n;c"""\n')
        self.assertEqual(tokens[0]["type"], "string")
        self.assertEqual(tokens[0]["value"], "a;b\n;c")
        self.assertEqual(tokens[1]["type"], "eof")
        # The closing `"""` ends line 2 at column 6; the trailing LF starts 3:1.
        self.assertEqual((tokens[1]["line"], tokens[1]["column"], tokens[1]["index"]), (3, 1, 13))

    def test_a_semicolon_string_does_not_split_statements(self):
        source = (SEARCH + "noise().write(o0);;"
                  'read(o0).text(text: "a;b").write(o1);;render(o1);')
        self.assertEqual([[call["name"] for call in chain["calls"]]
                          for chain in parse_dsl(source)["chains"]],
                         [["noise", "write"], ["read", "text", "write"]])
        plan = compile_dsl("search synth, filter\n" + source[len(SEARCH):], EFFECTS)
        self.assertEqual(len(plan["chains"]), 2)
        params = [step["params"] for step in plan["chains"][1]["steps"] if step["kind"] == "effect"]
        self.assertEqual(params[0]["text"], "a;b")


class SeparatorSpanTest(unittest.TestCase):
    def test_spans_after_blank_and_comment_only_lines(self):
        source = "\n\n\t;; // c\n  ; solid(color: #123456).write(o0);;render(o1);\n\n"
        self.assertEqual(_tokens(source)[0], ("punctuation", ";", 3, 2, 3))
        ast = parse_dsl(source)
        self.assertEqual(ast["chains"][0]["loc"]["line"], 4)
        self.assertEqual(ast["chains"][0]["loc"]["column"], 5)
        self.assertEqual(ast["chains"][0]["loc"]["index"], source.index("solid"))
        self.assertEqual(ast["render"]["loc"]["line"], 4)
        self.assertEqual(ast["render"]["loc"]["index"], source.index("render"))

    def test_chain_columns_on_a_semicolon_separated_line(self):
        source = SEARCH + ";;a();;b();;;"
        self.assertEqual([(chain["calls"][0]["loc"]["line"], chain["calls"][0]["loc"]["column"])
                          for chain in parse_dsl(source)["chains"]],
                         [(2, 3), (2, 8)])

    def test_eof_span_after_trailing_semicolons(self):
        self.assertEqual(_tokens(SEARCH + "a();;\n\n;;")[-1], ("eof", "", 4, 3, 22))

    def test_error_column_after_semicolons_is_exact(self):
        with self.assertRaises(DslError) as ctx:
            parse_dsl(SEARCH + "\n;;;  @")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (3, 6))
        self.assertIn('Unexpected character "@"', str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
