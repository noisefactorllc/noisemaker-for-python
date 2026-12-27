"""Quoted `_id:` emitter names in exported particle programs (stdlib unittest, offline).

A particle program labels its emitter with `_id:` and reuses the same element
identity through `pointsRender()`. The name is compared as decoded text, so a
double-quoted id must produce the same plan as a single-quoted one, and an
unlabelled emitter must own no identity at all.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _meta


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


if __name__ == "__main__":
    unittest.main()
