"""Feedback history identity on the 2.x compiler and render kind.

Two feedback sites in one program keep independent histories: the red solid
chain names its history "other", the noise chain names its own "hero".  A
program carrying BOTH chains must render pixel-identical to the program that
carries only the hero chain, because nothing in the red chain may bleed into
the hero history.  Each render is a fresh 8x8 frame: one frame per program,
so nothing here claims state survives across render calls.

The reorder cases widen that: inserting an unrelated chain ahead of a
labelled feedback must not move the state key its history is allocated
under, while the same insertion does move an unlabelled feedback, whose key
is derived from its node index.  Those cases read the compiled plan and the
key the renderer derives from a step, never a frame: the feedback kernel
costs ~38 s per 8x8 render on this sandbox, so adding frames here would blow
any reasonable module budget.  The single frame comparison below is the
pre-existing hero/unlabelled pair.
"""

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import CpuRenderer, render_dsl

_EFFECTS = json.loads(
    (Path(__file__).resolve().parents[1] / "src" / "noisemaker_cpu" / "bundle" / "metadata.json").read_text()
)["effects"]

SIZE = 8
TIME = 0.25
MIX = 90

BOTH = (
    "search synth, filter\n"
    'solid(color: #ff0000).feedback(_id: "other", mix: 90).write(o1)\n'
    'noise().feedback(_id: "hero", mix: 90).write(o0)\n'
    "render(o0)\n"
)

HERO_ONLY = (
    "search synth, filter\n"
    'noise().feedback(_id: "hero", mix: 90).write(o0)\n'
    "render(o0)\n"
)


def _render_bytes(source):
    return render_dsl(source, width=SIZE, height=SIZE, seed=1, time=TIME).to_rgba8()


def _feedback_steps(source):
    plan = compile_dsl(source, _EFFECTS)
    return [
        step
        for chain in plan["chains"]
        for step in chain["steps"]
        if step.get("kind") == "effect" and step["effect_id"] == "filter/feedback"
    ]


class TestFeedbackIdentity(unittest.TestCase):
    def test_both_histories_compile_with_distinct_ids_and_a_visible_mix(self):
        steps = _feedback_steps(BOTH)
        self.assertEqual(len(steps), 2)
        keys = [step["state_key"] for step in steps]
        self.assertEqual(keys, ["id_other@filter.feedback", "id_hero@filter.feedback"])
        self.assertNotEqual(keys[0], keys[1])
        for step in steps:
            # The mix is stated, not inherited from a zero default.
            self.assertIn("mix", step["explicit_params"])
            self.assertEqual(step["params"]["mix"], MIX)

    def test_hero_history_matches_the_program_with_both_chains(self):
        both = _render_bytes(BOTH)
        alone = _render_bytes(HERO_ONLY)
        self.assertEqual(len(alone), SIZE * SIZE * 4)
        self.assertEqual(len(both), SIZE * SIZE * 4)
        # A blank or flat frame would make the equality below vacuous.
        self.assertGreater(len(set(alone)), 1, "the hero frame must carry real content")
        self.assertEqual(alone, both, "the red chain must not reach the hero history")

    def test_alone_program_drops_only_the_red_chain(self):
        steps = _feedback_steps(HERO_ONLY)
        self.assertEqual([step["state_key"] for step in steps], ["id_hero@filter.feedback"])
        self.assertEqual(steps[0]["params"]["mix"], MIX)


HERO_AFTER_OUTPUT = (
    "search synth, filter\n"
    "noise().write(o1)\n"
    'noise().feedback(_id: "hero", mix: 90).write(o0)\n'
    "render(o0)\n"
)

HERO_AFTER_BLUR = (
    "search synth, filter\n"
    'noise().blur(radiusX: 2, radiusY: 2).feedback(_id: "hero", mix: 90).write(o0)\n'
    "render(o0)\n"
)

