"""Duplicate and misordered top-level directives in the 2.x DSL.

Pins how the parser treats a repeated or late top-level directive:

* a second ``search`` -- the first search scope must never be replaced or
  merged, so the reparse fails closed with a directive diagnostic pointing at
  the second keyword (before this was checked it fell through to
  ``parse_chain`` and reported "Expected effect or IO function name", which
  described a call, not a directive);
* a ``search`` written after any other top-level statement;
* a second ``seed`` (P011) and a ``seed`` after other statements (P011);
* a second ``render(...)`` -- the first render target must never be repointed;
* ``gamut``/``shaders``/``migration`` written after chain statements, each
  reporting its own placement diagnostic.

Every rejection is a located ``DslError`` (a ``SyntaxError`` subclass): no
crash, no partially applied scope. Accepted programs stay deterministic across
repeated compiles.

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

    def assert_rejected(self, source, message, line, column):
        with self.assertRaises(DslError) as ctx:
            _compile(source)
        error = ctx.exception
        self.assertIn(message, str(error))
        self.assertEqual((error.line, error.column), (line, column))
        # Guard the defect this file was written for: a directive never
        # reports itself as a missing effect/call name.
        self.assertNotIn("Expected effect or IO function name", str(error))
        return error


class DuplicateSearchTests(_Rejects):
    def test_a_repeated_identical_search_is_a_duplicate_directive(self):
        error = self.assert_rejected(
            "search synth\nsearch synth\nnoise().write(o0)\nrender(o0)\n",
            "Only one search directive is allowed per program",
            2,
            1,
        )
        self.assertIsInstance(error, SyntaxError)

    def test_a_repeated_search_cannot_swap_or_extend_the_namespace_scope(self):
        # `filter` would resolve `blur()` if the second search replaced the
        # first, so the rejection has to happen at parse time.
        for second in ("search filter", "search synth, filter", "search render"):
            with self.subTest(second=second):
                self.assert_rejected(
                    f"search synth\n{second}\nnoise().write(o0)\nrender(o0)\n",
                    "Only one search directive is allowed per program",
                    2,
                    1,
                )
        self.assertEqual(_parse("search synth\nnoise().write(o0)\n")["search"], ["synth"])

    def test_a_search_after_a_chain_statement_is_rejected(self):
        self.assert_rejected(
            "search synth\nnoise().write(o0)\nsearch filter\nrender(o0)\n",
            "Only one search directive is allowed per program",
            3,
            1,
        )

    def test_a_search_after_render_is_rejected(self):
        self.assert_rejected(
            "search synth\nrender(o0)\nsearch synth\nnoise().write(o0)\n",
            "Only one search directive is allowed per program",
            3,
            1,
        )

    def test_a_search_after_a_let_binding_is_rejected(self):
        self.assert_rejected(
            "let x = 1\nsearch synth\nnoise().write(o0)\nrender(o0)\n",
            "'search' directive must appear before other statements",
            2,
            1,
        )

    def test_a_search_after_a_part_declaration_is_rejected(self):
        self.assert_rejected(
            "part edge {\n  .invert()\n}\nsearch synth\nnoise().write(o0)\nrender(o0)\n",
            "'search' directive must appear before other statements",
            4,
            1,
        )

    def test_a_lone_search_after_statements_does_not_merge_namespaces(self):
        # Nothing is silently reparsed: the parse stops at the keyword.
        with self.assertRaises(DslError) as ctx:
            _parse("search synth\nnoise().write(o0)\nsearch filter\n")
        self.assertEqual(len(ctx.exception.args), 1)


class DuplicateSeedTests(_Rejects):
    def test_a_repeated_seed_is_a_duplicate_directive(self):
        error = self.assert_rejected(
            "search synth\nseed 1\nseed 2\nnoise().write(o0)\nrender(o0)\n",
            "Only one seed directive is allowed per program",
            3,
            1,
        )
        self.assertEqual(error.code, "P011")

    def test_a_repeated_identical_seed_is_also_rejected(self):
        self.assert_rejected(
            "search synth\nseed 7\nseed 7\nnoise().write(o0)\nrender(o0)\n",
            "Only one seed directive is allowed per program",
            3,
            1,
        )

    def test_a_seed_after_a_chain_statement_is_rejected(self):
        error = self.assert_rejected(
            "search synth\nseed 1\nnoise().write(o0)\nseed 2\nrender(o0)\n",
            "Only one seed directive is allowed per program",
            4,
            1,
        )
        self.assertEqual(error.code, "P011")

    def test_a_seed_after_render_or_a_binding_is_rejected(self):
        for source, line in (
            ("search synth\nnoise().write(o0)\nseed 2\nrender(o0)\n", 3),
            ("search synth\nrender(o0)\nseed 2\n", 3),
            ("search synth\nlet x = 1\nseed 2\n", 3),
        ):
            with self.subTest(source=source):
                self.assert_rejected(
                    source,
                    "'seed' directive must appear before other statements",
                    line,
                    1,
                )


class DuplicateRenderTests(_Rejects):
    def test_a_repeated_render_does_not_repoint_the_surface(self):
        for source, line in (
            ("search synth\nrender(o0)\nrender(o0)\n", 3),
            ("search synth\nrender(o0)\nrender(o1)\n", 3),
            ("search synth\nnoise().write(o0)\nrender(o0)\nrender(o1)\n", 4),
            ("search synth\nnoise().write(o0)\nrender(o1)\nrender(o1)\n", 4),
        ):
            with self.subTest(source=source):
                self.assert_rejected(
                    source,
                    "Program may only declare one render surface",
                    line,
                    1,
                )

    def test_one_render_plus_a_write_keeps_the_declared_target(self):
        plan = _compile("search synth\nnoise().write(o0)\nrender(o1)\nsolid().write(o1)\n")
        self.assertEqual(plan["render_surface"], "o1")

    def test_one_render_before_the_chains_is_accepted(self):
        plan = _compile("search synth\nrender(o0)\nnoise().write(o0)\n")
        self.assertEqual(plan["render_surface"], "o0")


class DirectivesAfterChainsTests(_Rejects):
    def test_late_pragma_directives_report_their_own_placement_code(self):
        for directive, code in (
            ("gamut p3", "P012"),
            ("shaders 1", "P014"),
            ("migration 1", "P013"),
        ):
            with self.subTest(directive=directive):
                error = self.assert_rejected(
                    f"search synth\nnoise().write(o0)\n{directive}\nrender(o0)\n",
                    "must appear before other statements",
                    3,
                    1,
                )
                self.assertEqual(error.code, code)


class AcceptedProgramsStayDeterministicTests(unittest.TestCase):
    def test_repeated_compiles_of_one_valid_program_agree(self):
        source = "search synth, filter\nseed 7\nnoise(seed: 2).blur().write(o0)\nrender(o0)\n"
        first, second = _compile(source), _compile(source)
        self.assertEqual(first, second)
        self.assertEqual(first["search"], ["synth", "filter"])
        self.assertEqual(first["render_surface"], "o0")

    def test_the_program_seed_drives_the_plan_deterministically(self):
        seeds = {}
        for seed in (0, 7, 4294967295):
            source = f"search synth\nseed {seed}\nnoise().write(o0)\nrender(o0)\n"
            params = _compile(source)["chains"][0]["steps"][0]["params"]
            again = _compile(source)["chains"][0]["steps"][0]["params"]
            self.assertEqual(params, again)
            seeds[seed] = params["seed"]
            self.assertGreaterEqual(params["seed"], 0)
        # Distinct program seeds must not collapse onto one inherited value.
        self.assertEqual(len(set(seeds.values())), len(seeds), seeds)

    def test_two_seeds_in_a_row_do_not_leak_the_first_into_the_plan(self):
        with self.assertRaises(DslError):
            _compile("search synth\nseed 7\nseed 8\nnoise().write(o0)\nrender(o0)\n")
        # The single-seed program still yields the 7-seeded plan afterwards.
        params = _compile("search synth\nseed 7\nnoise().write(o0)\nrender(o0)\n")[
            "chains"
        ][0]["steps"][0]["params"]
        self.assertEqual(params["seed"], _compile(
            "search synth\nseed 7\nnoise().write(o0)\nrender(o0)\n"
        )["chains"][0]["steps"][0]["params"]["seed"])


if __name__ == "__main__":
    unittest.main()
