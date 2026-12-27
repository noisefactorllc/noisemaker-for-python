"""Calling a bare-name effect alias (`let a = noise` then `a()`) resolves to the
effect, never to an unknown effect named after the alias (stdlib unittest)."""

from __future__ import annotations

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import compile_dsl

HEADER = "search synth\nseed 7\n"


def _compile(body):
    return compile_dsl(f"{HEADER}{body}\nrender(o0)\n", renderer._meta()["effects"])


def _effect_steps(body):
    program = _compile(body)
    return [step for chain in program["chains"] for step in chain["steps"] if step["kind"] == "effect"]


class BareAliasCallTest(unittest.TestCase):
    def test_bare_alias_call_compiles_to_the_effect(self):
        steps = _effect_steps("let a = noise\nlet d = a()\nd().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])

    def test_seed_matches_the_engine_draw(self):
        alias_seed = _effect_steps("let a = noise\nlet d = a()\nd().write(o0)")[0]["params"]["seed"]
        direct_seed = _effect_steps("let d = noise()\nd().write(o0)")[0]["params"]["seed"]
        partial_seed = _effect_steps("let a = noise()\nlet d = a()\nd().write(o0)")[0]["params"]["seed"]
        self.assertEqual(alias_seed, direct_seed)
        self.assertEqual(alias_seed, partial_seed)
        self.assertEqual(alias_seed, 50)

    def test_bare_name_does_not_count_as_a_declaration(self):
        # `let d = noise` binds an alias; only the `noise()` call draws. Counting
        # the bare name as a call would shift these seeds to 49 and 47.
        bare = _effect_steps("let d = noise\nlet d = noise()\nd().write(o0)")
        prefixed = _effect_steps("let a = noise()\nlet d = noise\nlet d = noise()\nd().write(o0)")
        self.assertEqual([step["params"]["seed"] for step in bare], [50])
        self.assertEqual([step["params"]["seed"] for step in prefixed], [71])

    def test_explicit_override_still_wins(self):
        steps = _effect_steps("let a = noise\nlet d = a(seed: 3)\nd().write(o0)")
        self.assertEqual(steps[0]["effect_id"], "synth/noise")
        self.assertEqual(steps[0]["params"]["seed"], 3)
        self.assertEqual(steps[0]["explicit_params"], ["seed"])


if __name__ == "__main__":
    unittest.main()
