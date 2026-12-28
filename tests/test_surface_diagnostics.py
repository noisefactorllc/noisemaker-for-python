"""2.x DSL surface diagnostics: unwritten reads, duplicate writes, pass isolation.

The 2.x contract these tests pin down:

* Reading a surface that nothing in the program wrote (`read(o5)` or a
  `blendTex: o6` parameter) compiles, and fails at evaluation with the located
  ``ValueError: Surface oN has not been written`` -- never a crash, never a
  silent blank image. Reading a written surface (`o0` feedback) renders.
* Writing the same output twice (`o0`) or the same named surface twice (`o1`)
  is accepted and deterministic: the last write in program order wins, and an
  unused duplicate chain neither leaks into nor disturbs the rendered surface.
* Non-surface write targets are rejected by the validator as located DslErrors.
"""

import unittest

from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl
from noisemaker_cpu.tiling import compute_program_overlap

HEADER = "search synth, filter, mixer\n"
RED = "solid(color: #ff0000)"
GREEN = "solid(color: #00ff00)"
BLUE = "solid(color: #0000ff)"


def _effects():
    return _meta()["effects"]


def _rgba(source, size=4):
    return render_dsl(source, width=size, height=size, seed=1).to_rgba8()


def _write_surfaces(plan):
    return [s["surface"] for c in plan["chains"] for s in c["steps"] if s["kind"] == "write"]


class UnwrittenSurfaceReadTest(unittest.TestCase):
    def test_read_of_written_surface_feeds_the_chain(self):
        # o0 feedback: the write precedes the read, so the read resolves.
        source = HEADER + f"{RED}.write(o0)\nread(o0).invert().write(o1)\nrender(o1)\n"
        plan = compile_dsl(source, _effects())
        self.assertEqual("o1", plan["render_surface"])
        self.assertEqual([0, 255, 255, 255], list(_rgba(source)[:4]))

    def test_read_of_unwritten_surface_fails_at_evaluation(self):
        source = HEADER + f"{RED}.write(o0)\nread(o5).invert().write(o1)\nrender(o1)\n"
        # The validator accepts the program: the read is well formed syntax.
        plan = compile_dsl(source, _effects())
        self.assertEqual("o5", [s["surface"] for s in plan["chains"][1]["steps"] if s["kind"] == "read"][0])
        with self.assertRaises(ValueError) as raised:
            _rgba(source)
        self.assertIn("Surface o5 has not been written", str(raised.exception))

    def test_read_before_the_write_that_should_feed_it_is_a_diagnostic(self):
        # Ordering matters in 2.x: the read runs before the later write lands.
        source = HEADER + f"read(o1).write(o0)\n{RED}.write(o1)\nrender(o0)\n"
        compile_dsl(source, _effects())
        with self.assertRaises(ValueError) as raised:
            _rgba(source)
        self.assertIn("Surface o1 has not been written", str(raised.exception))

    def test_unwritten_surface_parameter_is_a_diagnostic(self):
        source = HEADER + f"{RED}.write(o0)\nnoise(seed: 1).blendMode(blendTex: o6).write(o1)\nrender(o1)\n"
        compile_dsl(source, _effects())
        with self.assertRaises(ValueError) as raised:
            _rgba(source)
        self.assertIn("Surface o6 has not been written", str(raised.exception))

    def test_unwritten_render_target_is_a_diagnostic(self):
        source = HEADER + f"{RED}.write(o0)\nrender(o2)\n"
        compile_dsl(source, _effects())
        with self.assertRaises(ValueError) as raised:
            _rgba(source)
        self.assertIn("Surface o2 has not been written", str(raised.exception))

    def test_non_surface_read_argument_is_a_compile_error(self):
        for argument in ("missing", "blur", "3", '"o0"'):
            with self.assertRaises(DslError) as raised:
                compile_dsl(HEADER + f"{RED}.write(o0)\nread({argument}).write(o1)\nrender(o1)\n", _effects())
            self.assertIn("read(surface) must begin a chain", str(raised.exception))

    def test_unwritten_read_blocks_tiling_with_a_reason(self):
        result = compute_program_overlap(
            HEADER + f"{RED}.write(o0)\nread(o5).invert().write(o1)\nrender(o1)\n"
        )
        self.assertFalse(result["canTile"])
        self.assertIn("o5", " ".join(b["reason"] for b in result["blockers"]))


class DuplicateSurfaceWriteTest(unittest.TestCase):
    def test_duplicate_output_write_keeps_the_last_image(self):
        source = HEADER + f"{RED}.write(o0)\n{GREEN}.write(o0)\nrender(o0)\n"
        plan = compile_dsl(source, _effects())
        self.assertEqual(["o0", "o0"], _write_surfaces(plan))
        self.assertEqual([0, 255, 0, 255], list(_rgba(source)[:4]))

    def test_duplicate_output_write_is_deterministic_across_runs(self):
        source = HEADER + f"{RED}.write(o0)\n{GREEN}.blur().write(o0)\nrender(o0)\n"
        first, second = _rgba(source, 8), _rgba(source, 8)
        self.assertEqual(first, second)

    def test_duplicate_output_write_with_feedback_terminates(self):
        # read(o0) sees the first write; the second write replaces it.
        source = HEADER + f"{RED}.write(o0)\nread(o0).invert().write(o0)\nrender(o0)\n"
        plan = compile_dsl(source, _effects())
        self.assertEqual(["o0", "o0"], _write_surfaces(plan))
        self.assertEqual([0, 255, 255, 255], list(_rgba(source)[:4]))

    def test_duplicate_named_surface_write_keeps_the_last_image(self):
        source = HEADER + f"{RED}.write(o1)\n{GREEN}.write(o1)\nread(o1).write(o0)\nrender(o0)\n"
        plan = compile_dsl(source, _effects())
        self.assertEqual(["o1", "o1", "o0"], _write_surfaces(plan))
        self.assertEqual([0, 255, 0, 255], list(_rgba(source)[:4]))

    def test_duplicate_write_to_an_unrendered_surface_is_isolated(self):
        # o2 is written twice but only o1 is rendered: no leak, no change.
        live = HEADER + f"{RED}.write(o1)\nrender(o1)\n"
        noisy = HEADER + f"{RED}.write(o1)\n{GREEN}.write(o2)\n{BLUE}.write(o2)\nrender(o1)\n"
        plan = compile_dsl(noisy, _effects())
        self.assertEqual(["o1", "o2", "o2"], _write_surfaces(plan))
        self.assertEqual("o1", plan["render_surface"])
        self.assertEqual(_rgba(live), _rgba(noisy))

    def test_duplicate_write_does_not_block_tiling(self):
        result = compute_program_overlap(HEADER + f"{RED}.write(o0)\n{GREEN}.write(o0)\nrender(o0)\n")
        self.assertTrue(result["canTile"])
        self.assertEqual([], result["blockers"])

    def test_non_surface_write_targets_are_rejected(self):
        for name in ("buf", "tex0", "surface"):
            with self.assertRaises(DslError) as raised:
                compile_dsl(HEADER + f"{RED}.write({name})\nrender(o0)\n", _effects())
            self.assertIn("surface", str(raised.exception).lower())
        for name in ("o8", "o9"):
            with self.assertRaises(DslError) as raised:
                compile_dsl(HEADER + f"{RED}.write({name})\nrender(o0)\n", _effects())
            self.assertIn("o0 through o7", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
