"""Iteration grouping and schedule invariants.

Written against stdlib `unittest` so the documented
`python3 -m unittest tests/test_iteration.py` command really runs them; the
earlier pytest-function form (module-level `import pytest`, `mark.parametrize`)
raised ModuleNotFoundError at import time in a plain interpreter, which made
the module uncollectable rather than green.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.iteration import (
    ITERATION_DELTA_TIME,
    compute_iteration_groups,
    is_particle_state_name,
    iteration_schedule,
)


def _effect(effect_id):
    return {"kind": "effect", "effect_id": effect_id}


def _noise3d(speed):
    return {"kind": "effect", "effect_id": "synth3d/noise3d", "params": {"speed": speed}}


def _flow3d(iteration_count):
    return {"kind": "effect", "effect_id": "filter3d/flow3d", "params": {"iterationCount": iteration_count}}


FLOW3D_EFFECTS = {
    # speed defaults to 1, as the shipped synth3d/noise3d definition does.
    "synth3d/noise3d": {"params": {"speed": {"type": "int", "default": 1}}, "passes": [], "textures": {}},
    "filter3d/flow3d": {"iterated": True, "passes": [], "textures": {}},
}


class ParticleStateNameTest(unittest.TestCase):
    def test_particle_state_name_is_narrow(self):
        self.assertTrue(is_particle_state_name("global_xyz"))
        self.assertTrue(is_particle_state_name("global_life_data"))
        self.assertTrue(is_particle_state_name("global_points_trail"))
        # Upstream's expander scopes each behavior base_color memory into the
        # particle pipeline; a merely global_-prefixed scratch texture stays outside.
        self.assertTrue(is_particle_state_name("global_dla_base_color"))
        self.assertTrue(is_particle_state_name("global_flock_base_color"))
        self.assertFalse(is_particle_state_name("global_rd_state"))

    def test_particle_state_name_rejects_non_strings(self):
        self.assertFalse(is_particle_state_name(None))
        self.assertFalse(is_particle_state_name("global_"))
        # A suffixed name is not a particle state; the pattern is anchored.
        self.assertFalse(is_particle_state_name("global_xyz_prev"))


class ParticleGroupTest(unittest.TestCase):
    def test_particle_chain_forms_one_iterated_group(self):
        effects = {
            "render/pointsEmit": {
                "iterated": True,
                "textures": {"global_xyz": {}},
                "passes": [],
            },
            "points/flow": {
                "iterated": True,
                "textures": {},
                "passes": [{"inputs": {"xyzTex": "global_xyz"}}],
            },
            "render/pointsRender": {
                "iterated": True,
                "textures": {},
                "passes": [
                    {
                        "inputs": {"xyzTex": "global_xyz"},
                        "outputs": {"fragColor": "global_points_trail"},
                    }
                ],
            },
            "filter/invert": {"passes": [], "textures": {}},
        }
        steps = [
            _effect("render/pointsEmit"),
            _effect("points/flow"),
            _effect("render/pointsRender"),
            _effect("filter/invert"),
        ]

        groups = compute_iteration_groups(steps, effects)

        self.assertEqual(
            groups,
            [
                {"steps": steps[:3], "iterated": True},
                {"steps": steps[3:], "iterated": False},
            ],
        )

    def test_read_and_write_steps_break_particle_groups(self):
        effects = {
            "render/pointsEmit": {"iterated": True, "textures": {"global_xyz": {}}, "passes": []},
        }
        read = {"kind": "read", "surface": "o0"}
        write = {"kind": "write", "surface": "o1"}
        steps = [_effect("render/pointsEmit"), write, read]

        groups = compute_iteration_groups(steps, effects)

        self.assertEqual(
            groups,
            [
                {"steps": steps[:1], "iterated": True},
                {"steps": [write], "iterated": False},
                {"steps": [read], "iterated": False},
            ],
        )

    def test_balanced_loop_region_forms_one_iteration_group(self):
        effects = {
            "synth/solid": {"passes": [], "textures": {}},
            "render/loopBegin": {
                "iterated": True,
                "loopRole": "begin",
                "passes": [],
                "textures": {},
            },
            "filter/blur": {"passes": [], "textures": {}},
            "render/loopEnd": {"loopRole": "end", "passes": [], "textures": {}},
            "filter/invert": {"passes": [], "textures": {}},
        }
        steps = [
            _effect("synth/solid"),
            _effect("render/loopBegin"),
            _effect("filter/blur"),
            _effect("render/loopEnd"),
            _effect("filter/invert"),
        ]

        groups = compute_iteration_groups(steps, effects)

        self.assertEqual(
            groups,
            [
                {"steps": [steps[0]], "iterated": False},
                {"steps": steps[1:4], "iterated": True, "loop": True},
                {"steps": [steps[4]], "iterated": False},
            ],
        )

    def test_unbalanced_loop_regions_are_rejected(self):
        effects = {
            "render/loopBegin": {"loopRole": "begin", "passes": [], "textures": {}},
            "render/loopEnd": {"loopRole": "end", "passes": [], "textures": {}},
        }
        with self.assertRaisesRegex(ValueError, "no matching loopEnd"):
            compute_iteration_groups([_effect("render/loopBegin")], effects)
        with self.assertRaisesRegex(ValueError, "no matching loopBegin"):
            compute_iteration_groups([_effect("render/loopEnd")], effects)


class Flow3dAbsorptionTest(unittest.TestCase):
    effects = FLOW3D_EFFECTS

    def test_flow3d_absorbs_the_preceding_animated_noise3d_group(self):
        # The authority re-runs animated noise3d before every flow3d tick: a
        # single-step synth3d/noise3d group immediately before a positive-iteration
        # flow3d joins flow3d's iterated group. A static noise3d (speed 0) and a
        # zero-iteration flow3d both keep the chains independent.
        animated, flow_step = _noise3d(1), _flow3d(2)
        self.assertEqual(
            compute_iteration_groups([animated, flow_step], self.effects),
            [{"steps": [animated, flow_step], "iterated": True}],
        )

        static, slow_flow = _noise3d(0), _flow3d(2)
        self.assertEqual(
            compute_iteration_groups([static, slow_flow], self.effects),
            [
                {"steps": [static], "iterated": False},
                {"steps": [slow_flow], "iterated": True},
            ],
        )

        animated_static, zero_flow = _noise3d(1), _flow3d(0)
        self.assertEqual(
            compute_iteration_groups([animated_static, zero_flow], self.effects),
            [
                {"steps": [animated_static], "iterated": False},
                {"steps": [zero_flow], "iterated": True},
            ],
        )

    def test_automation_valued_speed_does_not_raise_and_stays_independent(self):
        # The DSL may place an automation value in `speed`; the absorption probe
        # must not raise a TypeError out of int() and must not absorb.
        animated = {
            "kind": "effect",
            "effect_id": "synth3d/noise3d",
            "params": {"speed": {"type": "osc", "min": 0, "max": 5}},
        }
        flow_step = _flow3d(2)
        self.assertEqual(
            compute_iteration_groups([animated, flow_step], self.effects),
            [
                {"steps": [animated], "iterated": False},
                {"steps": [flow_step], "iterated": True},
            ],
        )

    def test_non_numeric_iteration_count_does_not_absorb(self):
        self.assertEqual(
            compute_iteration_groups([_noise3d(1), _flow3d("many")], self.effects),
            [
                {"steps": [_noise3d(1)], "iterated": False},
                {"steps": [_flow3d("many")], "iterated": True},
            ],
        )

    def test_omitted_speed_falls_back_to_the_definition_default(self):
        # The DSL emits only the params a program sets, so an authored
        # `noise3d().flow3d()` step carries `params: {}`. synth3d/noise3d
        # defaults speed to 1, which is animated, so it must still join; reading
        # only the step params made the defaulted case look static.
        animated = {"kind": "effect", "effect_id": "synth3d/noise3d", "params": {}}
        flow_step = _flow3d(2)
        self.assertEqual(
            compute_iteration_groups([animated, flow_step], self.effects),
            [{"steps": [animated, flow_step], "iterated": True}],
        )


class IterationScheduleTest(unittest.TestCase):
    def test_iteration_schedule_anchors_last_tick_to_requested_time(self):
        self.assertEqual(
            iteration_schedule(0.25, 3),
            [
                {
                    "frame": 0,
                    "delta_time": ITERATION_DELTA_TIME,
                    "time": 0.25 - 2 * ITERATION_DELTA_TIME,
                },
                {"frame": 1, "delta_time": ITERATION_DELTA_TIME, "time": 0.25 - ITERATION_DELTA_TIME},
                {"frame": 2, "delta_time": ITERATION_DELTA_TIME, "time": 0.25},
            ],
        )

    def test_iteration_schedule_wraps_time_and_allows_zero_iterations(self):
        self.assertEqual(iteration_schedule(0.0, 0), [])
        self.assertAlmostEqual(
            iteration_schedule(0.0, 2)[0]["time"], 1.0 - ITERATION_DELTA_TIME, places=9
        )

    def test_negative_iteration_count_is_empty(self):
        self.assertEqual(iteration_schedule(0.5, -3), [])


class ParticleOwnerRepeatTest(unittest.TestCase):
    effects = {
        "synth/noise": {
            "kind": "generator",
            "domain": "image",
            "passes": [],
            "textures": {},
            "params": {"speed": {"default": 1}},
        },
        "render/pointsEmit": {"iterated": True, "textures": {"global_xyz": {}}, "passes": []},
    }

    def test_cpu_sync_particle_owner_repeats_animated_input_only_when_needed(self):
        for speed, count, joins in [(1, 3, True), (0, 3, False), (1, 0, False)]:
            with self.subTest(speed=speed, count=count):
                image = {**_effect("synth/noise"), "params": {"speed": speed}}
                owner = {**_effect("render/pointsEmit"), "params": {"iterationCount": count}}
                groups = compute_iteration_groups([image, owner], self.effects)
                self.assertEqual(
                    [group["steps"] for group in groups],
                    [[image, owner]] if joins else [[image], [owner]],
                )


if __name__ == "__main__":
    unittest.main()
