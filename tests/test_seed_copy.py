"""Copying a blend partial keeps its inline argument draw marks.

A partial declared as ``let a = blendMode(blendTex: noise())`` names its
inline argument draw from the declaration site.  ``let b = a`` copies the
partial without re-naming that draw: the copy keeps the mark the original
earned, while the surrounding chain keeps counting normally.
"""

import unittest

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


if __name__ == "__main__":
    unittest.main()