PLAIN_SOLO = (
    "search synth, filter\n"
    "noise().feedback(mix: 90).write(o0)\n"
    "render(o0)\n"
)

PLAIN_AFTER_OUTPUT = (
    "search synth, filter\n"
    "noise().write(o1)\n"
    "noise().feedback(mix: 90).write(o0)\n"
    "render(o0)\n"
)

TWO_LABELS = (
    "search synth, filter\n"
    'noise().feedback(_id: "hero", mix: 90).write(o1)\n'
    'noise().feedback(_id: "other", mix: 20).write(o0)\n'
    "render(o0)\n"
)

PART_TWICE = (
    "search synth, filter\n"
    "part layer {\n"
    '  noise().feedback(_id: "hero", mix: 90).write(o0)\n'
    "}\n"
    'use(layer, _id: "left")\n'
    'use(layer, _id: "right")\n'
    "render(o0)\n"
)

def _self_tex_keys(source):
    """The self-texture state key of each feedback step, in step order.

    The key is what the renderer allocates history under, so a labelled
    feedback that keeps its key across a reorder keeps its history.
    """
    renderer = CpuRenderer()
    return [
        (renderer.state_keys_of(step, step["stepIndex"]) or {}).get("_selfTex")
        for step in _feedback_steps(source)
    ]


