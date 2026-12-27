"""A copied built-in call resolves against a rebound name (stdlib unittest).

`let c = solid()` captures the callee name `solid`. When a later `let` rebinds
`solid` to a constructed partial, a copy of `c` must look the callee up again and
use that rebound partial, so `d()` draws the rebound chain instead of falling
back to the built-in `synth/solid` that still answers to that name.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

HEADER = "search synth, mixer\nseed 7\n"
TAIL = "render(o0)\n"


def _compile(body):
    return compile_dsl(f"{HEADER}{body}\n{TAIL}", _meta()["effects"])


def _effects(body):
    return [
        step
        for chain in _compile(body)["chains"]
        for step in chain["steps"]
        if step["kind"] == "effect"
    ]


def _drawn(body):
    return [(step["effect_id"], step["params"].get("seed")) for step in _effects(body)]


def _inline_effects(body):
    inline = [
        chain
        for chain in _compile(body)["chains"]
        for step in chain["steps"]
        for chain in step.get("inlineChains") or ()
    ]
    return [
        inner
        for chain in inline
        for inner in chain["chain"]["steps"]
        if inner["kind"] == "effect"
    ]


class CopiedBuiltinNameTest(unittest.TestCase):
    def test_a_copy_of_a_builtin_call_uses_the_rebound_name(self):
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise()\nlet d = c\nd().write(o0)"),
            [("synth/noise", 50)],
        )

    def test_a_copy_of_a_builtin_call_on_a_rebound_chain_keeps_its_seed(self):
        self.assertEqual(
            _drawn("let solid = noise().noise()\nlet c = solid()\nlet solid = noise()\nlet d = c\nd().write(o0)"),
            [("synth/noise", 60)],
        )

    def test_a_copy_of_a_call_rebound_to_the_same_effect_keeps_its_args(self):
        # `let noise = noise(scaleX: 40)` rebinds the callee to the same effect,
        # so the copy must still look the name up again and pick up scaleX and
        # the seed drawn for the copy itself rather than the builtin's.
        effects = _effects("let c = noise()\nlet noise = noise(scaleX: 40)\nlet d = c\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in effects], ["synth/noise"])
        self.assertEqual(effects[0]["params"]["seed"], 71)
        self.assertEqual(effects[0]["params"]["scaleX"], 40)

    def test_a_copy_through_a_plain_name_keeps_the_saved_calls_seed(self):
        effects = _effects("let c = solid()\nlet solid = noise\nlet d = c\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in effects], ["synth/noise"])
        self.assertEqual(effects[0]["params"]["seed"], 30)

    def test_a_copy_through_a_plain_name_of_another_effect(self):
        effects = _effects("let c = solid()\nlet solid = perlin\nlet d = c\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in effects], ["synth/perlin"])
        self.assertEqual(effects[0]["params"]["seed"], 82)

    def test_a_direct_call_of_a_chain_name_is_still_the_builtin(self):
        self.assertEqual(
            _drawn("let solid = noise().noise()\nlet d = solid()\nd().write(o0)"),
            [("synth/solid", None)],
        )

    def test_a_call_without_a_copy_is_still_the_builtin(self):
        # `c` still names the built-in call at the point of use, so nothing
        # changed for a call that was never copied.
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise()\nc().write(o0)"),
            [("synth/solid", None)],
        )

    def test_a_copy_declared_before_the_rebind_keeps_the_builtin(self):
        self.assertEqual(
            _drawn("let c = solid()\nlet d = c\nlet solid = noise()\nd().write(o0)"),
            [("synth/solid", None)],
        )

    def test_a_copy_of_a_non_builtin_partial_is_unchanged(self):
        self.assertEqual(
            _drawn("let c = noise()\nlet solid = noise()\nlet d = c\nd().write(o0)"),
            [("synth/noise", 83)],
        )

    def test_a_bare_chain_name_as_blendtex_still_resolves_the_chain(self):
        body = "let solid = noise().noise()\nnoise().blendMode(blendTex: solid).write(o0)"
        effects = _effects(body)
        self.assertEqual([step["effect_id"] for step in effects], ["synth/noise", "mixer/blendMode"])
        self.assertEqual(effects[0]["params"]["seed"], 61)
        self.assertEqual([step["params"]["seed"] for step in _inline_effects(body)], [42, 23])

    def test_an_unknown_callee_still_errors(self):
        # Unchanged from before the fix: an unknown `a` is still a compile error.
        with self.assertRaises(DslError) as raised:
            _compile("let c = a()\nlet d = c\nd().write(o0)")
        self.assertIn('Unknown effect "a"', str(raised.exception))


if __name__ == "__main__":
    unittest.main()
