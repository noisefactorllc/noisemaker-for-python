"""A `_id:` written inside a reused `let` value is reported at its declaration."""

import unittest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

HEADER = "search synth, render\nseed 7\n"
DIRECT = (
    HEADER
    + 'let a = noise(_id: "k")\n'
    + "a().write(o1)\n"
    + "a().write(o0)\n"
    + "render(o0)\n"
)
ALIASED = (
    HEADER
    + 'let a = noise(_id: "k")\n'
    + "let b = a\n"
    + "a().write(o1)\n"
    + "b().write(o0)\n"
    + "render(o0)\n"
)


class SeedAliasLocationTest(unittest.TestCase):
    def compiled_error(self, source):
        with self.assertRaises(DslError) as caught:
            compile_dsl(source, _meta()["effects"])
        return caught.exception

    def test_direct_reuse_reports_declaration(self):
        error = self.compiled_error(DIRECT)
        self.assertEqual((error.line, error.column), (3, 20))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_alias_reuse_reports_declaration(self):
        error = self.compiled_error(ALIASED)
        self.assertEqual((error.line, error.column), (3, 20))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_alias_single_use_keeps_element_id(self):
        source = (
            HEADER
            + 'let a = noise(_id: "k")\n'
            + "let b = a\n"
            + "b().write(o0)\n"
            + "render(o0)\n"
        )
        plan = compile_dsl(source, _meta()["effects"])
        steps = plan["chains"][0]["steps"]
        noise = [step for step in steps if step.get("effect_id") == "synth/noise"]
        self.assertEqual([step["element_id"] for step in noise], ["k"])

    def test_alias_declared_after_first_use_still_reports_declaration(self):
        # The alias appears between the two draws; the marker was already
        # charged by the first draw, so the alias's draw is the second use.
        source = (
            HEADER
            + 'let a = noise(_id: "k")\n'
            + "a().write(o1)\n"
            + "let b = a\n"
            + "b().write(o0)\n"
            + "render(o0)\n"
        )
        error = self.compiled_error(source)
        self.assertEqual((error.line, error.column), (3, 20))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_marker_nested_in_a_let_argument_reports_its_value(self):
        # A marker written inside a let's argument chain is still marked, and
        # reported where it was written rather than at the enclosing call.
        source = (
            "search synth, mixer, render\nseed 7\n"
            + 'let c = blendMode(blendTex: noise(_id: "k").noise())\n'
            + "noise().c().c().write(o0)\n"
            + "render(o0)\n"
        )
        error = self.compiled_error(source)
        self.assertEqual((error.line, error.column), (3, 40))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_part_body_marker_reused_by_two_uses_reports_its_value(self):
        # Each `use(...)` re-expands the part, so a labelled let in the body is
        # charged per use and reported at the marker inside the body.
        source = (
            HEADER
            + "part layer {\n"
            + '  let a = noise(_id: "k")\n'
            + "  a().write(o0)\n"
            + "}\n"
            + 'use(layer, _id: "left")\n'
            + 'use(layer, _id: "right")\n'
            + "render(o0)\n"
        )
        error = self.compiled_error(source)
        self.assertEqual((error.line, error.column), (4, 22))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_part_body_marker_used_once_scopes_its_state_key(self):
        source = (
            HEADER
            + "part layer {\n"
            + '  let a = noise(_id: "k")\n'
            + "  a().write(o0)\n"
            + "}\n"
            + 'use(layer, _id: "left")\n'
            + "render(o0)\n"
        )
        plan = compile_dsl(source, _meta()["effects"])
        noise = [
            step
            for chain in plan["chains"]
            for step in chain["steps"]
            if step.get("effect_id") == "synth/noise"
        ]
        self.assertEqual([step["element_id"] for step in noise], ["k"])
        self.assertEqual(
            [step["state_key"] for step in noise], ["id_left/k@synth.noise"]
        )

    def test_two_sibling_lets_sharing_a_marker_warn_instead_of_binding(self):
        # Neither let is reused, so no hard error: the first keeps the id and
        # the second is reported as a duplicate.
        source = (
            HEADER
            + 'let a = noise(_id: "k")\n'
            + 'let b = noise(_id: "k")\n'
            + "a().write(o0)\n"
            + "b().write(o1)\n"
            + "render(o0)\n"
        )
        plan = compile_dsl(source, _meta()["effects"])
        noise = [
            step
            for chain in plan["chains"]
            for step in chain["steps"]
            if step.get("effect_id") == "synth/noise"
        ]
        self.assertEqual(
            [step.get("element_id") for step in noise], ["k", None]
        )
        self.assertEqual(
            [d["code"] for d in plan["diagnostics"] or [] if d["code"] == "S010"],
            ["S010"],
        )

    def test_marker_charged_by_a_use_inside_another_lets_argument(self):
        # The second use of the marked let is the `a()` written inside another
        # let's argument, so the marker is still charged twice and the
        # rejection points at the authored `_id:`.
        source = (
            "search synth, mixer, render\nseed 7\n"
            + 'let a = noise(_id: "k")\n'
            + "let b = blendMode(blendTex: a())\n"
            + "a().write(o1)\n"
            + "b().write(o0)\n"
            + "render(o0)\n"
        )
        error = self.compiled_error(source)
        self.assertEqual((error.line, error.column), (3, 20))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_two_hop_alias_single_use_keeps_the_written_id(self):
        # `c` copies `b`, which copies the marked let: one draw charges the
        # marker once and keeps the written identity.
        source = (
            HEADER
            + 'let a = noise(_id: "k")\n'
            + "let b = a\n"
            + "let c = b\n"
            + "c().write(o0)\n"
            + "render(o0)\n"
        )
        plan = compile_dsl(source, _meta()["effects"])
        noise = [step for step in plan["chains"][0]["steps"] if step.get("effect_id") == "synth/noise"]
        self.assertEqual([step["element_id"] for step in noise], ["k"])
        self.assertEqual([step["state_key"] for step in noise], ["id_k@synth.noise"])
        self.assertEqual(plan["diagnostics"] or [], [])

    def test_part_body_alias_single_use_scopes_the_written_id(self):
        # An alias of a marked body let is charged once per part use, and the
        # enclosing use's `_id:` scopes the element key.
        source = (
            HEADER
            + "part layer {\n"
            + '  let a = noise(_id: "k")\n'
            + "  let b = a\n"
            + "  b().write(o0)\n"
            + "}\n"
            + 'use(layer, _id: "x")\n'
            + "render(o0)\n"
        )
        plan = compile_dsl(source, _meta()["effects"])
        noise = [
            step
            for chain in plan["chains"]
            for step in chain["steps"]
            if step.get("effect_id") == "synth/noise"
        ]
        self.assertEqual([step["element_id"] for step in noise], ["k"])
        self.assertEqual([step["state_key"] for step in noise], ["id_x/k@synth.noise"])
        self.assertEqual(plan["diagnostics"] or [], [])


if __name__ == "__main__":
    unittest.main()
