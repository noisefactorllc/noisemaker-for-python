"""Clearing one output buffer must not clobber sibling outputs (2.x compiler).

Two execution paths are covered, both against the shipped renderer:

* DSL path (``renderer.render_dsl``): ``write(o0)`` / ``write(o1)`` land on
  independent buffers, so re-writing one target leaves the sibling byte
  identical to its solo render, and ``read(oN)`` resolves to that named
  buffer instead of borrowing a sibling surface.
* Multi-output (MRT) path (``renderer.render_effect`` -> ``run_pass_mrt``): a
  pass that declares several ``out vec4`` attachments publishes each one to
  its own named surface, so clearing one attachment zeroes only that target
  while the sibling keeps the exact values an earlier pass left there.

Surfaces are 8x8 (DSL) and 2x2 (MRT); stdlib unittest only.
"""

import unittest

import numpy as np

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

EFFECTS = _meta()["effects"]
HEADER = "search synth, filter, mixer\nseed 7\n"


def _render(source, *, width=8, height=8):
    return np.asarray(render_dsl(source, width=width, height=height, seed=7).data)


class ClearedTargetDslTest(unittest.TestCase):
    """A cleared/replaced target stays isolated from its siblings."""

    SOLO0 = HEADER + "noise(seed: 1, scaleX: 4).write(o0)\nrender(o0)\n"
    SOLO1 = HEADER + "noise(seed: 2, scaleX: 8).write(o1)\nrender(o1)\n"

    def setUp(self):
        self.solo0 = _render(self.SOLO0)
        self.solo1 = _render(self.SOLO1)

    def test_both_surfaces_differ_so_isolation_is_observable(self):
        self.assertFalse(np.array_equal(self.solo0, self.solo1))

    def test_rewriting_one_target_leaves_the_sibling_alone(self):
        # o1's chain is replaced by a second write; o0 keeps its exact chain.
        source = (
            HEADER
            + "noise(seed: 1, scaleX: 4).write(o0)\n"
            + "noise(seed: 2, scaleX: 8).write(o1)\n"
            + "noise(seed: 5, scaleX: 32).invert().write(o1)\n"
        )
        plan = compile_dsl(source + "render(o0)\n", EFFECTS)
        self.assertEqual(
            [step["surface"] for step in plan["chains"][-1]["steps"] if step["kind"] == "write"],
            ["o1"],
        )
        self.assertTrue(np.array_equal(_render(source + "render(o0)\n"), self.solo0))
        cleared = _render(source + "render(o1)\n")
        solo_clearing = _render(
            HEADER + "noise(seed: 5, scaleX: 32).invert().write(o1)\nrender(o1)\n"
        )
        self.assertTrue(np.array_equal(cleared, solo_clearing))
        self.assertFalse(np.array_equal(cleared, self.solo1))

    def test_read_of_named_target_is_not_stolen_from_sibling(self):
        # Both targets are written with distinguishable content, then o1 is
        # read explicitly. o2 must equal o1's own chain, never o0's buffer.
        source = (
            HEADER
            + "noise(seed: 1, scaleX: 4).write(o0)\n"
            + "noise(seed: 2, scaleX: 8).write(o1)\n"
            + "read(o1).invert().write(o2)\n"
        )
        read_back = _render(source + "render(o2)\n")
        solo_read = _render(
            HEADER + "noise(seed: 2, scaleX: 8).invert().write(o2)\nrender(o2)\n"
        )
        self.assertTrue(np.array_equal(read_back, solo_read))
        self.assertFalse(np.array_equal(read_back, self.solo1))
        self.assertFalse(np.array_equal(read_back, np.asarray(self.solo0)))
        # Reading o1 does not disturb either written sibling.
        self.assertTrue(np.array_equal(_render(source + "render(o0)\n"), self.solo0))
        self.assertTrue(np.array_equal(_render(source + "render(o1)\n"), self.solo1))

    def test_cleared_target_read_is_not_stolen_from_sibling(self):
        # o1 is never written: reading it must fail rather than fall back to
        # the o0 buffer that this program does write (a sibling clobber).
        with self.assertRaises(ValueError) as raised:
            _render(HEADER + "noise(seed: 1, scaleX: 4).write(o0)\nread(o1).write(o2)\nrender(o2)\n")
        self.assertIn("Surface o1 has not been written", str(raised.exception))


