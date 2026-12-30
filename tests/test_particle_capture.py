"""Labelled emitter surfaces for particle consumers (2.x, stdlib unittest, offline).

`pointsEmit(_id: "emit")` names the emitter element. The compiled plan carries
that identity on the emitter step (`state_key`) and in `elementKeys`; every
later particle step in the same chain -- `life` and the points renderer --
consumes the *same* `global_xyz` / `global_vel` / `global_rgba` surfaces,
which the 2.x bundle metadata declares through `cooperatingGroups`. These
tests pin the key, the iteration-group ownership, and the cooperation the real
`renderer._meta()` definitions declare, and compare against an unlabelled
emitter.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.iteration import compute_iteration_groups, is_shared_global_texture
from noisemaker_cpu.renderer import CpuRenderer, _meta

EMITTER = "render/pointsEmit"
LIFE = "points/life"
POINTS_RENDER = "render/pointsRender"
NOISE = "synth/noise"


def _source(emit_args):
    return (
        "search synth, points, render\n"
        "seed 7\n"
        f"noise().pointsEmit({emit_args}).life().pointsRender().write(o0)\n"
        "render(o0)\n"
    )


LABELLED = _source('_id: "emit"')
UNLABELLED = _source("")


def _effects():
    return _meta()["effects"]


def _plan(source):
    return compile_dsl(source, _effects())


def _steps(source):
    return _plan(source)["chains"][0]["steps"]


def _step(source, effect_id):
    for step in _steps(source):
        if step.get("effect_id") == effect_id:
            return step
    raise AssertionError(f"compiled plan has no {effect_id} step")


def _group_signature(source):
    groups = compute_iteration_groups(_steps(source), _effects())
    return [
        ([step.get("effect_id") or step["kind"] for step in group["steps"]], group["iterated"], group.get("loop"))
        for group in groups
    ]


def _sharing(source):
    """Shared-resource flags for every global a step declares or pass-binds."""
    effects = _effects()
    flags = {}
    for step in _steps(source):
        effect_id = step.get("effect_id")
        if effect_id is None:
            continue
        definition = effects[effect_id]
        names = set(definition.get("textures") or {})
        for render_pass in definition.get("passes") or []:
            names.update((render_pass.get("inputs") or {}).values())
            names.update((render_pass.get("outputs") or {}).values())
        flags[effect_id] = {
            name: is_shared_global_texture(definition, name) for name in sorted(names) if name.startswith("global_")
        }
    return flags


class LabelledEmitterTests(unittest.TestCase):
    def test_labelled_emitter_carries_state_key(self):
        plan = _plan(LABELLED)
        emitter = _step(LABELLED, EMITTER)
        self.assertEqual(emitter["state_key"], "id_emit@render.pointsEmit")
        self.assertEqual(emitter["element_id"], "emit")
        self.assertEqual(
            plan["elementKeys"],
            {"emit": {"op": "render.pointsEmit", "key": "id_emit@render.pointsEmit"}},
        )
        self.assertEqual(plan["diagnostics"], [])

    def test_unlabelled_emitter_has_no_identity(self):
        plan = _plan(UNLABELLED)
        self.assertIsNone(plan.get("elementKeys"))
        for step in plan["chains"][0]["steps"]:
            self.assertNotIn("state_key", step, step.get("effect_id"))
            self.assertNotIn("element_id", step, step.get("effect_id"))

    def test_label_does_not_change_grouping(self):
        expected = [
            ([NOISE, EMITTER, LIFE, POINTS_RENDER], True, None),
            (["write"], False, None),
        ]
        self.assertEqual(_group_signature(LABELLED), expected)
        self.assertEqual(_group_signature(UNLABELLED), expected)

    def test_emitter_owns_the_particle_group(self):
        effects = _effects()
        steps = _steps(LABELLED)
        groups = compute_iteration_groups(steps, effects)
        self.assertEqual(len(groups), 2)
        group = groups[0]
        self.assertTrue(group["iterated"])
        # The emitter is the only step declaring global_xyz, and the group owner
        # (first iterated step) is that same labelled emitter.
        declarers = [s for s in group["steps"] if "global_xyz" in (effects[s["effect_id"]].get("textures") or {})]
        self.assertEqual([s["effect_id"] for s in declarers], [EMITTER])
        owner = next(s for s in group["steps"] if effects[s["effect_id"]].get("iterated"))
        self.assertEqual(owner["effect_id"], EMITTER)
        self.assertEqual(owner["state_key"], "id_emit@render.pointsEmit")

    def test_life_and_points_render_cooperate_on_emitter_surfaces(self):
        effects = _effects()
        life = effects[LIFE]
        points_render = effects[POINTS_RENDER]
        for name in ("global_xyz", "global_vel", "global_rgba"):
            self.assertTrue(is_shared_global_texture(life, name), name)
        for name in ("global_xyz", "global_rgba"):
            self.assertTrue(is_shared_global_texture(points_render, name), name)
        # Private per-step globals stay isolated in 2.x.
        for definition, name in (
            (life, "global_life_data"),
            (life, "global_life_base_color"),
            (life, "forceMatrix"),
            (points_render, "global_points_trail"),
        ):
            self.assertFalse(is_shared_global_texture(definition, name), name)

    def test_consumers_bind_the_emitter_surfaces(self):
        effects = _effects()
        life_inputs = {
            pass_spec.get("program"): pass_spec.get("inputs") or {} for pass_spec in effects[LIFE].get("passes") or []
        }
        self.assertEqual(life_inputs["agent"]["xyzTex"], "global_xyz")
        self.assertEqual(life_inputs["agent"]["velTex"], "global_vel")
        self.assertEqual(life_inputs["agent"]["rgbaTex"], "global_rgba")
        self.assertEqual(life_inputs["baseColor"]["xyzTex"], "global_xyz")
        for pass_spec in effects[POINTS_RENDER].get("passes") or []:
            if pass_spec.get("program") != "deposit":
                continue
            self.assertEqual(pass_spec["inputs"]["xyzTex"], "global_xyz")
            self.assertEqual(pass_spec["inputs"]["rgbaTex"], "global_rgba")

    def test_declared_cooperation_roles(self):
        effects = _effects()
        roles = {}
        for effect_id in (EMITTER, LIFE, POINTS_RENDER):
            groups = effects[effect_id].get("cooperatingGroups")
            self.assertEqual([entry["group"] for entry in groups], ["particles"], effect_id)
            roles[effect_id] = (groups[0]["role"], groups[0]["resources"])
        self.assertEqual(roles[EMITTER][0], "owner")
        self.assertEqual(roles[LIFE][0], "reader-writer")
        self.assertEqual(roles[POINTS_RENDER][0], "reader")
        self.assertEqual(sorted(roles[LIFE][1]), ["global_rgba", "global_vel", "global_xyz"])
        self.assertEqual(sorted(roles[POINTS_RENDER][1]), ["global_rgba", "global_xyz"])

    def test_labelled_and_unlabelled_share_the_same_surfaces(self):
        labelled = _sharing(LABELLED)
        unlabelled = _sharing(UNLABELLED)
        self.assertEqual(labelled, unlabelled)
        self.assertEqual(labelled[EMITTER], {"global_rgba": True, "global_vel": True, "global_xyz": True})
        self.assertEqual(
            labelled[LIFE],
            {
                "global_life_base_color": False,
                "global_life_data": False,
                "global_rgba": True,
                "global_vel": True,
                "global_xyz": True,
            },
        )
        self.assertEqual(labelled[POINTS_RENDER], {"global_points_trail": False, "global_rgba": True, "global_xyz": True})

    def test_identity_is_stable_across_seeds(self):
        keys = set()
        for head in ("", "seed 0\n", "seed 1\n", "seed 4294967295\n"):
            source = (
                "search synth, points, render\n"
                + head
                + 'noise(seed: 8).pointsEmit(_id: "emit").life().pointsRender().write(o0)\n'
                + "render(o0)\n"
            )
            plan = _plan(source)
            keys.add(_step(source, EMITTER)["state_key"])
            self.assertEqual(plan["elementKeys"]["emit"]["key"], "id_emit@render.pointsEmit")
            self.assertEqual(plan["diagnostics"], [])
        self.assertEqual(keys, {"id_emit@render.pointsEmit"})

    def test_identity_is_stable_across_boundary_counts(self):
        renderer = CpuRenderer()
        for args in (
            "iterationCount: 0",
            "iterationCount: 1",
            "iterationCount: 60",
            "iterationCount: 10000",
            "stateSize: 64",
            "stateSize: 2048",
        ):
            source = _source('_id: "emit", ' + args)
            plan = _plan(source)
            emitter = _step(source, EMITTER)
            self.assertEqual(emitter["state_key"], "id_emit@render.pointsEmit", args)
            self.assertEqual(plan["elementKeys"], {"emit": {"op": "render.pointsEmit", "key": "id_emit@render.pointsEmit"}}, args)
            self.assertEqual(renderer.key_of(emitter, emitter["stepIndex"]), emitter["state_key"], args)
            self.assertEqual(renderer.state_keys_of(emitter, emitter["stepIndex"]), {
                "global_xyz": "id_emit@render.pointsEmit_global_xyz",
                "global_vel": "id_emit@render.pointsEmit_global_vel",
                "global_rgba": "id_emit@render.pointsEmit_global_rgba",
            }, args)

    def test_zero_iteration_count_keeps_emitter_as_group_owner(self):
        # iterationCount: 0 does not split ownership: the emitter still opens
        # (and owns) the particle group, and `life` / `pointsRender` still join
        # it under the same key. Only the group's iteration count goes to zero,
        # so the renderer runs no passes for the group.
        source = _source('_id: "emit", iterationCount: 0')
        steps = _steps(source)
        effects = _effects()
        groups = compute_iteration_groups(steps, effects)
        self.assertEqual([group["iterated"] for group in groups], [False, True, False])
        self.assertEqual(
            [[step.get("effect_id") or step["kind"] for step in group["steps"]] for group in groups],
            [["synth/noise"], [EMITTER, LIFE, POINTS_RENDER], ["write"]],
        )
        owner = next(
            step for step in groups[1]["steps"] if effects[step["effect_id"]].get("iterated")
        )
        self.assertEqual(owner["effect_id"], EMITTER)
        self.assertEqual(owner["state_key"], "id_emit@render.pointsEmit")
        self.assertEqual(CpuRenderer.key_of(owner, owner["stepIndex"]), owner["state_key"])
        self.assertEqual(owner["params"]["iterationCount"], 0.0)
        self.assertEqual(_step(source, EMITTER)["state_key"], "id_emit@render.pointsEmit")

    def test_distinct_labels_keep_distinct_keys(self):
        source = (
            "search synth, points, render\n"
            'noise().pointsEmit(_id: "a").life().pointsRender().write(o0)\n'
            'noise().pointsEmit(_id: "b").life().pointsRender().write(o1)\n'
            "render(o0)\n"
        )
        plan = _plan(source)
        self.assertEqual(
            plan["elementKeys"],
            {
                "a": {"op": "render.pointsEmit", "key": "id_a@render.pointsEmit"},
                "b": {"op": "render.pointsEmit", "key": "id_b@render.pointsEmit"},
            },
        )
        self.assertEqual(
            [
                (step.get("element_id"), step["state_key"])
                for chain in plan["chains"]
                for step in chain["steps"]
                if step.get("element_id")
            ],
            [("a", "id_a@render.pointsEmit"), ("b", "id_b@render.pointsEmit")],
        )

    def test_unlabelled_keys_are_node_based(self):
        renderer = CpuRenderer()
        emitter = _step(UNLABELLED, EMITTER)
        index = emitter["stepIndex"]
        self.assertEqual(CpuRenderer.key_of(emitter, index), f"node_{index}")
        self.assertEqual(
            renderer.state_keys_of(emitter, index),
            {
                "global_xyz": f"node_{index}_global_xyz",
                "global_vel": f"node_{index}_global_vel",
                "global_rgba": f"node_{index}_global_rgba",
            },
        )
        labelled = _step(LABELLED, EMITTER)
        self.assertEqual(CpuRenderer.key_of(labelled, labelled["stepIndex"]), "id_emit@render.pointsEmit")


class CapturedEmitterIdTest(unittest.TestCase):
    """An `_id` inside a let's argument keeps its element key when captured."""

    CAPTURE = (
        "search synth, mixer, points, render\nseed 7\n"
        "let a = noise()\n"
        'let c = blendMode(blendTex: a().pointsEmit(_id: "k"))\n'
        "let a = perlin()\n"
    )

    def test_single_use_of_the_capture_keeps_the_emitter_key(self):
        plan = compile_dsl(self.CAPTURE + "noise().c().write(o0)\nrender(o0)\n", _effects())
        self.assertEqual(plan["elementKeys"], {"k": {"op": "render.pointsEmit", "key": "id_k@render.pointsEmit"}})
        emitter = next(
            step
            for chain in plan["chains"]
            for outer in chain["steps"]
            for inline in (outer.get("inlineChains") or ())
            for step in inline["chain"]["steps"]
            if step.get("effect_id") == EMITTER
        )
        self.assertEqual(emitter["state_key"], "id_k@render.pointsEmit")

    def test_two_uses_of_the_capture_would_share_one_id(self):
        source = self.CAPTURE + "noise().c().c().write(o0)\nrender(o0)\n"
        with self.assertRaises(DslError) as caught:
            compile_dsl(source, _effects())
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(caught.exception))
        # The blame points at the captured `_id` string literal (line 4,
        # column 49), not at the later use site, so editors can jump straight to
        # the offending label.
        error = caught.exception
        self.assertEqual((error.line, error.column), (4, 49))
        self.assertIsNone(getattr(error, "code", None))

    def test_duplicate_labels_warn_and_keep_the_first_key(self):
        # A repeated label across chains is a warning, not an error: the first
        # emitter keeps the labelled key and the later one falls back to its
        # positional key, so no two emitters alias one identity.
        source = (
            "search synth, points, render\n"
            'noise().pointsEmit(_id: "a").write(o0)\n'
            'noise().pointsEmit(_id: "a").write(o1)\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(
            plan["elementKeys"], {"a": {"op": "render.pointsEmit", "key": "id_a@render.pointsEmit"}}
        )
        self.assertEqual(
            [(d["code"], d["severity"], d["loc"]["line"], d["loc"]["column"]) for d in plan["diagnostics"]],
            [("S010", "warning", 3, 25)],
        )
        self.assertEqual(
            'Duplicate _id "a" in program; using positional state key',
            plan["diagnostics"][0]["message"],
        )
        renderer = CpuRenderer()
        emitters = [
            step
            for chain in plan["chains"]
            for step in chain["steps"]
            if step.get("effect_id") == EMITTER
        ]
        self.assertEqual(
            [renderer.key_of(step, step["stepIndex"]) for step in emitters],
            ["id_a@render.pointsEmit", f"node_{emitters[1]['stepIndex']}"],
        )

    def test_malformed_label_is_a_syntax_error_at_the_label(self):
        # `_id` accepts only a leading-letter identifier, so the contract fails
        # loudly at the label rather than producing an unusable element key.
        for bad in ("", "1a", "_x", "a-b"):
            with self.subTest(label=bad):
                source = (
                    "search synth, points, render\n"
                    f'noise().pointsEmit(_id: "{bad}").write(o0)\n'
                    "render(o0)\n"
                )
                with self.assertRaises(DslError) as caught:
                    compile_dsl(source, _effects())
                error = caught.exception
                self.assertEqual(error.code, "S001")
                self.assertEqual((error.line, error.column), (2, 25))


class IterationCountBoundaryTest(unittest.TestCase):
    """`iterationCount: 0` runs no passes; a negative count is rejected."""

    def test_zero_iterations_render_an_empty_frame(self):
        image = CpuRenderer().render(_source('_id: "emit", iterationCount: 0'), width=8, height=8, seed=3)
        self.assertEqual((image.width, image.height), (8, 8))

    def test_negative_iteration_count_is_rejected_by_the_renderer(self):
        with self.assertRaises(Exception) as caught:
            CpuRenderer().render(_source('_id: "emit", iterationCount: -1'), width=8, height=8, seed=3)
        self.assertEqual(type(caught.exception).__name__, "ParameterRangeError")


if __name__ == "__main__":
    unittest.main()
