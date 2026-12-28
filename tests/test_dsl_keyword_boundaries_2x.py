"""Reserved-word boundaries in the 2.x DSL tokenizer.

Canonical 2.x reserves exactly `search`, `let`, `render`, `true`, `false` and
`subchain`. Chain-call names such as `write` and `write3d` are matched as
identifiers by the parser (see `parse_chain_tail`), and the DSL has no
control-flow statements, so words like `if` or `return` are plain identifiers
too. This module pins the exact token type of every reserved word and checks
that words merely *starting* with a reserved prefix stay single identifiers.
"""

import unittest

from noisemaker_cpu.dsl import tokenize_dsl

RESERVED = ["search", "let", "render", "true", "false", "subchain"]
RESERVED_PREFIX_ONLY = ["write", "write3d", "if", "elif", "else", "break",
                        "continue", "return"]
PREFIXED_IDENTIFIERS = ["trueValue", "falsehood", "searchPath", "let_1",
                        "renderTarget", "writeMode", "if_cond", "returnVal",
                        "subchainBody", "searchpath", "render2", "letx",
                        "truefalse"]
CASED_VARIANTS = ["TRUE", "FALSE", "True", "False", "Search", "LET",
                  "Render", "Subchain"]


def lexemes(source):
    return [(tok["type"], tok["lexeme"]) for tok in tokenize_dsl(source)
            if tok["type"] != "eof"]


class ReservedKeywordTest(unittest.TestCase):
    def test_reserved_words_are_keyword_tokens(self):
        for word in RESERVED:
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("keyword", word)])

    def test_booleans_are_keyword_tokens(self):
        self.assertEqual(lexemes("true false"), [("keyword", "true"),
                                                 ("keyword", "false")])

    def test_chain_names_and_unreserved_words_are_identifiers(self):
        for word in RESERVED_PREFIX_ONLY:
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_chain_names_stay_identifiers_after_a_dot(self):
        self.assertEqual(
            lexemes(".write(o0)"),
            [("punctuation", "."), ("identifier", "write"),
             ("punctuation", "("), ("surface", "o0"), ("punctuation", ")")],
        )
        self.assertEqual(
            [name for _, name in lexemes(".write3d(a, b)")],
            [".", "write3d", "(", "a", ",", "b", ")"],
        )
        self.assertEqual(
            [(t, n) for t, n in lexemes(".subchain(x)")],
            [("punctuation", "."), ("keyword", "subchain"),
             ("punctuation", "("), ("identifier", "x"), ("punctuation", ")")],
        )

    def test_reserved_word_before_punctuation_does_not_absorb_it(self):
        self.assertEqual(lexemes("subchain.subchain"),
                         [("keyword", "subchain"), ("punctuation", "."),
                          ("keyword", "subchain")])
        self.assertEqual(lexemes("true)"),
                         [("keyword", "true"), ("punctuation", ")")])


class KeywordPrefixIdentifierTest(unittest.TestCase):
    def test_prefixed_words_are_single_identifiers(self):
        for word in PREFIXED_IDENTIFIERS:
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_prefixed_words_share_one_token_and_never_a_keyword(self):
        for source in ("trueValue falsehood", "searchPath renderTarget",
                       "let_1 writeMode", "if_cond returnVal"):
            with self.subTest(source=source):
                first, second = source.split()
                types = [t for t, _ in lexemes(source)]
                self.assertEqual(types, ["identifier", "identifier"])
                self.assertEqual(lexemes(source),
                                 [("identifier", first),
                                  ("identifier", second)])

    def test_prefixed_identifier_in_argument_position(self):
        self.assertEqual(
            lexemes("solid(renderTarget: let_1)"),
            [("identifier", "solid"), ("punctuation", "("),
             ("identifier", "renderTarget"), ("punctuation", ":"),
             ("identifier", "let_1"), ("punctuation", ")")],
        )

    def test_surface_and_prefixed_identifier_do_not_fuse(self):
        self.assertEqual(lexemes("o0.writeMode"),
                         [("surface", "o0"), ("punctuation", "."),
                          ("identifier", "writeMode")])


class CaseSensitivityTest(unittest.TestCase):
    def test_uppercase_and_mixed_case_words_are_identifiers(self):
        for word in CASED_VARIANTS:
            with self.subTest(word=word):
                self.assertEqual(lexemes(word), [("identifier", word)])

    def test_cased_variants_next_to_true_keyword(self):
        self.assertEqual(lexemes("TRUE true"),
                         [("identifier", "TRUE"), ("keyword", "true")])
        self.assertEqual(lexemes("Search.search"),
                         [("identifier", "Search"), ("punctuation", "."),
                          ("keyword", "search")])


if __name__ == "__main__":
    unittest.main()
