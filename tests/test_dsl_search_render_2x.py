"""Search directive ordering/duplication and ``render(oN)`` argument edges (2.x).

Complements ``test_dsl_search_render_directives_2x.py``: that module pins the
basic list/render grammar, this one pins placement inside a real header block,
the order-preserving list, the duplicate/misordered P004 blame token, and the
surface-reference arguments at both ends of the range.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.parser import parse_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

DUPLICATE = "Only one search directive is allowed per program"
MISORDERED = "'search' directive must appear before other statements"


def _parse(source):
    return parse_dsl(source)


def _plan(source):
    return compile_dsl(source, EFFECTS)


class _Rejects(unittest.TestCase):
    def assert_rejected(self, source, message, line, column, code):
        with self.assertRaises(DslError) as ctx:
            _parse(source)
        error = ctx.exception
        self.assertEqual(
            (error.code, error.line, error.column, str(error).split(": ", 1)[1]),
            (code, line, column, message),
        )
        with self.assertRaises(DslError):
            _plan(source)
        return error


class HeaderOrderTests(unittest.TestCase):
    def test_search_after_comments_and_blank_lines_keeps_namespace_order(self):
        source = "// lead\n\n/* block */\nsearch synth, filter, mixer\nnoise().write(o0)\nrender(o0)\n"
        ast = _parse(source)
        self.assertEqual(ast["search"], ["synth", "filter", "mixer"])
        self.assertEqual(ast["render"]["name"], "o0")
        self.assertEqual((ast["render"]["loc"]["line"], ast["render"]["loc"]["column"]), (6, 1))
        self.assertEqual(_plan(source)["search"], ["synth", "filter", "mixer"])

    def test_search_before_the_other_header_directives_compiles(self):
        source = (
            "search synth\nshaders 1.0\ngamut p3\nseed 42\n"
            "noise().write(o0)\nrender(o0)\n"
        )
        plan = _plan(source)
        self.assertEqual(plan["search"], ["synth"])
        self.assertEqual(plan["render_surface"], "o0")

    def test_leading_indent_and_a_bom_do_not_disturb_the_directive(self):
        self.assertEqual(_parse("  search synth\nnoise().write(o0)\n")["search"], ["synth"])
        self.assertEqual(
            _plan("\ufeffsearch synth\nnoise().write(o0)\nrender(o0)\n")["render_surface"], "o0"
        )

    def test_tabs_and_padding_between_namespaces_preserve_the_written_order(self):
        ast = _parse("search mixer,\tfilter\t,\tsynth\nnoise().write(o0)\nrender(o0)\n")
        self.assertEqual(ast["search"], ["mixer", "filter", "synth"])
        self.assertEqual(len(ast["chains"]), 1)
        self.assertEqual(
            _plan("search mixer, filter, synth\nnoise().mashup().blur().write(o0)\nrender(o0)\n")["search"],
            ["mixer", "filter", "synth"],
        )

    def test_a_statement_name_after_the_comma_list_is_not_a_namespace(self):
        # Only a same-line name extends the list; the next line starts a statement.
        ast = _parse("search synth, filter\nnoise().write(o0)\nrender(o0)\n")
        self.assertEqual(ast["search"], ["synth", "filter"])
        self.assertEqual([chain["calls"][0]["name"] for chain in ast["chains"]], ["noise"])


class DuplicateSearchPlacementTests(_Rejects):
    def test_duplicate_at_the_top_blames_the_second_keyword(self):
        self.assert_rejected("search synth\nsearch filter\nnoise().write(o0)\n", DUPLICATE, 2, 1, "P004")
        self.assert_rejected("search synth\nsearch\n", DUPLICATE, 2, 1, "P004")
        self.assert_rejected("search synth\nsearch filter\nsearch mixer\n", DUPLICATE, 2, 1, "P004")

    def test_duplicate_after_a_chain_blames_the_offending_token(self):
        self.assert_rejected(
            "search synth\nnoise().write(o0)\nsearch filter\nrender(o0)\n", DUPLICATE, 3, 1, "P004"
        )
        self.assert_rejected(
            "search synth\nnoise().write(o0)\n  search   filter\n", DUPLICATE, 3, 3, "P004"
        )
        self.assert_rejected(
            "search synth\nnoise().write(o0)\n;search filter\n", DUPLICATE, 3, 2, "P004"
        )

    def test_duplicate_after_a_binding_or_part_blames_the_offending_token(self):
        self.assert_rejected(
            "search synth\nlet x = 1\nsearch filter\nrender(o0)\n", DUPLICATE, 3, 1, "P004"
        )
        self.assert_rejected(
            "search synth\npart p { .invert() }\nsearch filter\n", DUPLICATE, 3, 1, "P004"
        )

    def test_duplicate_after_a_header_directive_is_still_a_duplicate(self):
        for header in ("seed 1", "shaders 1.0", "gamut p3"):
            with self.subTest(header=header):
                self.assert_rejected(
                    f"search synth\n{header}\nsearch filter\n", DUPLICATE, 3, 1, "P004"
                )

    def test_a_first_search_after_a_statement_is_misordered(self):
        self.assert_rejected("render(o0)\nsearch synth\n", MISORDERED, 2, 1, "P004")
        self.assert_rejected("part p { .invert() }\nsearch synth\n", MISORDERED, 2, 1, "P004")
        self.assert_rejected("let x = 1\nsearch synth\n", MISORDERED, 2, 1, "P004")

    def test_the_rejection_leaves_the_first_scope_intact(self):
        with self.assertRaises(DslError):
            _plan("search synth\nsearch filter\nnoise().write(o0)\n")
        self.assertEqual(_parse("search synth\nnoise().write(o0)\n")["search"], ["synth"])


class RenderArgumentTests(_Rejects):
    def test_every_output_surface_from_o0_to_o7_is_accepted(self):
        for index in range(8):
            with self.subTest(surface=index):
                source = f"search synth\nnoise().write(o{index})\nrender(o{index})\n"
                self.assertEqual(_parse(source)["render"]["name"], f"o{index}")
                self.assertEqual(_plan(source)["render_surface"], f"o{index}")

    def test_zero_padded_refs_are_accepted_and_kept_verbatim(self):
        for name in ("o00", "o07"):
            with self.subTest(name=name):
                self.assertEqual(_parse(f"search synth\nrender({name})\n")["render"]["name"], name)
                self.assertEqual(_plan(f"search synth\nrender({name})\n")["render_surface"], name)

    def test_padding_and_line_breaks_inside_the_call_are_fine(self):
        for source in (
            "search synth\nnoise().write(o0)\nrender( o0)\n",
            "search synth\nnoise().write(o0)\nrender(o0 )\n",
            "search synth\nnoise().write(o0)\nrender(\n o0\n)\n",
        ):
            with self.subTest(source=source):
                self.assertEqual(_plan(source)["render_surface"], "o0")

    def test_a_missing_argument_is_an_expected_surface_reference(self):
        self.assert_rejected("search synth\nrender()\n", "Expected surface reference", 2, 8, None)
        self.assert_rejected("search synth\nrender(\t)\n", "Expected surface reference", 2, 9, None)

    def test_a_non_surface_argument_is_an_expected_surface_reference(self):
        for argument in ("123", "0", "o", "oX", "true", "'o0'", "foo"):
            with self.subTest(argument=argument):
                self.assert_rejected(
                    f"search synth\nrender({argument})\n", "Expected surface reference", 2, 8, None
                )

    def test_an_out_of_range_surface_is_a_range_diagnostic(self):
        for argument in ("o8", "o10"):
            with self.subTest(argument=argument):
                self.assert_rejected(
                    f"search synth\nrender({argument})\n",
                    "Surface reference must be o0 through o7",
                    2,
                    8,
                    None,
                )

    def test_a_second_argument_is_rejected_at_the_leftover_token(self):
        self.assert_rejected("search synth\nrender(o0, o1)\n", 'Expected ")"', 2, 10, None)
        self.assert_rejected("search synth\nrender(o0,)\n", 'Expected ")"', 2, 10, None)
        self.assert_rejected("search synth\nrender(o0 o1)\n", 'Expected ")"', 2, 11, None)

    def test_render_before_the_chains_still_sets_the_surface(self):
        self.assertEqual(_plan("search synth\nrender(o1)\nnoise().write(o1)\n")["render_surface"], "o1")

    def test_a_second_render_does_not_repoint_the_surface(self):
        self.assert_rejected(
            "search synth\nnoise().write(o0)\nrender(o0)\nrender(o1)\n",
            "Program may only declare one render surface",
            4,
            1,
            None,
        )


if __name__ == "__main__":
    unittest.main()
