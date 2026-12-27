"""Label survival through pointsEmit().life().pointsRender() (2.x, stdlib unittest).

The labelled emitter binds its identity to the emitter step only
(`id_emit@render.pointsEmit` in `state_key`/`elementKeys`). The particle
surfaces it declares (`global_xyz`/`global_vel`/`global_rgba`) are consumed by
`life()` and `pointsRender()` through the declared pass inputs, so the label
must not introduce a per-step surface binding, and the later steps keep their
chain-scoped `node_N` state prefixes (`global_life_data`, `forceMatrix`,
`global_life_base_color`, `global_points_trail`). The unlabelled program is the
control: same steps, same grouping, `node_N` everywhere.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.iteration import compute_iteration_groups
from noisemaker_cpu.renderer import CpuRenderer, _meta

EMITTER = "render/pointsEmit"
LIFE = "points/life"
POINTS_RENDER = "render/pointsRender"
PARTICLE_CHAIN = [EMITTER, LIFE, POINTS_RENDER]


def _source(emit_args):
    return (
        "search synth, points, render\n"
        "seed 7\n"
        f"noise().pointsEmit({emit_args}).life().pointsRender().write(o0)\n"
        "render(o0)\n"
    )


LABELLED = _source('_id: "emit"')
UNLABELLED = _source("")
EMITTER_KEY = "id_emit@render.pointsEmit"


def _plan(source):
    return compile_dsl(source, _meta()["effects"])


def _effect_steps(source):
    return [step for step in _plan(source)["chains"][0]["steps"] if step.get("kind") == "effect"]


def _state_keys(source):
    renderer = CpuRenderer()
    return {
        step["effect_id"]: renderer.state_keys_of(step, step["stepIndex"])
        for step in _effect_steps(source)
    }


class LabelledParticleChainTests(unittest.TestCase):
    def test_labelled_and_unlabelled_share_step_order(self):
        labelled = [(s["effect_id"], s["stepIndex"]) for s in _effect_steps(LABELLED)]
        unlabelled = [(s["effect_id"], s["stepIndex"]) for s in _effect_steps(UNLABELLED)]
        self.assertEqual(labelled, unlabelled)
        self.assertEqual([name for name, _ in labelled], ["synth/noise", *PARTICLE_CHAIN])

    def test_label_binds_only_the_emitter(self):
        for source in (LABELLED, UNLABELLED):
            for step in _effect_steps(source):
                self.assertEqual(step["surfaces"], {}, step["effect_id"])
                self.assertNotIn("explicit_params", step, step["effect_id"])
        self.assertEqual(
            _plan(LABELLED).get("elementKeys"),
            {"emit": {"op": "render.pointsEmit", "key": EMITTER_KEY}},
        )
        self.assertFalse(_plan(UNLABELLED).get("elementKeys"))
        labelled = {s["effect_id"]: s for s in _effect_steps(LABELLED)}
        self.assertEqual(labelled[EMITTER]["element_id"], "emit")
        self.assertEqual(labelled[EMITTER]["state_key"], EMITTER_KEY)
        self.assertNotIn("idScope", labelled[EMITTER])
        for effect_id in (LIFE, POINTS_RENDER):
            self.assertNotIn("element_id", labelled[effect_id], effect_id)
            self.assertNotIn("state_key", labelled[effect_id], effect_id)

    def test_life_and_trail_state_stay_chain_scoped(self):
        labelled = _state_keys(LABELLED)
        unlabelled = _state_keys(UNLABELLED)
        for effect_id in (LIFE, POINTS_RENDER):
            self.assertEqual(labelled[effect_id], unlabelled[effect_id], effect_id)
        life_step = next(s for s in _effect_steps(LABELLED) if s["effect_id"] == LIFE)
        render_step = next(s for s in _effect_steps(LABELLED) if s["effect_id"] == POINTS_RENDER)
        self.assertEqual(
            labelled[LIFE],
            {
                "global_life_data": f"node_{life_step['stepIndex']}_global_life_data",
                "forceMatrix": f"node_{life_step['stepIndex']}_forceMatrix",
                "global_life_base_color": f"node_{life_step['stepIndex']}_global_life_base_color",
            },
        )
        self.assertEqual(
            labelled[POINTS_RENDER],
            {"global_points_trail": f"node_{render_step['stepIndex']}_global_points_trail"},
        )

    def test_emitter_surfaces_keep_the_labelled_prefix(self):
        emitter = next(s for s in _effect_steps(LABELLED) if s["effect_id"] == EMITTER)
        index = emitter["stepIndex"]
        self.assertEqual(CpuRenderer.key_of(emitter, index), EMITTER_KEY)
        self.assertEqual(
            CpuRenderer().state_keys_of(emitter, index),
            {
                "global_xyz": f"{EMITTER_KEY}_global_xyz",
                "global_vel": f"{EMITTER_KEY}_global_vel",
                "global_rgba": f"{EMITTER_KEY}_global_rgba",
            },
        )
        unlabelled_emitter = next(s for s in _effect_steps(UNLABELLED) if s["effect_id"] == EMITTER)
        self.assertEqual(CpuRenderer.key_of(unlabelled_emitter, unlabelled_emitter["stepIndex"]), f"node_{index}")

    def test_label_does_not_change_particle_grouping(self):
        effects = _meta()["effects"]
        for source in (LABELLED, UNLABELLED):
            groups = compute_iteration_groups(_plan(source)["chains"][0]["steps"], effects)
            self.assertEqual(
                [([s.get("effect_id") or s["kind"] for s in g["steps"]], g["iterated"]) for g in groups],
                [(["synth/noise", *PARTICLE_CHAIN], True), (["write"], False)],
            )


if __name__ == "__main__":
    unittest.main()
