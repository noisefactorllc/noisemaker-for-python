"""Boolean/null literals and case-sensitive keyword lexing in the 2.x DSL.

Canonical 2.x (`shaders/src/lang/lexer.js`) reserves exactly six words and
treats them case-sensitively: `search`, `let`, `render`, `true`, `false`,
`subchain`. Only `true` and `false` are value literals; `null` and `none` are
not keywords at all, and every cased or glued spelling (`TRUE`, `true1`,
`Search`, `let_x`) is a plain identifier. This module pins that split on the
token stream and on the parsed program.
"""

import sys
import unittest

from noisemaker_cpu.dsl import parse_dsl, tokenize_dsl

# `write`/`read` are chain-call names in 2.x, so they lex as identifiers.
RESERVED = {"search", "let", "render", "true", "false", "subchain"}


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source)
            if tok["type"] != "eof"]


def program(argument):
    return f"search synth\nsolid(gamma: {argument}).write(o0)\nrender(o0)"


def first_argument(argument):
    """Parse `argument` in a call slot and return the AST node or literal."""
    return parse_dsl(program(argument))["chains"][0]["calls"][0]["args"][0]["value"]


class BooleanLiteralTest(unittest.TestCase):
    def test_lowercase_true_and_false_lex_as_keywords(self):
        self.assertEqual(lexemes("true"), [("keyword", "true")])
        self.assertEqual(lexemes("false"), [("keyword", "false")])
        self.assertEqual(lexemes("true false"),
                         [("keyword", "true"), ("keyword", "false")])

    def test_boolean_keywords_do_not_absorb_following_punctuation(self):
        self.assertEqual(lexemes("true)"),
                         [("keyword", "true"), ("punctuation", ")")])
        self.assertEqual(lexemes("(true,false)"),
                         [("punctuation", "("), ("keyword", "true"),
                          ("punctuation", ","), ("keyword", "false"),
                          ("punctuation", ")")])

    def test_boolean_literals_parse_to_python_bools(self):
        self.assertIs(first_argument("true"), True)
        self.assertIs(first_argument("false"), False)

    def test_boolean_literals_parse_to_bools_in_let_bindings(self):
        bindings = parse_dsl("search synth\nlet a = true\nlet b = false\n"
                             "solid().write(o0)\nrender(o0)")["bindings"]
        self.assertIs(bindings[0]["value"], True)
        self.assertIs(bindings[1]["value"], False)


class NullNoneTest(unittest.TestCase):
    def test_null_and_none_lex_as_identifiers(self):
        for word in ("null", "none"):
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_null_and_none_keep_token_boundaries(self):
        self.assertEqual(lexemes("null none"),
                         [("identifier", "null"), ("identifier", "none")])
        self.assertEqual(lexemes("null.none"),
                         [("identifier", "null"), ("punctuation", "."),
                          ("identifier", "none")])

    def test_null_and_none_parse_as_identifier_nodes(self):
        for word in ("null", "none"):
            with self.subTest(word=word):
                value = first_argument(word)
                self.assertIsInstance(value, dict)
                self.assertEqual(value["kind"], "identifier")
                self.assertEqual(value["name"], word)
                self.assertIsNot(value, True)
                self.assertIsNot(value, False)


class CasedVariantTest(unittest.TestCase):
    def test_cased_boolean_and_null_spellings_are_identifiers(self):
        for word in ("True", "FALSE", "TRUE", "False", "NULL", "None"):
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_cased_reserved_words_are_identifiers(self):
        for word in ("SEARCH", "RENDER", "LET", "SUBCHAIN", "Search",
                     "Render", "Let", "Subchain"):
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_cased_variant_beside_lowercase_keyword_stays_one_token(self):
        self.assertEqual(lexemes("TRUE true"),
                         [("identifier", "TRUE"), ("keyword", "true")])
        self.assertEqual(lexemes("Search search"),
                         [("identifier", "Search"), ("keyword", "search")])

    def test_cased_boolean_in_call_argument_is_not_a_bool(self):
        for word in ("True", "False", "TRUE", "FALSE"):
            with self.subTest(word=word):
                value = first_argument(word)
                self.assertEqual(value["kind"], "identifier")
                self.assertEqual(value["name"], word)


class GluedIdentifierTest(unittest.TestCase):
    def test_glued_boolean_and_null_spellings_are_single_identifiers(self):
        for word in ("true1", "false_", "nullx", "none0", "trueish",
                     "falsey", "nullptr"):
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_glued_reserved_words_are_single_identifiers(self):
        for word in ("let_x", "render_out", "subchain_a", "letx", "render2",
                     "subchainBody", "searches"):
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_glued_pairs_never_split_or_merge(self):
        self.assertEqual(lexemes("true1 false_"),
                         [("identifier", "true1"), ("identifier", "false_")])
        self.assertEqual(lexemes("nullx none0"),
                         [("identifier", "nullx"), ("identifier", "none0")])

    def test_glued_spelling_in_call_argument_is_not_a_bool(self):
        value = first_argument("true1")
        self.assertEqual(value["kind"], "identifier")
        self.assertEqual(value["name"], "true1")


class ReservedSetTest(unittest.TestCase):
    def test_reserved_words_are_exactly_six_lowercase_keywords(self):
        self.assertEqual(lexemes(" ".join(sorted(RESERVED))),
                         [("keyword", word) for word in sorted(RESERVED)])

    def test_chain_names_write_and_read_are_identifiers(self):
        self.assertEqual(lexemes("write read"),
                         [("identifier", "write"), ("identifier", "read")])


class CollectionTest(unittest.TestCase):
    """Guard against test classes that silently fail to collect."""

    def test_every_test_case_class_is_discovered(self):
        module = sys.modules[__name__]
        classes = {name for name, obj in vars(module).items()
                   if isinstance(obj, type) and issubclass(obj, unittest.TestCase)
                   and obj is not unittest.TestCase}
        self.assertEqual(
            classes,
            {"BooleanLiteralTest", "NullNoneTest", "CasedVariantTest",
             "GluedIdentifierTest", "ReservedSetTest", "CollectionTest"})
        loaded = unittest.defaultTestLoader.loadTestsFromModule(module)
        ids = [test.id() for test in _flatten(loaded)]
        self.assertGreaterEqual(len(ids), 17)
        for name in classes:
            with self.subTest(name=name):
                self.assertTrue(any(f".{name}." in test_id for test_id in ids))


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


if __name__ == "__main__":
    unittest.main()
