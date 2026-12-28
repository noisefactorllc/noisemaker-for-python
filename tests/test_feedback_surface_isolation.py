"""Feedback self-read and cross-surface pass isolation (2.x CPU compiler).

Two shapes are compared throughout:

* same chain -- `read(o0).feedback(...).write(o0)` reads o0 and writes it back;
* separate chain -- the identical read/feedback chain writes o1 instead.

`feedback` reads the previous pass output of its own chain (an internal
`_selfTex`, not a named surface), so both shapes must compile the feedback
step with no surface binding at all, must group identically, and must render
the same pixels.  The DSL only accepts `oN` surface names (`_SURFACE =
^o\\d+$` in tokenizer.py), so the card's `write(a)/read(a)` + `write(b)/read(b)`
named intermediates are expressed as the distinct surfaces o2 and o3.

The iterated cases use an explicit `iterationCount` so each feedback effect
runs a bounded two-tick iteration; every render is a 4x4 frame.
"""

import unittest

import numpy as np

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.iteration import compute_iteration_groups
from noisemaker_cpu.renderer import _meta, render_dsl

EFFECTS = _meta()["effects"]
H = "search synth, filter, mixer\n"
SIZE = 4
# o0 -> read(o0) -> feedback -> write(oN): the shape that crashed the grouper.
FB = "read(o0).feedback(mix: 60, iterationCount: 2)"
# Same read/feedback shape without any iteration.
FLAT = "read(o0).invert()"


def _plan(src):
    return compile_dsl(src, EFFECTS)


def _pixels(src):
    return np.frombuffer(
        render_dsl(src, width=SIZE, height=SIZE, seed=1).to_rgba8(), dtype=np.uint8
    )


def _steps(plan):
    return [step for chain in plan["chains"] for step in chain["steps"]]


def _effect_steps(plan, effect_id):
    return [step for step in _steps(plan) if step.get("effect_id") == effect_id]


def _groups(src):
    return [
        ([step.get("effect_id", step["kind"]) for step in group["steps"]], group["iterated"])
        for chain in _plan(src)["chains"]
        for group in compute_iteration_groups(chain["steps"], EFFECTS)
    ]


class FeedbackSelfReadBindingTest(unittest.TestCase):
    def test_feedback_binds_no_surface_in_either_chain_shape(self):
        self_src = H + "noise(seed: 1, scaleX: 4).write(o0)\n" + FB + ".write(o0)\nrender(o0)\n"
        sep_src = H + "noise(seed: 1, scaleX: 4).write(o0)\n" + FB + ".write(o1)\nrender(o1)\n"
        self_plan, sep_plan = _plan(self_src), _plan(sep_src)
        for plan, written in ((self_plan, "o0"), (sep_plan, "o1")):
            (fb,) = _effect_steps(plan, "filter/feedback")
            # feedback's only texture is the internal history buffer; it takes
            # no named-surface input, so the compiled step binds zero surfaces.
            self.assertIn("_selfTex", EFFECTS["filter/feedback"]["textures"])
            self.assertEqual(fb["surfaces"], {})
            self.assertEqual(fb["params"]["iterationCount"], 2)
            self.assertIn("iterationCount", fb["explicit_params"])
            # The reader chain's own read() is the only surface reference, and
            # the chain writes the surface named by the render call.
            self.assertEqual(plan["chains"][1]["steps"][0]["surface"], "o0")
            self.assertEqual(
                [s["surface"] for s in _steps(plan) if s["kind"] == "write"][-1], written
            )
            self.assertEqual(plan["render_surface"], written)
        # The two shapes differ only in which surface the last write targets.
        self.assertEqual(
            [(s["kind"], s.get("effect_id"), s.get("surface")) for s in _steps(self_plan)][:-1],
            [(s["kind"], s.get("effect_id"), s.get("surface")) for s in _steps(sep_plan)][:-1],
        )

    def test_read_then_iterated_feedback_groups_after_the_read(self):
        # Regression: the iterated feedback used to be folded into the previous
        # group, whose single step is a read() with no effect_id -> KeyError.
        groups = _groups(H + "noise(seed: 1, scaleX: 4).write(o0)\n" + FB + ".write(o0)\nrender(o0)\n")
        self.assertEqual(
            groups,
            [
                (["synth/noise"], False),
                (["write"], False),
                (["read"], False),
                (["filter/feedback"], True),
                (["write"], False),
            ],
        )

    def test_named_intermediates_keep_distinct_read_and_write_surfaces(self):
        src = (
            H
            + "noise(seed: 1, scaleX: 4).write(o0)\n"
            + FB
            + ".write(o0)\n"
            + "noise(seed: 3, scaleX: 8).write(o2)\n"
            + "read(o2).invert().write(o3)\n"
            + "read(o0).write(o1)\n"
            + "render(o3)\n"
        )
        plan = _plan(src)
        self.assertEqual([s["surface"] for s in _steps(plan) if s["kind"] == "write"], ["o0", "o0", "o2", "o3", "o1"])
        self.assertEqual(
            [s["surface"] for s in _steps(plan) if s["kind"] == "read"], ["o0", "o2", "o0"]
        )
        # o2 is written once and read once by its own chain, before the third
        # chain reads o0 back into o1 — the shader-visibility intermediates
        # never collide with the o0 feedback surfaces.
        writes = [s["surface"] for s in _steps(plan) if s["kind"] == "write"]
        self.assertEqual(writes.count("o2"), 1)
        self.assertEqual(writes.count("o3"), 1)
        self.assertEqual(_effect_steps(plan, "filter/feedback")[0]["surfaces"], {})
        self.assertEqual(plan["render_surface"], "o3")


