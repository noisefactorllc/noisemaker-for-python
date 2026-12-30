"""An unbound recursive texture argument fails at compile time (stdlib unittest).

`let c = blendMode(blendTex: c)` reads the binding it is declaring, so expanding
`c` recurses through its own argument without end. Engine pre.47 reports the
self-cycle instead of overflowing: a bare identifier is the automation cycle
path (S001), `c()` in value position is the texture recursion (S005). A `c` that
was bound before the declaration is captured under a private alias, so that
program still compiles.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta


def _effects():
    return _meta()["effects"]


def _compile(*statements, seed=7, search="synth, mixer"):
    source = "\n".join((f"search {search}", f"seed {seed}", *statements, "render(o0)"))
    return compile_dsl(source, _effects())


def _steps(program):
    return [step for chain in program["chains"] for step in chain["steps"]]


class UnboundRecursiveArgumentTest(unittest.TestCase):
    def test_bare_recursive_texture_argument_reports_an_automation_cycle(self):
        with self.assertRaises(DslError) as caught:
            _compile("let c = blendMode(blendTex: c)", "noise().c().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: c -> c", str(caught.exception))

    def test_called_recursive_texture_argument_reports_s005(self):
        with self.assertRaises(DslError) as caught:
            _compile("let c = blendMode(blendTex: c())", "noise().c().write(o0)")
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("c -> c", str(caught.exception))

    def test_a_previously_bound_c_is_captured_not_a_cycle(self):
        program = _compile(
            "let c = noise()", "let c = blendMode(blendTex: c)", "noise().c().write(o0)"
        )
        blend = [step for step in _steps(program) if step.get("effect_id") == "mixer/blendMode"]
        self.assertEqual(len(blend), 1)
        inline = blend[0].get("inlineChains") or []
        self.assertEqual(len(inline), 1)
        self.assertEqual(
            [step["effect_id"] for step in inline[0]["chain"]["steps"] if step["kind"] == "effect"],
            ["synth/noise"],
        )

    def test_an_unused_self_reference_is_rejected_at_declaration(self):
        # The blendTex read of `b` happens where `b` is declared, so the cycle is
        # reported even though no chain ever expands `b`.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let b = blendMode(blendTex: b)",
                "let c = noise()",
                "c().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: b -> b", str(caught.exception))

    def test_mutually_unused_lets_report_the_chain(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = blendMode(blendTex: b)",
                "let b = blendMode(blendTex: a)",
            )
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: b -> a -> b", str(caught.exception))

    def test_an_earlier_b_is_still_captured_and_the_draw_order_is_unchanged(self):
        # `b` is bound before the redeclaration, so the blendTex read captures it
        # and the program compiles. The control declares `b` once: the redeclared
        # let must add no draw slot, so `c` still draws the same seed.
        control = self._seeds(
            _compile("let b = noise()", "let c = noise()", "c().write(o0)", seed=8)
        )
        program = self._seeds(
            _compile(
                "let b = noise()",
                "let b = blendMode(blendTex: b)",
                "let c = noise()",
                "c().write(o0)",
                seed=8,
            )
        )
        self.assertEqual(program, control)
        self.assertEqual(program, [("synth/noise", 57)])

    def test_an_unused_called_self_reference_is_not_validated_eagerly(self):
        # `c()` in the unused let is only a texture recursion when that chain is
        # expanded, so this program still compiles; the noise draw is unchanged
        # from the same program without the let.
        control = self._seeds(_compile("noise().write(o0)", seed=8))
        program = self._seeds(
            _compile(
                "let c = blendMode(blendTex: c())",
                "noise().write(o0)",
                seed=8,
            )
        )
        self.assertEqual(program, control)
        self.assertEqual(program, [("synth/noise", 27)])

    def test_an_unused_non_surface_self_reference_compiles(self):
        # `colorMode` is an int, not a surface, so the self-read is not a texture
        # cycle: the unused let compiles and the program still draws once.
        program = _compile(
            "let mono = noise(colorMode: mono)",
            "noise().write(o0)",
            seed=8,
        )
        self.assertEqual([step["effect_id"] for step in _steps(program) if step["kind"] == "effect"],
                         ["synth/noise"])

    def test_a_forward_surface_read_is_resolved_by_a_later_redeclaration(self):
        # `a` reads `b` before `b` exists, but the `b` that is current when `a`
        # would expand is `noise()`, so no cycle is reported at declaration; a
        # later `b` reading `a` is a redeclaration and keeps its capture.
        program = _compile(
            "let a = blendMode(blendTex: b)",
            "let b = noise()",
            "let b = blendMode(blendTex: a)",
            "noise().write(o0)",
            seed=8,
        )
        self.assertEqual([step["effect_id"] for step in _steps(program) if step["kind"] == "effect"],
                         ["synth/noise"])

    def test_a_recursive_texture_argument_after_a_generator_reports_s005(self):
        # GAP-838: the recursive saved texture is not the first element of the
        # chain. `noise().c()` inside the let that declares `c` still names the
        # binding being expanded, so it is a texture recursion (S005), reported
        # rather than overflowing.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let c = blendMode(blendTex: noise().c())",
                "noise().c().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: c -> c", str(caught.exception))

    def test_mutual_recursion_after_a_generator_reports_s005(self):
        # Both lets are reached through a generator call (`noise().b()`,
        # `noise().a()`) in the chain that starts the recursion, so the repeat is
        # a texture cycle, not an automation one.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = blendMode(blendTex: noise().b())",
                "let b = blendMode(blendTex: noise().a())",
                "noise().a().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: a -> b -> a", str(caught.exception))

    def test_three_way_generator_recursion_reports_the_whole_cycle(self):
        # Each hop is through a generator call, so every repeat is a texture
        # cycle; the label lists the bindings expanded, not just the repeat.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = blendMode(blendTex: noise().b())",
                "let b = blendMode(blendTex: noise().c())",
                "let c = blendMode(blendTex: noise().a())",
                "noise().a().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: a -> b -> c -> a", str(caught.exception))

    def test_a_saved_texture_read_twice_is_sibling_reuse_not_a_cycle(self):
        # `a` is bound before the chain that reads it, so both reads capture the
        # saved texture instead of expanding the let being declared. Engine
        # pre.27 compiles this; the reads are one chain object entered twice
        # sequentially, not a chain still expanding.
        program = _compile(
            "let a = blendMode(blendTex: noise())",
            "noise().a(blendTex: noise().a()).write(o0)",
            search="synth, mixer, filter",
        )
        self.assertEqual(
            self._effect_ids(program),
            ["synth/noise", "mixer/blendMode", "synth/noise", "mixer/blendMode", "synth/noise"],
        )

    def test_a_duplicate_label_cycle_lists_every_name_once(self):
        # `b` is reached as `b'` (captured) and again as `b`, while `a` is the
        # chain that started the expansion. The cycle starts at the entry that
        # repeats, so no label is duplicated inside the cycle.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let b = blendMode(blendTex: solid().a(blendTex: noise().b()))",
                "let a = b(blendTex: b)",
                "noise().blur().a().write(o0)",
                search="synth, mixer, filter",
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertEqual(
            str(caught.exception).split(": ", 1)[1],
            "Texture argument cycle detected: b -> a -> b",
        )

    def test_a_saved_texture_chain_is_still_accepted(self):
        # Preserved acceptance: `c` is bound before `d` reads it through a
        # generator call, so `d` captures it and the program compiles.
        program = _compile(
            "let c = blur()",
            "let d = blendMode(blendTex: noise().c())",
            "noise().d().write(o0)",
            search="synth, mixer, filter",
        )
        self.assertEqual(
            [step["effect_id"] for step in _steps(program) if step["kind"] == "effect"],
            ["synth/noise", "mixer/blendMode"],
        )

    def test_a_cycle_inside_a_use_scope_names_the_binding(self):
        # A `use()` scope prefixes every draw key it expands with `use@...`, so the
        # cycle label must still name the binding a reader wrote, not the draw key.
        with self.assertRaises(DslError) as caught:
            _compile(
                "part layer {",
                "  let c = blendMode(blendTex: c())",
                "  noise().c().write(o0)",
                "}",
                'use(layer, _id: "L")',
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: c -> c", str(caught.exception))

    def test_a_mutual_cycle_inside_a_use_scope_names_both_bindings(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "part layer {",
                "  let a = blendMode(blendTex: noise().b())",
                "  let b = blendMode(blendTex: noise().a())",
                "  noise().a().write(o0)",
                "}",
                'use(layer, _id: "L")',
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: a -> b -> a", str(caught.exception))

    def test_a_redeclared_binding_inside_a_use_scope_labels_the_new_let(self):
        # The top-level `let d = noise()` makes the inner `d` a redeclaration,
        # whose let key carries a `#2` suffix; the label drops the suffix so the
        # cycle reads `d -> e -> d` rather than exposing the draw-key spelling.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let d = noise()",
                "part layer {",
                "  let d = blendMode(blendTex: noise().e())",
                "  let e = blendMode(blendTex: noise().d())",
                "  noise().d().write(o0)",
                "}",
                'use(layer, _id: "L")',
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: d -> e -> d", str(caught.exception))

    def test_a_self_read_reached_through_a_later_copy_reports_s001_at_the_argument(self):
        # `let a = blendMode(blendTex: c)` reads a name no earlier let declares,
        # so it is left alone; `let c = a()` then copies that partial, and the
        # copy's expansion reads its own binding. The cycle is the automation
        # path at the argument token, not a texture cycle.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = blendMode(blendTex: c)",
                "let c = a()",
                "noise().c().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S001")
        self.assertEqual(
            str(caught.exception).split(": ", 1)[1],
            "Automation cycle detected: c -> c",
        )
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 29))

    def test_the_same_forward_read_compiles_when_no_copy_expands_it(self):
        # Control for the case above: identical lets, nothing expands the copy.
        program = _compile(
            "let a = blendMode(blendTex: c)",
            "let c = a()",
            "noise().write(o0)",
        )
        self.assertEqual(
            [step["effect_id"] for step in _steps(program) if step["kind"] == "effect"],
            ["synth/noise"],
        )

    @staticmethod
    def _effect_ids(program):
        def walk(steps):
            found = []
            for step in steps:
                if step["kind"] == "effect":
                    found.append(step["effect_id"])
                for bundle in step.get("inlineChains") or []:
                    found.extend(walk(bundle["chain"]["steps"]))
            return found

        return [effect_id for chain in program["chains"] for effect_id in walk(chain["steps"])]

    @staticmethod
    def _seeds(program):
        return [
            (step["effect_id"], step["params"]["seed"])
            for step in _steps(program)
            if step["kind"] == "effect"
        ]


if __name__ == "__main__":
    unittest.main()
