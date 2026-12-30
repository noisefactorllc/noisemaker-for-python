"""A copied built-in call resolves against a rebound name (stdlib unittest).

`let c = solid()` captures the callee name `solid`. When a later `let` rebinds
`solid` to a constructed partial, a copy of `c` must look the callee up again and
use that rebound partial, so `d()` draws the rebound chain instead of falling
back to the built-in `synth/solid` that still answers to that name.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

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

    def test_a_rebind_to_a_plain_value_keeps_the_builtin(self):
        # Only a constructed partial or a plain-name alias makes a copy look the
        # name up again; binding the name to a literal leaves the built-in in
        # place, so the copy still draws `synth/solid`.
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = 5\nlet d = c\nd().write(o0)"),
            [("synth/solid", None)],
        )

    def test_two_copies_of_one_capture_draw_the_rebound_effect_once(self):
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise()\nlet d = c\nlet e = c\nd().write(o0)"),
            [("synth/noise", 50)],
        )

    def test_a_copy_of_a_copy_declared_before_the_rebind_draws_the_rebound_effect(self):
        # `d = c` precedes the rebind, but `e = d` is declared after it, so `e`
        # is the copy that re-resolves `solid` and draws the rebound effect: the
        # let order of the last copy decides, not where the first copy sits.
        self.assertEqual(
            _drawn("let c = solid()\nlet d = c\nlet solid = noise()\nlet e = d\ne().write(o0)"),
            [("synth/noise", 20)],
        )

    def test_a_copy_of_a_copy_declared_after_a_rebind_keeps_its_seed(self):
        # Here both copies are declared after the rebind, so `e = d` copies the
        # resolved partial and keeps the seed the copy drew (50), not a fresh one.
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise()\nlet d = c\nlet e = d\ne().write(o0)"),
            [("synth/noise", 50)],
        )

    def test_a_copy_of_a_rebound_builtin_as_blendtex_draws_the_rebound_effect(self):
        body = "let c = solid()\nlet solid = noise()\nlet d = c\nnoise().blendMode(blendTex: d).write(o0)"
        effects = _effects(body)
        self.assertEqual([step["effect_id"] for step in effects], ["synth/noise", "mixer/blendMode"])
        self.assertEqual(effects[0]["params"]["seed"], 22)
        self.assertEqual([step["params"]["seed"] for step in _inline_effects(body)], [50])

    def test_the_last_rebind_before_the_copy_decides_the_effect(self):
        # Two rebinds of the captured callee: the copy declared after both must
        # draw the most recent one, not the first rebound partial.
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise()\nlet solid = perlin()\nlet d = c\nd().write(o0)"),
            [("synth/perlin", 87)],
        )

    def test_a_rebind_to_a_copy_of_the_capture_is_followed(self):
        # The name is rebound to a copy that itself carries the re-resolved
        # callee, so a later copy still draws the rebound effect once.
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise()\nlet d = c\nlet solid = d\nlet e = c\ne().write(o0)"),
            [("synth/noise", 20)],
        )

    def test_a_later_plain_value_rebind_restores_the_builtin(self):
        # A rebind to a literal is not a partial or an alias, so the copy stops
        # re-resolving and falls back to the built-in that answers to the name.
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise()\nlet solid = 5\nlet d = c\nd().write(o0)"),
            [("synth/solid", None)],
        )

    def test_a_copy_merges_its_own_args_with_the_rebound_partials(self):
        # The captured `scaleX` survives while the rebound partial contributes
        # `scaleY`, so the copy draws one effect carrying both.
        effects = _effects("let c = solid(scaleX: 5)\nlet solid = noise(scaleY: 3)\nlet d = c\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in effects], ["synth/noise"])
        self.assertEqual((effects[0]["params"]["scaleX"], effects[0]["params"]["scaleY"]), (5, 3))
        self.assertEqual(effects[0]["params"]["seed"], 50)

    def test_one_copy_called_twice_keeps_its_seed_and_takes_per_use_args(self):
        # A copy draws once at declaration: both uses share seed 50, while the
        # argument given at one use site still applies to that use only.
        effects = _effects("let c = solid()\nlet solid = noise()\nlet d = c\nd(scaleX: 9).write(o0)\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in effects], ["synth/noise", "synth/noise"])
        self.assertEqual([step["params"]["seed"] for step in effects], [50, 50])
        self.assertEqual(effects[0]["params"]["scaleX"], 9)
        self.assertNotIn("scaleX", effects[1]["params"])

    def test_a_rebind_to_a_chain_keeps_the_builtin(self):
        # A chain binding (`let solid = noise().noise()`) is not a partial or a
        # plain-name alias, so a later copy falls back to the built-in.
        self.assertEqual(
            _drawn("let c = solid()\nlet solid = noise().noise()\nlet d = c\nd().write(o0)"),
            [("synth/solid", None)],
        )

    def test_a_copy_of_a_non_builtin_capture_keeps_its_own_effect(self):
        # The captured callee is `noise`, not a built-in name, so the copy keeps
        # drawing the seed the declaration reserved even after `solid` rebinds.
        self.assertEqual(
            _drawn("let solid = noise()\nlet c = solid()\nlet solid = perlin()\nlet d = c\nd().write(o0)"),
            [("synth/noise", 83)],
        )

    def test_two_copies_declared_before_the_rebind_both_keep_the_builtin(self):
        # Both copies precede the rebind, so neither re-resolves `solid`: each
        # draws the built-in, and the rebound partial is never constructed into
        # their steps.
        self.assertEqual(
            _drawn(
                "let c = solid()\nlet d = c\nlet e = c\nlet solid = noise()\n"
                "d().write(o0)\ne().write(o0)"
            ),
            [("synth/solid", None), ("synth/solid", None)],
        )

    def test_a_rebind_to_an_undefined_name_is_still_an_error(self):
        # A forward reference is rejected before any copy can fall back to the
        # built-in, so rebinding the captured name to an unknown identifier
        # cannot silently restore `synth/solid`.
        with self.assertRaises(DslError) as raised:
            _compile("let c = solid()\nlet solid = notAnEffect\nlet d = c\nd().write(o0)")
        self.assertIn("Variable used before assignment", str(raised.exception))

    def test_a_rebind_to_null_is_still_an_error(self):
        # A null rebind is S004 at the let, not a silent fallback for the copy.
        with self.assertRaises(DslError) as raised:
            _compile("let c = solid()\nlet solid = null\nlet d = c\nd().write(o0)")
        self.assertIn("Cannot assign null or undefined", str(raised.exception))
        self.assertEqual(raised.exception.code, "S004")

    def test_an_unknown_callee_still_errors(self):
        # Unchanged from before the fix: an unknown `a` is still a compile error.
        with self.assertRaises(DslError) as raised:
            _compile("let c = a()\nlet d = c\nd().write(o0)")
        self.assertIn('Unknown effect "a"', str(raised.exception))


class CopiedBuiltinNameScopeTest(unittest.TestCase):
    """The copy's own declaration site decides which binding answers.

    A copy declared inside a part body resolves the name against that body's
    scope at the point `use(P)` expands it, so it sees rebinds the enclosing
    scope makes after the body was written.
    """

    def test_a_copy_in_a_part_body_resolves_the_name_rebound_before_the_use(self):
        body = "part P {\nlet d = c\nd().write(o0)\n}\nlet c = solid()\nlet solid = noise()\nuse(P)"
        self.assertEqual(_drawn(body), [("synth/noise", 27)])

    def test_the_same_body_without_the_rebind_still_draws_the_builtin(self):
        # Same body, no rebind of `solid` anywhere: the scope change is what
        # moves the draw, not the body itself.
        body = "part P {\nlet d = c\nd().write(o0)\n}\nlet c = solid()\nuse(P)"
        self.assertEqual(_drawn(body), [("synth/solid", None)])

    def test_a_copy_in_a_part_body_and_an_outer_copy_draw_in_separate_scopes(self):
        # The outer copy `e` is declared before the rebind, so it keeps the
        # built-in; the copy inside the body resolves at `use(P)`, after it, and
        # takes the rebound partial: one capture name, two different answers.
        body = (
            "part P {\nlet d = c\nd().write(o0)\n}\n"
            "let c = solid()\nlet e = c\nlet solid = noise()\ne().write(o1)\nuse(P)"
        )
        self.assertEqual(_drawn(body), [("synth/solid", None), ("synth/noise", 27)])

    def test_a_copy_declared_before_an_in_body_rebind_keeps_the_builtin(self):
        # A rebind inside the body follows its first copy: `d` was declared
        # before it and keeps the built-in, while the later copy `f` re-resolves
        # the name and draws the rebound effect.
        body = (
            "part P {\nlet d = c\nlet solid = perlin\nlet f = d\n"
            "d().write(o1)\nf().write(o0)\n}\nlet c = solid()\nuse(P)"
        )
        self.assertEqual(_drawn(body), [("synth/solid", None), ("synth/perlin", 69)])


if __name__ == "__main__":
    unittest.main()
