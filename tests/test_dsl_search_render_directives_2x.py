"""`search` and `render` directive edge cases in the 2.x DSL.

Pins the directive surface the JS parser exposes:

* a multi-namespace ``search`` keeps every namespace, in source order, and the
  order drives resolution (``blur`` from ``filter``, ``mashup`` from ``mixer``);
* a second ``search`` is refused as a duplicate directive (P004) instead of
  silently replacing the first scope;
* a ``search`` written after any other statement is a placement diagnostic;
* a trailing comma, a comma continued across a line break, or an empty
  namespace list is an invalid-namespace diagnostic (P004) rather than a
  confusing chain error;
* ``render(o7)`` is accepted for the last output ref, while ``render(foo)`` and
  ``render()`` demand an output reference and ``render(o0, o1)`` demands the
  closing paren.

Every rejection is a located ``DslError`` (a ``SyntaxError`` subclass); search
directive rejections carry ``code == "P004"`` and never the chain-parser
message ``Expected effect or IO function name``.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.parser import parse_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]


def _parse(source):
    return parse_dsl(source)


def _compile(source):
    return compile_dsl(source, EFFECTS)


class _Rejects(unittest.TestCase):
    """Shared assertion: the source fails as a located DslError."""

    def assert_rejected(self, source, message, line, column, code=None):
        with self.assertRaises(DslError) as ctx:
            _parse(source)
        error = ctx.exception
        self.assertIsInstance(error, SyntaxError)
        self.assertIn(message, str(error))
        self.assertEqual((error.line, error.column), (line, column))
        self.assertEqual(error.code, code)
        # A directive problem must never surface as a missing effect name.
        self.assertNotIn("Expected effect or IO function name", str(error))
        return error


class MultiNamespaceSearchTests(unittest.TestCase):
    def test_three_namespaces_survive_in_order(self):
        ast = _parse("search synth, filter, mixer\nnoise().write(o0)\nrender(o0)\n")
        self.assertEqual(ast["search"], ["synth", "filter", "mixer"])

    def test_three_namespaces_compile_and_resolve_in_that_order(self):
        plan = _compile(
            "search synth, filter, mixer\nnoise().blur().mashup().write(o7)\nrender(o7)\n"
        )
        self.assertEqual(plan["search"], ["synth", "filter", "mixer"])
        self.assertEqual(plan["render_surface"], "o7")
        effects = [step["effect_id"] for step in plan["chains"][0]["steps"] if "effect_id" in step]
        # `blur` only exists in filter, `mashup` only in mixer: both resolve.
        self.assertIn("filter/blur", effects)
        self.assertIn("mixer/mashup", effects)

    def test_a_single_namespace_is_still_a_one_element_list(self):
        self.assertEqual(_parse("search synth\nnoise().write(o0)\n")["search"], ["synth"])

    def test_the_namespace_list_ends_at_the_line_break(self):
        # The comma list is not allowed to swallow the next statement's name.
        ast = _parse("search synth, filter\nnoise().write(o0)\nrender(o0)\n")
        self.assertEqual(ast["search"], ["synth", "filter"])
        self.assertEqual(len(ast["chains"]), 1)

    def test_a_semicolon_terminator_is_accepted(self):
        ast = _parse("search synth, filter; noise().write(o0)\nrender(o0)\n")
        self.assertEqual(ast["search"], ["synth", "filter"])
        self.assertEqual(len(ast["chains"]), 1)


class DuplicateSearchTests(_Rejects):
    def test_a_second_search_is_a_duplicate_directive(self):
        self.assert_rejected(
            "search synth\nsearch filter\nnoise().write(o0)\nrender(o0)\n",
            "Only one search directive is allowed per program",
            2,
            1,
            "P004",
        )

    def test_a_second_search_cannot_extend_the_namespace_scope(self):
        for second in ("search synth", "search synth, filter", "search mixer"):
            with self.subTest(second=second):
                self.assert_rejected(
                    f"search synth\n{second}\nnoise().write(o0)\nrender(o0)\n",
                    "Only one search directive is allowed per program",
                    2,
                    1,
                    "P004",
                )

    def test_a_second_search_after_a_chain_is_still_a_duplicate(self):
        self.assert_rejected(
            "search synth\nnoise().write(o0)\nsearch filter\nrender(o0)\n",
            "Only one search directive is allowed per program",
            3,
            1,
            "P004",
        )

    def test_the_first_scope_is_untouched_by_the_rejection(self):
        with self.assertRaises(DslError):
            _compile("search synth\nsearch filter\nnoise().write(o0)\nrender(o0)\n")
        self.assertEqual(_parse("search synth\nnoise().write(o0)\n")["search"], ["synth"])


class MisorderedSearchTests(_Rejects):
    def test_a_search_after_a_chain_statement_is_rejected(self):
        self.assert_rejected(
            "noise().write(o0)\nsearch synth\nrender(o0)\n",
            "'search' directive must appear before other statements",
            2,
            1,
            "P004",
        )

    def test_a_search_after_a_binding_is_rejected(self):
        self.assert_rejected(
            "let x = 1\nsearch synth\nnoise().write(o0)\n",
            "'search' directive must appear before other statements",
            2,
            1,
            "P004",
        )


class EmptyNamespaceTests(_Rejects):
    def test_a_trailing_comma_at_eof_is_an_invalid_namespace(self):
        self.assert_rejected("search synth,", "Expected namespace after search", 1, 14, "P004")

    def test_a_trailing_comma_before_a_statement_is_an_invalid_namespace(self):
        # The comma list may not continue into a non-name statement head.
        self.assert_rejected(
            "search synth,\n3\nnoise().write(o0)\n",
            "Expected namespace after search",
            2,
            1,
            "P004",
        )

    def test_a_trailing_comma_before_a_chain_is_not_swallowed_as_a_namespace(self):
        # Ash 6bac04's case: `noise` is a name, so only the same-line rule stops
        # it from being read as the second namespace.
        self.assert_rejected(
            "search synth,\nnoise().write(o0)\nrender(o0)\n",
            "Expected namespace after search",
            2,
            1,
            "P004",
        )

    def test_a_trailing_comma_before_render_is_not_swallowed(self):
        self.assert_rejected(
            "search synth,\nrender(o0)\n",
            "Expected namespace after search",
            2,
            1,
            "P004",
        )

    def test_a_trailing_comma_before_a_namespace_like_word_is_still_rejected(self):
        self.assert_rejected(
            "search synth,\nfilter\nnoise().write(o0)\nrender(o0)\n",
            "Expected namespace after search",
            2,
            1,
            "P004",
        )

    def test_a_bare_search_is_an_invalid_namespace(self):
        self.assert_rejected("search", "Expected namespace after search", 1, 7, "P004")

    def test_an_empty_search_at_eof_is_an_invalid_namespace(self):
        self.assert_rejected("search\n", "Expected namespace after search", 2, 1, "P004")

    def test_a_leading_comma_is_an_invalid_namespace(self):
        self.assert_rejected("search ,\n", "Expected namespace after search", 1, 8, "P004")

    def test_a_number_in_the_namespace_list_is_an_invalid_namespace(self):
        self.assert_rejected("search synth, 3\n", "Expected namespace after search", 1, 15, "P004")


class RenderSurfaceTests(_Rejects):
    def test_render_accepts_the_last_output_ref(self):
        ast = _parse("search synth\nnoise().write(o7)\nrender(o7)\n")
        self.assertEqual(ast["render"]["name"], "o7")
        plan = _compile("search synth\nnoise().write(o7)\nrender(o7)\n")
        self.assertEqual(plan["render_surface"], "o7")

    def test_render_rejects_a_non_output_name(self):
        # Surface-reference errors belong to the render surface, not to P004.
        self.assert_rejected(
            "search synth\nrender(foo)\n", "Expected surface reference", 2, 8, None
        )

    def test_render_rejects_an_empty_argument_list(self):
        self.assert_rejected("search synth\nrender()\n", "Expected surface reference", 2, 8, None)

    def test_render_rejects_a_second_argument(self):
        self.assert_rejected(
            "search synth\nrender(o0, o1)\n", 'Expected ")"', 2, 10, None
        )

    def test_render_rejects_an_out_of_range_output_ref(self):
        self.assert_rejected(
            "search synth\nrender(o8)\n",
            "Surface reference must be o0 through o7",
            2,
            8,
            None,
        )


if __name__ == "__main__":
    unittest.main()
