"""Quoted `_id:` emitter names in exported particle programs (stdlib unittest, offline).

A particle program labels its emitter with `_id:` and reuses the same element
identity through `pointsRender()`. The name is compared as decoded text, so a
double-quoted id must produce the same plan as a single-quoted one, and an
unlabelled emitter must own no identity at all.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import CpuRenderer, _meta


def _effects():
    return _meta()["effects"]


def _program(emit_call):
    return (
        "search synth, points, render\n"
        f"noise(seed: 8).{emit_call}.life().pointsRender().write(o0)\n"
        "render(o0)\n"
    )


CONTROL = _program("pointsEmit()")


def _steps(plan):
    return plan["chains"][0]["steps"]


def _emit_step(plan):
    for step in _steps(plan):
        if step.get("effect_id") == "render/pointsEmit":
            return step
    raise AssertionError("compiled plan has no render.pointsEmit step")


class QuotedEmitterNameTest(unittest.TestCase):
    def test_double_quoted_name_matches_single_quoted_plan(self):
        single = compile_dsl(_program("pointsEmit(_id: 'emit')"), _effects())
        double = compile_dsl(_program('pointsEmit(_id: "emit")'), _effects())
        self.assertEqual(single["elementKeys"], double["elementKeys"])
        self.assertEqual(single["elementKeys"], {"emit": {"op": "render.pointsEmit", "key": "id_emit@render.pointsEmit"}})
        self.assertEqual(_emit_step(single)["state_key"], _emit_step(double)["state_key"])

    def test_quoted_emitter_owns_identity_distinct_from_unlabelled_control(self):
        control = compile_dsl(CONTROL, _effects())
        self.assertNotIn("elementKeys", control)
        self.assertNotIn("state_key", _emit_step(control))
        for quoted in ("'emit'", '"emit"'):
            labelled = compile_dsl(_program(f"pointsEmit(_id: {quoted})"), _effects())
            self.assertEqual(_emit_step(labelled)["state_key"], "id_emit@render.pointsEmit")
            self.assertNotEqual(_emit_step(labelled).get("state_key"), _emit_step(control).get("state_key"))
            self.assertEqual(set(labelled["elementKeys"]), {"emit"})


    def test_local_seed_does_not_move_the_element_key(self):
        # `_seed` only restarts draw keys; the element identity stays put.
        for local in ("0", "1", "12345", "4294967295"):
            plan = compile_dsl(_program(f'pointsEmit(_id: "emit", _seed: {local})'), _effects())
            self.assertEqual(_emit_step(plan)["state_key"], "id_emit@render.pointsEmit", local)
            self.assertEqual(plan["elementKeys"], {"emit": {"op": "render.pointsEmit", "key": "id_emit@render.pointsEmit"}}, local)
            self.assertEqual(plan["diagnostics"], [], local)

    def test_local_seed_outside_u32_is_rejected(self):
        for bad in ("4294967296", "-1", "1.5"):
            source = _program(f'pointsEmit(_id: "emit", _seed: {bad})')
            with self.assertRaises(DslError) as caught:
                compile_dsl(source, _effects())
            self.assertEqual(caught.exception.code, "S012", bad)

    def test_repeated_label_warns_and_drops_positional_identity(self):
        # Two emitters sharing one `_id` cannot both own the same history: the
        # compiler warns S010 and only the first keeps the label.
        source = (
            "search synth, points, render\n"
            'noise().pointsEmit(_id: "x").life().pointsRender().write(o0)\n'
            'noise().pointsEmit(_id: "x").life().pointsRender().write(o1)\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual([diagnostic["code"] for diagnostic in plan["diagnostics"]], ["S010"])
        self.assertEqual(plan["elementKeys"], {"x": {"op": "render.pointsEmit", "key": "id_x@render.pointsEmit"}})
        emitters = [
            step
            for chain in plan["chains"]
            for step in chain["steps"]
            if step.get("effect_id") == "render/pointsEmit"
        ]
        self.assertEqual(len(emitters), 2)
        self.assertEqual([step.get("state_key") for step in emitters], ["id_x@render.pointsEmit", None])
        self.assertEqual(CpuRenderer.key_of(emitters[1], emitters[1]["stepIndex"]), f"node_{emitters[1]['stepIndex']}")

    def test_part_scoped_emitter_key_matches_renderer_key_of(self):
        # Two `use` sites of one part re-run the same emitter label; the scoped
        # identities must differ, and `key_of` must reproduce the compiler key
        # so the renderer allocates history under the same name.
        source = (
            "search synth, points, render\n"
            "part layer {\n"
            '  noise().pointsEmit(_id: "emit").life().pointsRender().write(o0)\n'
            "}\n"
            'use(layer, _id: "left")\n'
            'use(layer, _id: "right")\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(plan["diagnostics"], [])
        self.assertEqual(
            plan["elementKeys"],
            {
                "left/emit": {"op": "render.pointsEmit", "key": "id_left/emit@render.pointsEmit"},
                "right/emit": {"op": "render.pointsEmit", "key": "id_right/emit@render.pointsEmit"},
            },
        )
        emitters = [
            step
            for chain in plan["chains"]
            for step in chain["steps"]
            if step.get("effect_id") == "render/pointsEmit"
        ]
        self.assertEqual(len(emitters), 2)
        self.assertEqual([step["idScope"] for step in emitters], ["left", "right"])
        for step in emitters:
            self.assertEqual(CpuRenderer.key_of(step, step["stepIndex"]), step["state_key"])
            self.assertEqual(
                CpuRenderer().state_keys_of(step, step["stepIndex"]),
                {name: step["state_key"] + "_" + name for name in ("global_xyz", "global_vel", "global_rgba")},
            )
        self.assertNotEqual(emitters[0]["state_key"], emitters[1]["state_key"])

    def test_trailing_newline_is_not_part_of_the_identifier(self):
        # A triple-quoted literal can carry a real newline, and a `$`-anchored
        # id pattern would accept it as ending right before the break: the id
        # would then be "emit\n" and key history under "id_emit\n@...", a name
        # no single-line spelling can reproduce. It must be refused instead.
        for literal in ('"""emit\n"""', '"""emit\r\n"""', '"""emit\r"""'):
            with self.subTest(literal=literal):
                with self.assertRaises(DslError) as caught:
                    compile_dsl(_program(f"pointsEmit(_id: {literal})"), _effects())
                self.assertEqual(caught.exception.code, "S001")

    def test_triple_quoted_id_without_a_break_still_keys_history(self):
        plan = compile_dsl(_program('pointsEmit(_id: """emit""")'), _effects())
        self.assertEqual(plan["elementKeys"], {"emit": {"op": "render.pointsEmit", "key": "id_emit@render.pointsEmit"}})
        self.assertEqual(_emit_step(plan)["state_key"], "id_emit@render.pointsEmit")

    def test_reused_label_across_effect_ops_keeps_first_owner(self):
        # One `_id` on different effect ops still collides (S010): the identity
        # map keys by decoded name, so the later emitter falls back to node_N.
        source = (
            "search synth, points, render\n"
            'noise(_id: "e").write(o0)\n'
            'read(o0).pointsEmit(_id: "e").life().pointsRender().write(o1)\n'
            "render(o1)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual([diagnostic["code"] for diagnostic in plan["diagnostics"]], ["S010"])
        self.assertEqual(plan["elementKeys"], {"e": {"op": "synth.noise", "key": "id_e@synth.noise"}})
        emitter = next(
            step
            for chain in plan["chains"]
            for step in chain["steps"]
            if step.get("effect_id") == "render/pointsEmit"
        )
        self.assertNotIn("state_key", emitter)
        self.assertEqual(
            CpuRenderer.key_of(emitter, emitter["stepIndex"]), f"node_{emitter['stepIndex']}"
        )
        self.assertEqual(
            CpuRenderer().state_keys_of(emitter, emitter["stepIndex"]),
            {
                "global_xyz": f"node_{emitter['stepIndex']}_global_xyz",
                "global_vel": f"node_{emitter['stepIndex']}_global_vel",
                "global_rgba": f"node_{emitter['stepIndex']}_global_rgba",
            },
        )


if __name__ == "__main__":
    unittest.main()
