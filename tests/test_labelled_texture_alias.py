"""Copies of a saved call carry its `_id:` into an inline texture use (stdlib unittest).

The statement form (`d().write`, `e().write`) is pinned by
tests/test_saved_id_reuse.py. This file covers the distinct inline texture use
instead: a copy of a call saved with `_id: "q"` is consumed as a `blendTex`
argument, so the compiler expands its producer chain inline rather than writing
it. Two consumers of the same saved identity must still fail S011, because the
one `_id:` written in the `let` value would otherwise be shared silently. One
consumer must expand the actual producer inline and keep the written identity.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl.compiler import DslError, compile_dsl

EFFECTS = renderer._meta()["effects"]

BASE = 'search synth, mixer\nseed 7\nlet a = noise()\nlet c = a(_id: "q")\n'

ONE_CONSUMER = BASE + 'let d = c\nnoise().blendMode(blendTex: d).write(o0)\nrender(o0)\n'

TWO_CONSUMERS = (
    BASE
    + "let d = c\nlet e = c\n"
    + "noise().blendMode(blendTex: d).write(o0)\n"
    + "noise().blendMode(blendTex: e).write(o1)\n"
    + "render(o0)\n"
)


def _plan(source):
    return compile_dsl(source, EFFECTS)


def _effect_steps(plan):
    return [
        step
        for chain in plan["chains"]
        for step in chain["steps"]
        if step["kind"] == "effect"
    ]


def _inline_chains(steps):
    return [
        inline
        for step in steps
        for inline in step.get("inlineChains") or ()
    ]


class InlineTextureUseTest(unittest.TestCase):
    def test_two_consumers_of_a_saved_id_fail_s011(self):
        # The reuse diagnostic (S011) points at the `_id:` written in the let
        # value; like the statement form in tests/test_saved_id_reuse.py it is
        # raised without a code tag on the DslError itself.
        with self.assertRaises(DslError) as raised:
            _plan(TWO_CONSUMERS)
        error = raised.exception
        self.assertIn(
            '_id: "q" is in a \'let\' value used more than once', str(error)
        )
        self.assertEqual((error.line, error.column), (4, 16))
        self.assertIsNone(error.code)

    def test_one_consumer_expands_the_actual_producer_inline(self):
        steps = _effect_steps(_plan(ONE_CONSUMER))
        self.assertEqual(
            [step["effect_id"] for step in steps],
            ["synth/noise", "mixer/blendMode"],
        )

    def test_one_consumer_keeps_the_written_identity_on_the_inline_producer(self):
        steps = _effect_steps(_plan(ONE_CONSUMER))
        inline = _inline_chains(steps)
        self.assertEqual(len(inline), 1)
        producer = [
            step for step in inline[0]["chain"]["steps"] if step["kind"] == "effect"
        ]
        self.assertEqual(len(producer), 1)
        self.assertEqual(producer[0]["effect_id"], "synth/noise")
        self.assertEqual(producer[0]["element_id"], "q")
        self.assertEqual(producer[0]["state_key"], "id_q@synth.noise")

    def test_two_lets_saving_distinct_labels_get_distinct_producer_keys(self):
        source = (
            'search synth, mixer\nseed 7\nlet p = noise()\nlet q = noise()\n'
            'let c = p(_id: "q")\nlet d = q(_id: "r")\n'
            "noise().blendMode(blendTex: c).write(o0)\n"
            "noise().blendMode(blendTex: d).write(o1)\n"
            "render(o0)\n"
        )
        keys = [inline["chain"]["steps"][0]["state_key"] for inline in _inline_chains(_effect_steps(_plan(source)))]
        self.assertEqual(keys, ["id_q@synth.noise", "id_r@synth.noise"])


if __name__ == "__main__":
    unittest.main()
