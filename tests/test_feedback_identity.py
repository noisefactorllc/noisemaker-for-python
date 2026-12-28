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
import unittest
from pathlib import Path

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
