"""Feedback history identity on the 2.x compiler and render kind.

Two feedback sites in one program keep independent histories: the red solid
chain names its history "other", the noise chain names its own "hero".  A
program carrying BOTH chains must render pixel-identical to the program that
carries only the hero chain, because nothing in the red chain may bleed into
the hero history.  Each render is a fresh 8x8 frame: one frame per program,
so nothing here claims state survives across render calls.
"""

import json
import unittest
from pathlib import Path

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import render_dsl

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


if __name__ == "__main__":
    unittest.main()
