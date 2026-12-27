"""A partial-call saved draw keeps its producer after the callee is rebound.

GAP-064 / 5846547e / 8b73a6a4 / 47b2cb68: `let a = noise().noise()` then
`let c = a()` saves the call of the chain; `let a = noise` rebinds the callee.
`let d = blendMode(blendTex: c)` must still expand the *saved* producer inside
the partial, not the rebound name, so the blend input is the chain's own draw
and not a fresh one. The control `let t = c` consumes the same binding as a
plain texture, and both must lower to the same chain trees and the same image.

Compiled with the real catalog from `_meta()['effects']` and the program's own
`seed 7`; stdlib unittest only.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import numpy as np

from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

EFFECTS = _meta()["effects"]

HEADER = "search synth, mixer\nseed 7\n"
SAVED = "let a = noise().noise()\nlet c = a()\n"
REBIND = "let a = noise\n"

GAP = HEADER + SAVED + REBIND + (
    "let d = blendMode(blendTex: c)\n"
    "solid().d().write(o0)\n"
    "render(o0)\n"
)

CONTROL = HEADER + SAVED + REBIND + (
    "let t = c\n"
    "solid().blendMode(blendTex: t).write(o0)\n"
    "render(o0)\n"
)

FRESH = HEADER + SAVED + REBIND + (
    "let d = blendMode(blendTex: noise())\n"
    "solid().d().write(o0)\n"
    "render(o0)\n"
)

UNREBOUND = r'Unknown effect "a"'


def _program(source):
    return compile_dsl(source, EFFECTS)


def _blend(program):
    blends = [s for s in program["chains"][0]["steps"] if s.get("effect_id") == "mixer/blendMode"]
    assert len(blends) == 1, [s.get("effect_id") for s in program["chains"][0]["steps"]]
    return blends[0]


def _producer(program):
    """The single effect in the blendTex inline chain, plus the surface it feeds."""
    blend = _blend(program)
    surface = blend["surfaces"]["blendTex"]
    assert surface[0] == "surface", surface
    chains = [c for c in blend["inlineChains"] if c["surface"] == surface[1]]
    assert len(chains) == 1, (surface, [c["surface"] for c in blend["inlineChains"]])
    effects = [s for s in chains[0]["chain"]["steps"] if s.get("kind") == "effect"]
    assert len(effects) == 1, [s.get("effect_id") for s in effects]
    return effects[0]


def _strip_locations(node):
    if isinstance(node, dict):
        return {k: _strip_locations(v) for k, v in node.items() if k != "loc"}
    if isinstance(node, list):
        return [_strip_locations(v) for v in node]
    return node


def _seeds(program):
    seeds = []

    def walk(steps):
        for step in steps:
            if step.get("kind") == "effect":
                seeds.append((step.get("params") or {}).get("seed"))
            for inline in step.get("inlineChains") or ():
                walk(inline["chain"]["steps"])

    for chain in program["chains"]:
        walk(chain["steps"])
    return seeds


def _render(source, *, width=8, height=8):
    return np.asarray(render_dsl(source, width=width, height=height, seed=7).data)


class PartialCallSavedDrawTest(unittest.TestCase):
    def test_the_partial_blend_reads_an_inline_surface(self):
        program = _program(GAP)
        self.assertEqual(program["diagnostics"], [])
        self.assertEqual(_blend(program)["surfaces"]["blendTex"], ("surface", "inline:0"))
        self.assertEqual(_blend(program)["explicit_params"], ["blendTex"])

    def test_the_saved_producer_keeps_its_seed_after_the_rebind(self):
        producer = _producer(_program(GAP))
        self.assertEqual(producer["effect_id"], "synth/noise")
        self.assertEqual(producer["params"]["seed"], 32)

    def test_the_producer_seed_matches_the_let_t_control(self):
        self.assertEqual(_producer(_program(GAP))["params"]["seed"],
                         _producer(_program(CONTROL))["params"]["seed"])

    def test_the_saved_draw_seed_list_matches_the_control(self):
        self.assertEqual(_seeds(_program(GAP)), _seeds(_program(CONTROL)))
        self.assertEqual(_seeds(_program(GAP)), [None, None, 32])

    def test_the_lowered_chains_match_the_control(self):
        self.assertEqual(_strip_locations(_program(GAP)["chains"]),
                         _strip_locations(_program(CONTROL)["chains"]))

    def test_the_saved_declaration_options_survive_the_merge(self):
        # `let a = noise(octaves: 3)` is the saved declaration; the rebind
        # `let a = noise` defaults to four octaves. The saved partial must keep
        # its declared options after the rebind, on both the merge and the
        # control path, and neither may read the rebound `a`.
        source = HEADER + "let a = noise(octaves: 3)\nlet c = a()\n" + REBIND
        gap = _program(source + (
            "let d = blendMode(blendTex: c)\n"
            "solid().d().write(o0)\n"
            "render(o0)\n"
        ))
        control = _program(source + (
            "let t = c\n"
            "solid().blendMode(blendTex: t).write(o0)\n"
            "render(o0)\n"
        ))
        self.assertEqual(_producer(gap)["effect_id"], "synth/noise")
        self.assertEqual(_producer(gap)["params"]["octaves"], 3.0)
        self.assertEqual(_producer(gap)["params"], _producer(control)["params"])

    def test_the_rendered_image_matches_the_control(self):
        expected = _render(CONTROL)
        self.assertTrue(np.array_equal(_render(GAP), expected))

    def test_the_rebound_name_still_draws_its_own_fresh_seed(self):
        source = HEADER + SAVED + REBIND + (
            "let d = blendMode(blendTex: c)\n"
            "solid().d().a().write(o0)\n"
            "render(o0)\n"
        )
        # The blend input is the saved chain draw; the trailing `a()` is the
        # rebound `noise`, which must not replace the saved producer.
        self.assertEqual(_seeds(_program(source)), [None, None, 32, 61])
        self.assertEqual(_producer(_program(source))["params"]["seed"], 32)

    def test_a_fresh_texture_in_the_partial_differs_from_the_saved_one(self):
        self.assertNotEqual(_producer(_program(FRESH))["params"]["seed"], 32)
        self.assertFalse(np.array_equal(_render(GAP), _render(FRESH)))

    def test_without_the_rebind_the_saved_callee_is_refused(self):
        # Pinned control: the saved call still names the chain, which is not an
        # effect, so the un-rebound program is rejected rather than silently
        # binding the chain as the partial's source.
        with self.assertRaises(DslError) as raised:
            _program(HEADER + SAVED + (
                "let d = blendMode(blendTex: c)\n"
                "solid().d().write(o0)\n"
                "render(o0)\n"
            ))
        self.assertIn(UNREBOUND, str(raised.exception))


if __name__ == "__main__":
    unittest.main()
