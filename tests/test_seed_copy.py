"""Copying a blend partial keeps its inline argument draw marks.

A partial declared as ``let a = blendMode(blendTex: noise())`` names its
inline argument draw from the declaration site.  ``let b = a`` copies the
partial without re-naming that draw: the copy keeps the mark the original
earned, while the surrounding chain keeps counting normally.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import _meta

PREFIX = "search synth, mixer\nseed 7\nlet a = blendMode(blendTex: noise())\n"


def _steps(body, prefix=PREFIX):
    source = f"{prefix}{body}\nrender(o0)"
    return compile_dsl(source, _meta()["effects"])["chains"][0]["steps"]


def _draws(steps):
    """Outer chain draw seeds, and inline argument seeds per step."""
    outer = [step["params"]["seed"] for step in steps if "seed" in step.get("params", {})]
    inline = [
        [inner["params"]["seed"] for inner in step["inlineChains"][0]["chain"]["steps"]]
        for step in steps
        if step.get("inlineChains")
    ]
    return outer, inline


class CopiedBlendPartialTest(unittest.TestCase):
    def test_copy_preserves_the_inline_argument_draw_mark(self):
        outer, inline = _draws(_steps("let b = a\nnoise().b().noise().write(o0)"))
        self.assertEqual(outer, [22, 61])
        self.assertEqual(inline, [[61]])

    def test_inline_mark_matches_the_original_declaration(self):
        direct, direct_inline = _draws(_steps("noise().a().noise().write(o0)"))
        copied, copied_inline = _draws(_steps("let b = a\nnoise().b().noise().write(o0)"))
        self.assertEqual(direct, [22, 61])
        self.assertEqual(direct_inline, copied_inline)
        self.assertEqual(copied_inline, [[61]])

    def test_repeated_use_of_the_copy_does_not_shift_a_later_draw(self):
        outer, inline = _draws(_steps("let b = a\nnoise().b().b().noise().write(o0)"))
        self.assertEqual(outer, [22, 61])
        self.assertEqual(inline, [[61], [61]])

    def test_copy_of_a_copy_ends_at_61(self):
        outer, inline = _draws(_steps(
            "let b = a\nlet c = b\nnoise().c().noise().write(o0)"))
        self.assertEqual(outer, [22, 61])
        self.assertEqual(inline, [[61]])

    def test_original_then_copy_ends_at_61(self):
        outer, inline = _draws(_steps("let b = a\nnoise().a().b().noise().write(o0)"))
        self.assertEqual(outer, [22, 61])
        self.assertEqual(inline, [[61], [61]])

    def test_copy_is_seed_isolated_from_the_original(self):
        # Reusing the copy twice must not consume a draw of its own: both uses
        # report the same inline mark, so the surrounding chain is unaffected.
        _, repeated = _draws(_steps("let b = a\nnoise().b().b().b().write(o0)"))
        self.assertEqual(repeated, [[61], [61], [61]])
        _, direct = _draws(_steps("noise().a().a().a().write(o0)"))
        self.assertEqual(direct, repeated)

    def test_copy_carries_the_same_seed_as_its_source_across_statements(self):
        # A second statement that uses the copy draws exactly where a statement
        # using the original would, so a copy neither inherits nor resets the
        # program's running draw index.
        via_copy = [
            _draws(compile_dsl(f"{PREFIX}{body}\nrender(o0)", _meta()["effects"])["chains"][index]["steps"])
            for body, index in (
                ("let b = a\nnoise().a().write(o0)\nnoise().b().write(o0)", 0),
                ("let b = a\nnoise().a().write(o0)\nnoise().b().write(o0)", 1),
            )
        ]
        self.assertEqual(via_copy, [([22], [[61]]), ([61], [[61]])])
        self.assertEqual(_draws(_steps("let b = a\nnoise().a().write(o0)")), ([22], [[61]]))
        # The copy declaration itself takes the first let draw, so a lone use
        # of the copy opens at the seed the original statement would have had.
        self.assertEqual(_draws(_steps("let b = a\nnoise().b().write(o0)")), ([22], [[61]]))

    def test_copy_of_a_copy_keeps_one_shared_mark(self):
        # Two copy hops still resolve to the declaration's mark, not a fresh
        # draw per hop.
        outer, inline = _draws(_steps(
            "let b = a\nlet c = b\nnoise().c().b().a().write(o0)"))
        self.assertEqual(outer, [22])
        self.assertEqual(inline, [[61], [61], [61]])
        self.assertEqual(len(set(seed for group in inline for seed in group)), 1)

    def test_compilation_is_deterministic_and_leaves_effects_untouched(self):
        # The draw marks must be reproducible across compiles and must not be
        # written back into the shared effect metadata.
        effects = _meta()["effects"]
        snapshot = json.dumps(effects, sort_keys=True, default=str)
        source = f"{PREFIX}let b = a\nnoise().b(_id: \"x\").a(_id: \"x\").write(o0)\nrender(o0)"
        first = compile_dsl(source, effects)
        second = compile_dsl(source, effects)
        self.assertEqual(first["chains"], second["chains"])
        self.assertEqual(snapshot, json.dumps(effects, sort_keys=True, default=str))
        self.assertEqual(_draws(first["chains"][0]["steps"]), ([22], [[61], [61]]))
        self.assertEqual(_draws(_steps("let b = a\nnoise().b().a().write(o0)")), ([22], [[61], [61]]))


if __name__ == "__main__":
    unittest.main()
