"""`//` comments inside argument lists, and comments at EOF without a newline.

Pins three thin edges of the 2.x DSL lexer/parser contract:

* a `//` line comment may sit between positional or named arguments, right
  after `(`, or just before `)`; it must not swallow the following argument,
  the closing paren, or shift the line/column of later tokens;
* a trailing `//` or `/* ... */` comment on the last line of a file with no
  final newline consumes up to EOF cleanly: the preceding token survives and
  the `eof` token lands at `index == len(source)`;
* an unterminated `/*` at EOF without a newline still raises the located
  ``Unterminated block comment`` diagnostic, pointing at the opener rather
  than at EOF;
* `//` and `/*` spelled inside a quoted literal stay literal string text.

The canonical JS engine (``shaders/src/lang/lexer.js`` / ``parser.js``) is not
vendored in this checkout, so parity with that source is not checked here; the
assertions pin the behaviour this port ships.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl
from noisemaker_cpu.dsl.error import format_diagnostic

PROGRAM = "search dsl\nnoise()\nwrite(o0)\nrender(o0)"


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def located(source):
    return [(tok["lexeme"], tok["line"], tok["column"])
            for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def eof_token(source):
    tokens = tokenize_dsl(source)
    assert tokens[-1]["type"] == "eof", tokens[-1]
    return tokens[-1]


def without_locations(node):
    """AST with every ``loc`` dropped: positions differ, structure must not."""
    if isinstance(node, dict):
        return {key: without_locations(value) for key, value in node.items() if key != "loc"}
    if isinstance(node, list):
        return [without_locations(value) for value in node]
    return node


class CommentInsideArgumentListTest(unittest.TestCase):
    def test_comment_after_open_paren(self):
        self.assertEqual(located("noise(// note\nscale: 2)"),
                         [("noise", 1, 1), ("(", 1, 6), ("scale", 2, 1),
                          (":", 2, 6), ("2", 2, 8), (")", 2, 9)])

    def test_comment_before_close_paren_leaves_empty_list(self):
        self.assertEqual(located("noise(// note\n)"),
                         [("noise", 1, 1), ("(", 1, 6), (")", 2, 1)])

    def test_comment_between_named_arguments(self):
        source = "noise(scale: 2, // one\nseed: 3, // two\nwrap: true)"
        self.assertEqual(located(source)[5:], [(",", 1, 15), ("seed", 2, 1), (":", 2, 5),
                                               ("3", 2, 7), (",", 2, 8), ("wrap", 3, 1),
                                               (":", 3, 5), ("true", 3, 7), (")", 3, 11)])

    def test_comment_after_last_named_argument(self):
        self.assertEqual(located("noise(scale: 2 // note\n)"),
                         [("noise", 1, 1), ("(", 1, 6), ("scale", 1, 7),
                          (":", 1, 12), ("2", 1, 14), (")", 2, 1)])

    def test_comment_between_positional_arguments(self):
        self.assertEqual(located("blend(read(o0), // a\n0.5)")[6:],
                         [(",", 1, 15), ("0.5", 2, 1), (")", 2, 4)])
        self.assertEqual(located("f(a, // a\nb, // b\nc)"),
                         [("f", 1, 1), ("(", 1, 2), ("a", 1, 3), (",", 1, 4),
                          ("b", 2, 1), (",", 2, 2), ("c", 3, 1), (")", 3, 2)])

    def test_commented_argument_list_parses_like_whitespace(self):
        plain = parse_dsl("search dsl\nnoise(scale: 2, seed: 3)\nblend(read(o0), 0.5)\nrender(o0)")
        commented = parse_dsl(
            "search dsl\nnoise(/*a*/scale: 2, // one\nseed: 3 // two\n)"
            "\nblend(read(o0), // three\n0.5)\nrender(o0)"
        )
        self.assertEqual(without_locations(commented), without_locations(plain))
        self.assertEqual([call["name"] for chain in commented["chains"] for call in chain["calls"]],
                         ["noise", "blend"])
        noise = commented["chains"][0]["calls"][0]
        self.assertEqual([(a["name"], a["value"]) for a in noise["args"]],
                         [("scale", 2), ("seed", 3)])

    def test_eof_after_argument_list_comment(self):
        token = eof_token("noise(scale: 2 // note\n)")
        self.assertEqual((token["line"], token["column"]), (2, 2))


class TrailingLineCommentAtEofTest(unittest.TestCase):
    def test_previous_token_survives_and_eof_is_at_end(self):
        for source in ("render(o0) // tail", "render(o0)//tail", "render(o0) //"):
            with self.subTest(source=source):
                self.assertEqual(lexemes(source),
                                 [("keyword", "render"), ("punctuation", "("),
                                  ("surface", "o0"), ("punctuation", ")")])
                token = eof_token(source)
                self.assertEqual(token["index"], len(source))
                self.assertEqual(token["line"], 1)

    def test_eof_column_counts_the_comment(self):
        self.assertEqual(eof_token("render(o0) // tail")["column"], 19)
        self.assertEqual(eof_token("render(o0)//tail")["column"], 17)
        self.assertEqual(located("render(o0) // tail")[-1], (")", 1, 10))

    def test_only_a_comment_to_eof(self):
        for source in ("// only", "//"):
            with self.subTest(source=source):
                self.assertEqual(lexemes(source), [])
                self.assertEqual(eof_token(source)["index"], len(source))

    def test_full_program_with_trailing_comment_parses(self):
        for source in (PROGRAM + " // end", PROGRAM + "//end"):
            with self.subTest(source=source):
                ast = parse_dsl(source)
                self.assertEqual(ast["render"]["name"], "o0")
                self.assertEqual([call["name"] for chain in ast["chains"] for call in chain["calls"]],
                                 ["noise", "write"])

    def test_no_trailing_newline_matches_one_newline(self):
        with_newline = tokenize_dsl(PROGRAM + " // end\n")
        without = tokenize_dsl(PROGRAM + " // end")
        strip = lambda toks: [{k: v for k, v in t.items() if k not in ("line", "column", "index")}
                              for t in toks]
        self.assertEqual(strip(without), strip(with_newline))
        self.assertEqual(without[-1]["line"], 4)
        self.assertEqual(with_newline[-1]["line"], 5)


class TrailingBlockCommentAtEofTest(unittest.TestCase):
    def test_closed_block_comment_at_eof(self):
        for source in ("render(o0) /* tail */", "render(o0)/*tail*/", "/* only */"):
            with self.subTest(source=source):
                token = eof_token(source)
                self.assertEqual(token["index"], len(source))
                self.assertEqual(token["line"], 1)
        self.assertEqual(lexemes("render(o0) /* tail */"),
                         [("keyword", "render"), ("punctuation", "("),
                          ("surface", "o0"), ("punctuation", ")")])
        self.assertEqual(lexemes("/* only */"), [])

    def test_program_with_trailing_block_comment_parses(self):
        self.assertEqual(parse_dsl(PROGRAM + " /* end */")["render"]["name"], "o0")

    def test_unterminated_at_eof_reports_the_opener(self):
        for source, line, column in (
                ("render(o0) /* tail", 1, 12),
                ("search dsl\nnoise() /* still open", 2, 9),
                ("search dsl\nnoise()\n  /* x", 3, 3),
                ("/*", 1, 1),
                ("\t\t/* x", 1, 3)):
            with self.subTest(source=source):
                for entry in (tokenize_dsl, parse_dsl):
                    with self.assertRaises(DslError) as ctx:
                        entry(source)
                    error = ctx.exception
                    self.assertEqual(
                        str(error),
                        "<dsl>:%d:%d: Unterminated block comment" % (line, column),
                    )
                    self.assertEqual((error.line, error.column), (line, column))
                    self.assertEqual(error.code, "L003")

    def test_unterminated_caret_points_at_opener(self):
        source = "search dsl\nnoise()\n  /* x"
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl(source)
        rendered = format_diagnostic(source, ctx.exception).splitlines()
        self.assertEqual(rendered[0], "<dsl>:3:3: Unterminated block comment")
        self.assertEqual(rendered[1], "  /* x")
        self.assertEqual(rendered[2], "  ^")

    def test_line_comment_marker_does_not_open_a_block(self):
        # `/*` spelled in a `//` comment at EOF is comment text, not an opener.
        self.assertEqual(lexemes("render(o0) // /*"), [("keyword", "render"),
                                                       ("punctuation", "("),
                                                       ("surface", "o0"),
                                                       ("punctuation", ")")])
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl("// /*\nrender(o0) /*")
        self.assertEqual((ctx.exception.line, ctx.exception.column), (2, 12))


class CommentMarkersInsideStringTest(unittest.TestCase):
    def test_markers_stay_literal_text(self):
        self.assertEqual(located('render("//")'),
                         [("render", 1, 1), ("(", 1, 7), ("//", 1, 8), (")", 1, 12)])
        self.assertEqual(located("render('/*')"),
                         [("render", 1, 1), ("(", 1, 7), ("/*", 1, 8), (")", 1, 12)])
        self.assertEqual(lexemes('"/*c*/"'), [("string", "/*c*/")])
        self.assertEqual(lexemes('"// c"'), [("string", "// c")])
        self.assertEqual(lexemes('"""a\n/* keep */\nb"""'), [("string", "a\n/* keep */\nb")])

    def test_string_comment_markers_parse_as_argument_values(self):
        ast = parse_dsl("search dsl\nnoise(scale: '//x')\nrender(o0)")
        self.assertEqual(ast["chains"][0]["calls"][0]["args"][0]["value"], "//x")
        self.assertEqual(parse_dsl("search dsl\nnoise(scale: '/*')\nrender(o0)")
                         ["chains"][0]["calls"][0]["args"][0]["value"], "/*")

    def test_unterminated_string_after_marker_is_not_a_comment_error(self):
        for source in ("'/*", '"//', "render('/*"):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as ctx:
                    tokenize_dsl(source)
                self.assertIn("Unterminated string", str(ctx.exception))
                self.assertNotIn("block comment", str(ctx.exception))

    def test_comment_after_string_still_strips(self):
        self.assertEqual(lexemes('noise(scale: "//") // real'),
                         [("identifier", "noise"), ("punctuation", "("),
                          ("identifier", "scale"), ("punctuation", ":"),
                          ("string", "//"), ("punctuation", ")")])


if __name__ == "__main__":
    unittest.main()
