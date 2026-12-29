"""Unterminated /* block comments must fail fast with a located diagnostic.

The 2.x tokenizer terminates a block comment only on `*/`; at EOF the loop
exits and the tokenizer raises DslError instead of returning a truncated token
stream (silent truncation) or indexing past the end of the source. Both the
tokenizer and the parser surface the same error, so a reader sees
`<source>:line:column: Unterminated block comment` rather than a partial parse.
"""

import unittest

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl
from noisemaker_cpu.dsl.error import format_diagnostic


def lexemes(source):
    return [t["lexeme"] for t in tokenize_dsl(source) if t["type"] != "eof"]


def located(source):
    return [(t["lexeme"], t["line"], t["column"]) for t in tokenize_dsl(source)
            if t["type"] != "eof"]


class UnterminatedBlockCommentTest(unittest.TestCase):
    def assertUnterminated(self, source, line, column):
        for lex in (tokenize_dsl, parse_dsl):
            with self.assertRaises(DslError) as ctx:
                lex(source)
            error = ctx.exception
            self.assertIn("Unterminated block comment", str(error))
            self.assertEqual((error.line, error.column), (line, column))
            self.assertEqual(error.source_name, "<dsl>")
            self.assertEqual(
                str(error), f"{error.source_name}:{line}:{column}: Unterminated block comment"
            )
            # An unclosed comment carries the canonical lexer code L003.
            self.assertEqual(error.code, "L003")

    def test_eof_directly_after_open(self):
        self.assertUnterminated("/* unclosed", 1, 1)

    def test_eof_after_lone_star(self):
        # The `*` (and any `/` that never forms a pair) is consumed while
        # looking for the closer; EOF there is still an unterminated comment.
        for source in ("/* *", "/*", "/**", "/*/"):
            self.assertUnterminated(source, 1, 1)

    def test_eof_across_multiple_lines(self):
        self.assertUnterminated("/* multi\nline", 1, 1)
        self.assertUnterminated("search dsl\nnoise() /* a\nb\nc", 2, 9)

    def test_unterminated_after_valid_prefix(self):
        self.assertUnterminated("search dsl\nnoise() /* unclosed", 2, 9)
        self.assertUnterminated("x /* *\n\n y", 1, 3)

    def test_diagnostic_is_a_syntax_error(self):
        with self.assertRaises(SyntaxError):
            tokenize_dsl("/* unclosed")
        with self.assertRaises(SyntaxError):
            parse_dsl("/* unclosed")

    def test_diagnostic_is_deterministic(self):
        # Repeating the same input yields an identical message and location; no
        # partial token stream leaks out of a failed lex.
        source = "search dsl\nnoise() /* still open"
        seen = []
        for _ in range(3):
            with self.assertRaises(DslError) as ctx:
                tokenize_dsl(source)
            seen.append((str(ctx.exception), ctx.exception.line, ctx.exception.column))
        self.assertEqual(seen, [seen[0]] * 3)

    def test_diagnostic_renders_caret_at_open_marker(self):
        source = "search dsl\nnoise() /* unclosed"
        with self.assertRaises(DslError) as ctx:
            tokenize_dsl(source)
        rendered = format_diagnostic(source, ctx.exception).splitlines()
        self.assertEqual(rendered[0], "<dsl>:2:9: Unterminated block comment")
        self.assertEqual(rendered[1], "noise() /* unclosed")
        self.assertEqual(rendered[2], " " * 8 + "^")


class ClosedBlockCommentTest(unittest.TestCase):
    def test_closed_comment_then_valid_code_still_lexes(self):
        source = "search dsl\nnoise()/* closed */\nwrite(o0)"
        self.assertEqual(
            lexemes(source),
            ["search", "dsl", "noise", "(", ")", "write", "(", "o0", ")"],
        )
        # A comment splits tokens but not a chain: the call continues on the
        # same line exactly as it would with a space.
        chained = "search dsl\nnoise()/* closed */.write(o0)\nrender(o0)"
        self.assertEqual(
            [[call["name"] for call in chain["calls"]] for chain in parse_dsl(chained)["chains"]],
            [["noise", "write"]],
        )

    def test_empty_and_star_closers(self):
        for prefix in ("/**/", "/* * */", "/* ** */"):
            self.assertEqual(lexemes(prefix + "render(o0)"), ["render", "(", "o0", ")"])
        self.assertEqual(located("/**/ render(o0)")[0], ("render", 1, 6))

    def test_multiline_comment_then_valid_code_still_lexes(self):
        source = "/* a\n b */ render(o0)"
        self.assertEqual(lexemes(source), ["render", "(", "o0", ")"])
        self.assertEqual(parse_dsl(source)["render"]["name"], "o0")


if __name__ == "__main__":
    unittest.main()
