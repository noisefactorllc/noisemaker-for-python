"""Single-line /*...*/ block comments must separate adjacent DSL tokens.

The 2.x tokenizer strips block comments between tokens rather than gluing the
surrounding characters into one identifier, so `search synth` and
`filter/*c*/feedback()` lex exactly like their space-separated spellings.
"""

import unittest

from noisemaker_cpu.dsl import DslError, parse_dsl, tokenize_dsl


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source) if tok["type"] != "eof"]


def located(source):
    return [(tok["lexeme"], tok["line"], tok["column"], tok["index"])
            for tok in tokenize_dsl(source) if tok["type"] != "eof"]


class IdentifierSeparationTest(unittest.TestCase):
    def test_identifiers_are_not_glued(self):
        self.assertEqual(lexemes("a/*c*/b"), [("identifier", "a"), ("identifier", "b")])

    def test_keyword_and_identifier_stay_apart(self):
        self.assertEqual(
            lexemes("search/*c*/synth"),
            [("keyword", "search"), ("identifier", "synth")],
        )

    def test_chained_identifiers_stay_apart(self):
        self.assertEqual(
            [name for _, name in lexemes("filter/*c*/feedback()")],
            ["filter", "feedback", "(", ")"],
        )

    def test_second_token_keeps_its_true_offset(self):
        # "a" at index 0, comment spans 1..6, "b" at index 6 / column 7.
        self.assertEqual(located("a/*c*/b"), [("a", 1, 1, 0), ("b", 1, 7, 6)])


class SurfaceAndPunctuationSeparationTest(unittest.TestCase):
    def test_surface_name_is_not_split_into_ident_and_number(self):
        self.assertEqual(
            lexemes("o/*c*/0"),
            [("identifier", "o"), ("number", "0")],
        )

    def test_surface_then_dot_member(self):
        self.assertEqual(
            lexemes("o0/*c*/.write/*c*/(o0)"),
            [("surface", "o0"), ("punctuation", "."), ("identifier", "write"),
             ("punctuation", "("), ("surface", "o0"), ("punctuation", ")")],
        )

    def test_named_argument_colon_survives(self):
        self.assertEqual(
            lexemes("radiusX/*c*/:/*c*/8"),
            [("identifier", "radiusX"), ("punctuation", ":"), ("number", "8")],
        )


class LiteralBoundaryTest(unittest.TestCase):
    def test_numbers_do_not_fuse(self):
        self.assertEqual(
            lexemes("1/*c*/2"),
            [("number", "1"), ("number", "2")],
        )

    def test_operator_after_comment_is_an_operator(self):
        # The comment must not merge with a following "/" into "*/".
        self.assertEqual(
            lexemes("a/*c*//b"),
            [("identifier", "a"), ("operator", "/"), ("identifier", "b")],
        )

    def test_comment_text_inside_string_is_literal(self):
        self.assertEqual(lexemes('"/*c*/"'), [("string", "/*c*/")])

    def test_multiple_and_empty_comments_still_separate(self):
        self.assertEqual(
            lexemes("x/*c*//**//*d*/y"),
            [("identifier", "x"), ("identifier", "y")],
        )

    def test_comment_at_end_and_unterminated(self):
        self.assertEqual(lexemes("render(o0)/*c*/"),
                         [("keyword", "render"), ("punctuation", "("),
                          ("surface", "o0"), ("punctuation", ")")])
        with self.assertRaises(DslError):
            tokenize_dsl("a/*c")


class ParseLevelTest(unittest.TestCase):
    def test_search_list_survives_comment_before_newline(self):
        ast = parse_dsl("search synth, filter/*c*/\nsolid().write(o0)\nrender(o0)")
        self.assertEqual(ast["search"], ["synth", "filter"])

    def test_call_chain_survives_comment_everywhere(self):
        ast = parse_dsl(
            "search synth\n"
            "solid/*c*/(color/*c*/:/*c*/#336699)/*c*/.write/*c*/(o0)/*c*/\n"
            "render/*c*/(o0)"
        )
        calls = ast["chains"][0]["calls"]
        self.assertEqual([call["name"] for call in calls], ["solid", "write"])
        self.assertEqual(ast["render"]["name"], "o0")


class RenderEquivalenceTest(unittest.TestCase):
    def test_commented_program_renders_like_plain_program(self):
        try:
            import numpy as np
        except ImportError:  # pragma: no cover - numpy ships with the runtime
            self.skipTest("numpy unavailable")
        from noisemaker_cpu.renderer import render_dsl

        plain = ("search synth, filter\n"
                 "solid(color: #336699).feedback(mix: 0.25).write(o0)\nrender(o0)")
        commented = ("search synth/*a*/,/*b*/filter\n"
                     "solid/*c*/(color/*d*/:/*e*/#336699)/*f*/"
                     ".feedback/*g*/(mix/*h*/:/*i*/0.25)/*j*/.write/*k*/(o0)/*l*/\n"
                     "render/*m*/(/*n*/o0/*o*/)")

        def pixels(source):
            surface = render_dsl(source, width=8, height=8)
            return np.frombuffer(surface.to_rgba8(), dtype=np.uint8).copy()

        expected = pixels(plain)
        actual = pixels(commented)
        self.assertTrue(np.array_equal(expected, actual))
        self.assertEqual(list(actual[:4]), [0x33, 0x66, 0x99, 0xFF])


if __name__ == "__main__":
    unittest.main()