def _mrt_effect():
    """Two-output effect: `seed` fills both attachments, `peek` records them
    without touching them, `wipe` clears only the `_a` target, `final`
    samples both so the sibling's survival is observable at the output."""
    return {
        "namespace": "synth",
        "kind": "generator",
        "params": {},
        "textures": {
            "_a": {"width": "screen", "height": "screen"},
            "_b": {"width": "screen", "height": "screen"},
            "_c": {"width": "screen", "height": "screen"},
        },
        "passes": [
            {
                "name": "seed",
                "program": "seed",
                "key": "synth/test_clear:seed",
                "inputs": {},
                "outputs": {"fragColor": "_a", "geoOut": "_b"},
            },
            {
                "name": "peek",
                "program": "peek",
                "key": "synth/test_clear:peek",
                "inputs": {"aTex": "_a", "bTex": "_b"},
                "outputs": {"fragColor": "_c"},
            },
            {
                "name": "wipe",
                "program": "wipe",
                "key": "synth/test_clear:wipe",
                "inputs": {"prev": "_a"},
                "outputs": {"fragColor": "_a"},
            },
            {
                "name": "final",
                "program": "final",
                "key": "synth/test_clear:final",
                "inputs": {"aTex": "_a", "bTex": "_b"},
                "outputs": {"fragColor": "outputTex"},
            },
        ],
    }


O0 = np.array([0.25, 0.5, 0.75, 1.0], dtype=np.float32)
O1 = np.array([0.1, 0.2, 0.3, 1.0], dtype=np.float32)


class ClearedTargetMrtTest(unittest.TestCase):
    """Clearing one MRT attachment leaves the sibling attachment intact."""

    def setUp(self):
        seen = {}
        self.seen = seen

        # Same shape as a shipped multi-output kernel: one callable taking the
        # whole output list, plus an `output_names` declaration that
        # run_pass_mrt uses to size the attachment list. The sibling (out[1])
        # is written first so a shared/aliased surface cannot hide behind
        # write ordering.
        def seed_kernel(ctx, out):
            out[1][:] = [0.1, 0.2, 0.3, 1.0]
            out[0][:] = [0.25, 0.5, 0.75, 1.0]

        seed_kernel.output_names = ("fragColor", "geoOut")

        def peek_kernel(ctx, out):
            seen["pre_a"] = ctx.textures["aTex"].data.copy()
            seen["pre_b"] = ctx.textures["bTex"].data.copy()
            out[:] = [0.0, 0.0, 0.0, 0.0]

        def wipe_kernel(ctx, out):
            # The cleared target: replaces `_a` wholesale with zeros.
            out[:] = [0.0, 0.0, 0.0, 0.0]

        def final_kernel(ctx, out):
            seen["post_a"] = ctx.textures["aTex"].data.copy()
            seen["post_b"] = ctx.textures["bTex"].data.copy()
            out[:] = ctx.textures["bTex"].data[:4].tolist()

        kernels = {
            "synth/test_clear:seed": seed_kernel,
            "synth/test_clear:peek": peek_kernel,
            "synth/test_clear:wipe": wipe_kernel,
            "synth/test_clear:final": final_kernel,
        }
        self._orig_meta, self._orig_kernel = renderer._meta, renderer._kernel_for
        renderer._meta = lambda: {"effects": {"synth/test_clear": _mrt_effect()}}
        renderer._kernel_for = lambda key: kernels[key]

    def tearDown(self):
        renderer._meta, renderer._kernel_for = self._orig_meta, self._orig_kernel

    def test_cleared_attachment_does_not_clobber_sibling(self):
        result = renderer.render_effect("synth/test_clear", {}, {}, width=2, height=2)

        # Each declared output got its own surface: the recorded pre-clear
        # snapshot shows attachment `_a` holding out[0] and `_b` holding
        # out[1] on every pixel, not one aliased buffer.
        pre_a = self.seen["pre_a"].reshape(-1, 4)
        pre_b = self.seen["pre_b"].reshape(-1, 4)
        self.assertEqual(pre_a.shape, (4, 4))
        self.assertEqual(pre_b.shape, (4, 4))
        self.assertTrue(np.allclose(pre_a, O0, atol=1e-3))
        self.assertTrue(np.allclose(pre_b, O1, atol=1e-3))

        # After the wipe pass: the cleared target is zeroed on every pixel...
        post_a = self.seen["post_a"].reshape(-1, 4)
        post_b = self.seen["post_b"].reshape(-1, 4)
        self.assertTrue(np.all(post_a == 0.0))
        # ...while the sibling keeps, on every pixel, exactly the values the
        # seed pass wrote, i.e. the untouched channel is not clobbered.
        self.assertTrue(np.allclose(post_b, O1, atol=1e-3))
        self.assertFalse(np.allclose(post_b, O0, atol=1e-3))
        self.assertTrue(np.allclose(result.data[:4], O1, atol=1e-3))


if __name__ == "__main__":
    unittest.main()
