"""Per-element `_seed:` (GAP-051 #30) against the 2.x compiler.

`_seed` is step metadata, not an effect parameter: a whole number 0 through
4294967295 that replaces the seed this element draws from, keyed at the
canonical op name so it does not combine with the program seed and does not
move with the element's occurrence index.  An authored `seed:` still wins,
`_skip` semantics are untouched, and a random call reports S013.
"""

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]
PREFIX = "search synth, mixer\nseed 7\n"


def _steps(body):
    return compile_dsl(f"{PREFIX}{body}\nrender(o0)", EFFECTS)["chains"][0]["steps"]


def _surface_name(ref):
    if isinstance(ref, (tuple, list)):
        return ref[-1]
    if isinstance(ref, dict):
        return ref.get("name")
    return ref


def _seeds(body):
    """Chain seeds in step order, with each inline texture's seeds nested."""
    collected = []
    for step in _steps(body):
        if "seed" in step.get("params", {}):
            collected.append(step["params"]["seed"])
        for inline in step.get("inlineChains") or ():
            collected.append([inner["params"].get("seed") for inner in inline["chain"]["steps"]])
    return collected


class ElementSeedDrawTests(unittest.TestCase):
    def test_local_seed_sets_the_only_element_draw(self):
        self.assertEqual(_seeds("noise(_seed: 9).write(o0)"), [92])

    def test_next_occurrence_keeps_its_program_seed(self):
        # The unseeded second `noise()` still draws from the program seed 7,
        # in occurrence order, exactly as it does without `_seed`.
        self.assertEqual(_seeds("noise(_seed: 9).noise().write(o0)"), [92, 22])

    def test_other_arguments_do_not_move_the_local_draw(self):
        self.assertEqual(_seeds("noise(_seed: 9, octaves: 3).write(o0)"), [92])

    def test_authored_seed_takes_precedence(self):
        self.assertEqual(_seeds("noise(seed: 5, _seed: 9).write(o0)"), [5])

    def test_inline_texture_draw_uses_its_own_local_seed(self):
        # Chain element keeps program seed 8; the inline blendTex noise draws 92.
        self.assertEqual(_seeds("noise().blendMode(blendTex: noise(_seed: 9)).write(o0)"), [8, [92]])

    def test_blend_texture_producer_is_wired_to_the_local_seed(self):
        steps = _steps("noise().blendMode(blendTex: noise(_seed: 9)).write(o0)")
        blend = next(step for step in steps if step.get("effect_id") == "mixer/blendMode")
        surface = _surface_name(blend["surfaces"]["blendTex"])
        producers = [e for e in blend.get("inlineChains") or () if e["surface"] == surface]
        self.assertEqual(len(producers), 1)
        inner = [s for s in producers[0]["chain"]["steps"] if s.get("kind") == "effect"]
        self.assertEqual([s["effect_id"] for s in inner], ["synth/noise"])
        self.assertEqual([s["params"]["seed"] for s in inner], [92])
        self.assertEqual(inner[0]["explicit_params"], ["_seed"])

    def test_same_local_seed_repeats_across_occurrences(self):
        self.assertEqual(_seeds("noise(_seed: 9).noise(_seed: 9).write(o0)"), [92, 92])

    def test_local_seed_does_not_reach_the_step_params(self):
        step = _steps("noise(_seed: 9).write(o0)")[0]
        self.assertNotIn("_seed", step["params"])
        self.assertEqual(step["explicit_params"], ["_seed"])


class ElementSeedValidationTests(unittest.TestCase):
    def test_full_uint32_range_is_accepted(self):
        for value, expected in ((0, 86), (4294967295, 17)):
            with self.subTest(value=value):
                self.assertEqual(_seeds(f"noise(_seed: {value}).write(o0)"), [expected])

    def test_negative_and_fractional_seeds_report_s012(self):
        for value in ("-1", "1.5", "4294967296"):
            with self.subTest(value=value):
                with self.assertRaises(DslError) as raised:
                    _steps(f"noise(_seed: {value}).write(o0)")
                self.assertEqual(raised.exception.code, "S012")
                self.assertIn("_seed must be a whole number from 0 to 4294967295", str(raised.exception))

    def test_random_call_reports_s013(self):
        with self.assertRaises(DslError) as raised:
            _steps("noise(_seed: randInt(1, 5)).write(o0)")
        self.assertEqual(raised.exception.code, "S013")


if __name__ == "__main__":
    unittest.main()
