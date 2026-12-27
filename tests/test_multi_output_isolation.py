"""Multi-output surface isolation and unused saved chains (2.x CPU compiler).

Writes to o0..o7 are separate surfaces: each write stores the image its own
chain produced, so rendering any one surface reproduces that surface's chain
exactly, and consuming one surface (`read(oN)`) must not disturb another.

A saved chain binding (`let dead = ...`) that no chain draws is never lowered to
steps: it contributes no pass, no element id and no media step, and a value-level
`read(oN)` it mentions is never evaluated, so it cannot clobber a written output.
(It does still consume seed draws, per tests/test_generator_declaration.py, so
the live chains here pin explicit seeds to keep the comparison exact.)

Runs the production compile + render path (`compile_dsl`, `render_dsl`, `_meta`)
at 8x8; stdlib unittest only.
"""

import unittest

import numpy as np

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

EFFECTS = _meta()["effects"]

HEADER = "search synth, filter, mixer\nseed 7\n"
SURFACES = 8


def _surface_body():
    """One generator per surface, differing in seed and scale."""
    return "".join(
        f"noise(seed: {k + 1}, scaleX: {4 * (k + 1)}).write(o{k})\n"
        for k in range(SURFACES)
    )


def _chain_program(*, render="o0"):
    return HEADER + _surface_body() + f"render({render})\n"


def _solo_program(index):
    return (
        HEADER
        + f"noise(seed: {index + 1}, scaleX: {4 * (index + 1)}).write(o{index})\n"
        + f"render(o{index})\n"
    )


def _render(source, *, width=8, height=8):
    return np.asarray(render_dsl(source, width=width, height=height, seed=7).data)


def _strip_locations(node):
    """Plan shape without source locations, for plan-vs-plan comparison."""
    if isinstance(node, dict):
        return {k: _strip_locations(v) for k, v in node.items() if k != "loc"}
    if isinstance(node, list):
        return [_strip_locations(v) for v in node]
    return node


class MultiOutputPlanTest(unittest.TestCase):
    def test_each_write_opens_its_own_chain(self):
        plan = compile_dsl(_chain_program(), EFFECTS)
        self.assertEqual(len(plan["chains"]), SURFACES)
        written = []
        for chain in plan["chains"]:
            self.assertEqual(
                [step["kind"] for step in chain["steps"]], ["effect", "write"]
            )
            written.append(chain["steps"][-1]["surface"])
        self.assertEqual(written, [f"o{k}" for k in range(SURFACES)])

    def test_declared_render_surface_wins_over_write_order(self):
        plan = compile_dsl(_chain_program(render="o5"), EFFECTS)
        self.assertEqual(plan["render_surface"], "o5")


class MultiOutputRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.solo = {k: _render(_solo_program(k)) for k in range(SURFACES)}

    def test_every_surface_renders_its_own_chain(self):
        self.assertEqual(len({v.tobytes() for v in self.solo.values()}), SURFACES)
        for index in range(SURFACES):
            self.assertTrue(
                np.array_equal(
                    _render(_chain_program(render=f"o{index}")), self.solo[index]
                ),
                f"o{index} did not reproduce its own chain",
            )

    def test_read_of_one_surface_leaves_the_others_alone(self):
        source = (
            HEADER
            + _surface_body()
            + "read(o3).invert().write(o5)\n"
            + "render(o5)\n"
        )
        plan = compile_dsl(source, EFFECTS)
        self.assertEqual(
            [len(chain["steps"]) for chain in plan["chains"]], [2] * SURFACES + [3]
        )
        first = plan["chains"][-1]["steps"][0]
        self.assertEqual((first["kind"], first["surface"]), ("read", "o3"))
        self.assertFalse(np.array_equal(_render(source), self.solo[5]))
        self.assertTrue(np.array_equal(_render(_chain_program(render="o0")), self.solo[0]))
        self.assertTrue(np.array_equal(_render(_chain_program(render="o7")), self.solo[7]))


class UnusedSavedChainTest(unittest.TestCase):
    """A saved chain no statement draws is not lowered and never executes."""

    LIVE = HEADER + "noise(seed: 2).write(o1)\nrender(o1)\n"

    PSEUDO_STATE = HEADER + (
        'let dead = noise(_id: "dead", seed: 9, scaleX: 8)'
        '.blur(_id: "d2").invert(_id: "d3")\n'
        "noise(seed: 2).write(o1)\nrender(o1)\n"
    )

    ITERATED = HEADER + (
        "let dead = navierStokes(iterationCount: 3)\n"
        "noise(seed: 2).write(o1)\nrender(o1)\n"
    )

    READS_UNWRITTEN = HEADER + (
        "let dead = read(o7).invert()\n"
        "noise(seed: 2).write(o1)\nrender(o1)\n"
    )

    def test_unused_chain_lowers_to_no_steps(self):
        live = compile_dsl(self.LIVE, EFFECTS)
        for source in (self.PSEUDO_STATE, self.ITERATED):
            plan = compile_dsl(source, EFFECTS)
            self.assertEqual(_strip_locations(plan["chains"]),
                             _strip_locations(live["chains"]))
            self.assertEqual(len(plan["chains"]), 1)
            self.assertEqual(plan.get("elementKeys"), live.get("elementKeys"))
            self.assertEqual(plan["mediaSteps"], live["mediaSteps"])
            self.assertEqual(plan["diagnostics"], live["diagnostics"])

    def test_unused_chain_stakes_no_element_ids(self):
        plan = compile_dsl(self.PSEUDO_STATE, EFFECTS)
        self.assertIsNone(plan.get("elementKeys"))
        self.assertEqual(
            [step.get("element_id") for step in plan["chains"][0]["steps"]],
            [None, None],
        )

    def test_unused_chain_does_not_clobber_a_written_output(self):
        expected = _render(self.LIVE)
        for source in (self.PSEUDO_STATE, self.ITERATED):
            self.assertEqual(compile_dsl(source, EFFECTS)["render_surface"], "o1")
            self.assertTrue(np.array_equal(_render(source), expected))

    def test_unused_chain_skips_its_value_level_read(self):
        # read(o7) is never written: evaluating the let would fail at compile or
        # render. The live chain renders regardless.
        self.assertEqual(_render(self.READS_UNWRITTEN).size, _render(self.LIVE).size)
        with self.assertRaises(ValueError) as raised:
            _render(HEADER + "noise(seed: 2).write(o1)\nrender(o0)\n")
        self.assertIn("Surface o0 has not been written", str(raised.exception))

    def test_consuming_the_saved_chain_still_lowers_it(self):
        # Control: the same kind of binding, consumed as a surface, keeps its
        # id and draws -- so the zero-step result is about non-use, not about
        # saved chains being dropped.
        source = HEADER + (
            'let used = noise(_id: "u", seed: 9).blur()\n'
            "noise(seed: 2).blendMode(blendTex: used).write(o1)\n"
            "render(o1)\n"
        )
        plan = compile_dsl(source, EFFECTS)
        self.assertEqual(list(plan["elementKeys"]), ["u"])
        step = plan["chains"][0]["steps"][1]
        self.assertEqual(step["effect_id"], "mixer/blendMode")
        self.assertEqual(step["surfaces"]["blendTex"], ("surface", "inline:0"))
        self.assertFalse(np.array_equal(_render(source), _render(self.LIVE)))


if __name__ == "__main__":
    unittest.main()