class FeedbackSelfReadRenderTest(unittest.TestCase):
    def test_feedback_after_read_changes_pixels_of_a_plain_read(self):
        base = H + "noise(seed: 1, scaleX: 4).write(o0)\n"
        tail = "noise(seed: 5, scaleX: 2).write(o2)\nrender(o1)\n"
        plain = _pixels(base + "read(o0).write(o1)\n" + tail)
        with_fb = _pixels(base + FB + ".write(o1)\n" + tail)
        self.assertGreater(len(set(plain.tolist())), 1, "baseline frame must carry content")
        # Non-vacuous: the feedback pass itself is visible in the output.
        self.assertNotEqual(plain.tobytes(), with_fb.tobytes())
        self.assertGreater(len(set(with_fb.tolist())), 1)

    def test_same_chain_self_read_renders_like_separate_chain_write(self):
        self_px = _pixels(H + "noise(seed: 1, scaleX: 4).write(o0)\n" + FB + ".write(o0)\nrender(o0)\n")
        sep_px = _pixels(H + "noise(seed: 1, scaleX: 4).write(o0)\n" + FB + ".write(o1)\nrender(o1)\n")
        self.assertGreater(len(set(self_px.tolist())), 1, "frame must carry content")
        self.assertEqual(self_px.tobytes(), sep_px.tobytes())

    def test_feedback_on_o0_leaves_o1_and_named_intermediate_intact(self):
        nuance = "noise(seed: 5, scaleX: 2)"
        mid = "noise(seed: 3, scaleX: 8)"
        solo1 = _pixels(H + nuance + ".write(o1)\nrender(o1)\n")
        solo2 = _pixels(H + mid + ".write(o2)\nrender(o2)\n")
        self.assertGreater(len(set(solo1.tolist())), 1, "o1 must carry content")
        self.assertGreater(len(set(solo2.tolist())), 1, "o2 must carry content")
        mixed = H + nuance + ".write(o1)\nnoise(seed: 1, scaleX: 4).write(o0)\n" + FB + ".write(o0)\n" + mid + ".write(o2)\n"
        self.assertEqual(solo1.tobytes(), _pixels(mixed + "render(o1)\n").tobytes())
        self.assertEqual(solo2.tobytes(), _pixels(mixed + "render(o2)\n").tobytes())


if __name__ == "__main__":
    unittest.main()
