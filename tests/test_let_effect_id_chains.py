"""Distinct `_id:` labels on let-bound effect chains (2.x, stdlib unittest).

`let a = feedback(_id: "first")` and `let b = feedback(_id: "second")` each
save a labelled effect.  When both lets are used, each use must keep its own
`state_key` and `elementKeys` entry instead of colliding on one key, while
reusing the *same* labelled let twice must still fail S011.  The effect chains
are written as `let a = feedback(...)` (the chain is bound by name and expanded
where it is used) so the label is written in the let value, the case S011
guards.  Covers both a feedback filter and a pointsEmit emitter.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import DslError
from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

FEEDBACK_FIRST_SECOND = (
    "search synth, filter\nseed 7\n"
    'let a = feedback(_id: "first", mix: 90)\n'
    'let b = feedback(_id: "second", mix: 90)\n'
    "noise().a().write(o0)\n"
    "noise().b().write(o1)\n"
    "render(o0)\n"
)

FEEDBACK_SAME_TWICE = (
    "search synth, filter\nseed 7\n"
    'let a = feedback(_id: "first", mix: 90)\n'
    "noise().a().write(o0)\n"
    "noise().a().write(o1)\n"
    "render(o0)\n"
)

FEEDBACK_BOTH_IN_ONE_CHAIN = (
    "search synth, filter\nseed 7\n"
    'let a = feedback(_id: "first", mix: 90)\n'
    'let b = feedback(_id: "second", mix: 90)\n'
    "noise().a().b().write(o0)\n"
    "render(o0)\n"
)

POINTS_FIRST_SECOND = (
    "search synth, points, render\nseed 7\n"
    'let e1 = pointsEmit(_id: "first")\n'
    'let e2 = pointsEmit(_id: "second")\n'
    "noise().e1().life().pointsRender().write(o0)\n"
    "noise().e2().life().pointsRender().write(o1)\n"
    "render(o0)\n"
)

POINTS_SAME_TWICE = (
    "search synth, points, render\nseed 7\n"
    'let e1 = pointsEmit(_id: "first")\n'
    "noise().e1().life().pointsRender().write(o0)\n"
    "noise().e1().life().pointsRender().write(o1)\n"
    "render(o0)\n"
)

POINTS_UNLABELLED = (
    "search synth, points, render\nseed 7\n"
    "let e1 = pointsEmit()\n"
    "noise().e1().life().pointsRender().write(o0)\n"
    "render(o0)\n"
)


def _effect_steps(plan):
    return [
        step
        for chain in plan["chains"]
        for step in chain["steps"]
        if step["kind"] == "effect"
    ]


def _keys(plan, effect_id):
    return [
        step["state_key"]
        for step in _effect_steps(plan)
        if step["effect_id"] == effect_id and "state_key" in step
    ]


class LetBoundFeedbackIdTest(unittest.TestCase):
    def test_distinct_ids_keep_distinct_state_keys_and_element_keys(self):
        plan = compile_dsl(FEEDBACK_FIRST_SECOND, EFFECTS)
        self.assertEqual(
            _keys(plan, "filter/feedback"),
            ["id_first@filter.feedback", "id_second@filter.feedback"],
        )
        self.assertEqual(
            plan["elementKeys"],
            {
                "first": {"op": "filter.feedback", "key": "id_first@filter.feedback"},
                "second": {"op": "filter.feedback", "key": "id_second@filter.feedback"},
            },
        )
        self.assertEqual(plan["diagnostics"], [])

    def test_distinct_ids_in_one_chain_do_not_collide_or_warn(self):
        plan = compile_dsl(FEEDBACK_BOTH_IN_ONE_CHAIN, EFFECTS)
        keys = _keys(plan, "filter/feedback")
        self.assertEqual(
            keys, ["id_first@filter.feedback", "id_second@filter.feedback"]
        )
        self.assertEqual(len(set(keys)), 2)
        self.assertEqual([d["code"] for d in plan["diagnostics"]], [])

    def test_reusing_the_same_labelled_let_fails_s011(self):
        with self.assertRaises(DslError) as raised:
            compile_dsl(FEEDBACK_SAME_TWICE, EFFECTS)
        error = raised.exception
        self.assertIn(
            '_id: "first" is in a \'let\' value used more than once', str(error)
        )
        self.assertEqual((error.line, error.column), (3, 23))
        self.assertIsNone(error.code)


class LetBoundPointsEmitIdTest(unittest.TestCase):
    def test_distinct_ids_keep_distinct_state_keys_and_element_keys(self):
        plan = compile_dsl(POINTS_FIRST_SECOND, EFFECTS)
        self.assertEqual(
            _keys(plan, "render/pointsEmit"),
            ["id_first@render.pointsEmit", "id_second@render.pointsEmit"],
        )
        self.assertEqual(
            plan["elementKeys"],
            {
                "first": {"op": "render.pointsEmit", "key": "id_first@render.pointsEmit"},
                "second": {"op": "render.pointsEmit", "key": "id_second@render.pointsEmit"},
            },
        )
        self.assertEqual(plan["diagnostics"], [])

    def test_reusing_the_same_labelled_let_fails_s011(self):
        with self.assertRaises(DslError) as raised:
            compile_dsl(POINTS_SAME_TWICE, EFFECTS)
        error = raised.exception
        self.assertIn(
            '_id: "first" is in a \'let\' value used more than once', str(error)
        )
        self.assertEqual((error.line, error.column), (3, 26))
        self.assertIsNone(error.code)

    def test_an_unlabelled_let_chain_carries_no_state_key(self):
        plan = compile_dsl(POINTS_UNLABELLED, EFFECTS)
        self.assertNotIn("elementKeys", plan)
        for step in _effect_steps(plan):
            self.assertNotIn("state_key", step, step["effect_id"])


if __name__ == "__main__":
    unittest.main()