class TestFeedbackKeyReorder(unittest.TestCase):
    def test_labelled_key_is_pinned_to_its_id_across_reorder(self):
        # The node index really does move; the labelled key does not.
        self.assertEqual([step["stepIndex"] for step in _feedback_steps(HERO_ONLY)], [1])
        self.assertEqual([step["stepIndex"] for step in _feedback_steps(HERO_AFTER_OUTPUT)], [3])
        self.assertEqual([step["stepIndex"] for step in _feedback_steps(HERO_AFTER_BLUR)], [2])
        alone = _self_tex_keys(HERO_ONLY)
        self.assertEqual(alone, ["id_hero@filter.feedback__selfTex"])
        self.assertEqual(_self_tex_keys(HERO_AFTER_OUTPUT), alone)
        self.assertEqual(_self_tex_keys(HERO_AFTER_BLUR), alone)

    def test_labelled_step_survives_reorder(self):
        steps = _feedback_steps(HERO_AFTER_BLUR)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["state_key"], "id_hero@filter.feedback")
        self.assertEqual(steps[0]["params"]["mix"], MIX)
        self.assertNotIn("node", steps[0]["state_key"])

    def test_unlabelled_key_shifts_with_node_index(self):
        self.assertEqual(_self_tex_keys(PLAIN_SOLO), ["node_1__selfTex"])
        self.assertEqual(_self_tex_keys(PLAIN_AFTER_OUTPUT), ["node_3__selfTex"])
        self.assertNotEqual(_self_tex_keys(PLAIN_SOLO), _self_tex_keys(PLAIN_AFTER_OUTPUT))
        # An unlabelled step carries no element identity to key history on.
        self.assertIsNone(_feedback_steps(PLAIN_SOLO)[0].get("state_key"))

    def test_part_use_sites_keep_distinct_renderer_keys(self):
        # One part holding one labelled feedback, used twice: both steps carry
        # element_id "hero", so only the enclosing use path can separate them.
        # The renderer derives history from the step, so its key must agree with
        # the compiler's state_key instead of collapsing both onto id_hero.
        steps = _feedback_steps(PART_TWICE)
        self.assertEqual([step["element_id"] for step in steps], ["hero", "hero"])
        self.assertEqual([step["idScope"] for step in steps], ["left", "right"])
        self.assertEqual(
            [step["state_key"] for step in steps],
            ["id_left/hero@filter.feedback", "id_right/hero@filter.feedback"],
        )
        keys = [_self_tex_keys(PART_TWICE)[index] for index in range(2)]
        self.assertEqual(
            keys,
            ["id_left/hero@filter.feedback__selfTex", "id_right/hero@filter.feedback__selfTex"],
        )
        self.assertNotEqual(keys[0], keys[1], "two use sites must not share one history")

    def test_renderer_key_matches_compiler_state_key(self):
        renderer = CpuRenderer()
        for source in (BOTH, HERO_ONLY, TWO_LABELS, PART_TWICE):
            for step in _feedback_steps(source):
                self.assertEqual(renderer.key_of(step, step["stepIndex"]), step["state_key"])

    def test_scoped_key_leaves_an_unlabelled_step_on_its_node_index(self):
        # idScope alone carries no element identity: an unlabelled step still
        # keys history by node index, so a scope never invents an id_ key.
        step = {"kind": "effect", "effect_id": "filter/feedback", "idScope": "left"}
        self.assertEqual(CpuRenderer.key_of(step, 3), "node_3")

    def test_nested_use_paths_keep_two_level_scope_keys_apart(self):
        # Two levels of `use` scope the one labelled feedback: the whole use
        # path, not just its last segment, must reach both the compiler key and
        # the renderer key, so neither history collapses onto another.
        nested = (
            "search synth, filter\n"
            "part inner {\n"
            '  noise().feedback(_id: "hero", mix: 90)\n'
            "}\n"
            "part outer {\n"
            '  use(inner, _id: "mid")\n'
            "}\n"
            'use(outer, _id: "top").write(o0)\n'
            'use(outer, _id: "top2").write(o0)\n'
            "render(o0)\n"
        )
        steps = _feedback_steps(nested)
        self.assertEqual([step["idScope"] for step in steps], ["top/mid", "top2/mid"])
        self.assertEqual(
            [step["state_key"] for step in steps],
            ["id_top/mid/hero@filter.feedback", "id_top2/mid/hero@filter.feedback"],
        )
        self.assertEqual(_self_tex_keys(nested), [
            "id_top/mid/hero@filter.feedback__selfTex",
            "id_top2/mid/hero@filter.feedback__selfTex",
        ])
        self.assertEqual(
            sorted(compile_dsl(nested, _EFFECTS)["elementKeys"]),
            ["top/mid/hero", "top2/mid/hero"],
        )

    def test_duplicate_id_falls_back_to_the_node_key(self):
        # A second `_id` of the same spelling cannot share the first one's
        # history: it warns (S010) and keys by node index instead, so the two
        # feedback steps never resolve to one state key.
        duplicate = (
            "search synth, filter\n"
            'noise().feedback(_id: "hero", mix: 90).write(o1)\n'
            'noise().feedback(_id: "hero", mix: 20).write(o0)\n'
            "render(o0)\n"
        )
        steps = _feedback_steps(duplicate)
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[0]["state_key"], "id_hero@filter.feedback")
        self.assertIsNone(steps[1].get("state_key"))
        self.assertEqual(steps[1].get("element_id"), None)
        keys = _self_tex_keys(duplicate)
        self.assertEqual(keys[0], "id_hero@filter.feedback__selfTex")
        self.assertNotEqual(keys[0], keys[1])
        codes = [d["code"] for d in compile_dsl(duplicate, _EFFECTS)["diagnostics"]]
        self.assertEqual(codes, ["S010"])

    def test_second_label_keeps_an_independent_key(self):
        self.assertEqual(
            _self_tex_keys(TWO_LABELS),
            ["id_hero@filter.feedback__selfTex", "id_other@filter.feedback__selfTex"],
        )
        element_keys = compile_dsl(TWO_LABELS, _EFFECTS)["elementKeys"]
        self.assertEqual(sorted(element_keys), ["hero", "other"])
        self.assertEqual(element_keys["hero"]["key"], "id_hero@filter.feedback")
        self.assertEqual(element_keys["other"]["key"], "id_other@filter.feedback")


if __name__ == "__main__":
    unittest.main()
