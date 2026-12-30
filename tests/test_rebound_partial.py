"""A copied effect partial or chain consumes one let draw index (stdlib unittest).

With a program seed, `let d = a` where `a` is an effect partial or chain copies the
binding's identity but still advances the binding index, so a later `let d = noise()`
draws the next seed. The copy itself keeps the original seed.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import _meta


def _effects():
    return _meta()["effects"]


def _seeds(body):
    source = f"search synth\nseed 7\n{body}\nrender(o0)"
    program = compile_dsl(source, _effects())
    return [
        step["params"]["seed"]
        for chain in program["chains"]
        for step in chain["steps"]
        if step["kind"] == "effect"
    ]


def _final_seed(middle):
    body = "let a = noise()\n" + middle + "let d = noise()\nd().write(o0)"
    return _seeds(body)[-1]


class CopiedBindingSeedTest(unittest.TestCase):
    def test_baseline_without_a_copy(self):
        self.assertEqual(_final_seed(""), 71)

    def test_one_partial_copy_advances_the_index(self):
        self.assertEqual(_final_seed("let d = a\n"), 47)

    def test_two_partial_copies_advance_twice(self):
        self.assertEqual(_final_seed("let d = a\nlet d = a\n"), 79)

    def test_a_new_partial_in_the_middle_advances_the_binding_index(self):
        self.assertEqual(_final_seed("let d = noise()\n"), 50)

    def test_the_copy_keeps_the_original_seed(self):
        self.assertEqual(_seeds("let a = noise()\nlet d = a\nd().write(o0)"), [96])
        self.assertEqual(_seeds("let a = noise()\nlet d = a\nlet d = a\nd().write(o0)"), [96])

    def test_a_copy_inside_a_use_scope_keeps_the_saved_seed(self):
        # The copy draws under the `use()` scope, so its key differs from the
        # top-level let, but it still replays the seed saved at declaration and
        # consumes the let index, so the later `let d = noise()` advances as it
        # would without the part.
        copied = _seeds(
            "let a = noise()\n"
            "part layer {\n"
            "  let d = a\n"
            "  d().write(o1)\n"
            "}\n"
            'use(layer, _id: "L")\n'
            "let d = noise()\n"
            "d().write(o0)"
        )
        self.assertEqual(copied, [58, 71])
        self.assertEqual(_seeds("let a = noise()\nlet d = noise()\nd().write(o0)"), [71])

    def test_two_copies_of_one_partial_share_a_seed_but_both_consume_the_index(self):
        # The copy keeps the original's seed because it is the same texture, so
        # two copies of `a` draw identically even though two fresh draws inside
        # the same `use()` scope differ. Each copy still advances the let index,
        # so the draw after the part differs from the same program with two
        # fresh draws instead.
        copied = _seeds(
            "let a = noise()\n"
            "part layer {\n"
            "  let d = a\n"
            "  let e = a\n"
            "  d().write(o1)\n"
            "  e().write(o2)\n"
            "}\n"
            'use(layer, _id: "L")\n'
            "noise().write(o0)"
        )
        fresh = _seeds(
            "part layer {\n"
            "  noise().write(o1)\n"
            "  noise().write(o2)\n"
            "}\n"
            'use(layer, _id: "L")\n'
            "noise().write(o0)"
        )
        self.assertEqual(copied[:2], [copied[0], copied[0]])
        self.assertNotEqual(fresh[0], fresh[1])
        self.assertNotEqual(copied, fresh)
        self.assertEqual(copied, [58, 58, 22])

    def test_a_copy_is_the_same_texture_as_the_original_binding(self):
        # The copy replays the saved seed, so drawing through `a` and through
        # `d` yields one seed, and the order of the two calls does not matter.
        self.assertEqual(
            _seeds("let a = noise()\nlet d = a\na().write(o0)\nd().write(o1)"),
            [96, 96],
        )
        self.assertEqual(
            _seeds("let a = noise()\nlet d = a\nd().write(o0)\na().write(o1)"),
            [96, 96],
        )
        self.assertEqual(_seeds("let a = noise()\na().write(o0)"), [96])

    def test_chain_copy(self):
        source = (
            "search synth, mixer\n"
            "seed 7\n"
            "let a = noise().blendMode(blendTex: noise())\n"
            "let d = a\n"
            "let d = noise()\n"
            "d().write(o0)\n"
            "render(o0)"
        )
        program = compile_dsl(source, _effects())
        seeds = [
            step["params"]["seed"]
            for chain in program["chains"]
            for step in chain["steps"]
            if step["kind"] == "effect"
        ]
        self.assertEqual(seeds, [50])


if __name__ == "__main__":
    unittest.main()
