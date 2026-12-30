"""Chain reassignment accounting in the 2.x compiler.

A `let` of a chain counts its draws at the declaration. Re-declaring the name
as a partial must start a new let draw (the chain index stays consumed), so a
call through the reassigned partial draws seed 82 rather than restarting at 2.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

PROGRAM = """search synth, render
seed 7
let a = noise().noise()
{declaration}
let b = noise()
b().write(o0)
render(o0)
"""


def _seeds(declaration):
    source = PROGRAM.format(declaration=declaration)
    chains = compile_dsl(source, _meta()["effects"])["chains"]
    steps = chains[0]["steps"]
    return [step["params"]["seed"] for step in steps if step["kind"] == "effect"]


TAIL_PROGRAM = """search synth, render
seed 7
let a = noise().noise()
{declaration}
let b = noise()
b().write(o0)
render(o0)
"""


def _tail_seed(declaration):
    source = TAIL_PROGRAM.format(declaration=declaration)
    chains = compile_dsl(source, _meta()["effects"])["chains"]
    return [
        step["params"]["seed"]
        for chain in chains
        for step in chain["steps"]
        if step["kind"] == "effect"
    ]


SEEDED_LADDER = """search synth, render
seed 7
{declarations}
let b = noise()
b().write(o0)
render(o0)
"""


def _ladder_seed(*declarations):
    """Seed of the trailing chain after an arbitrary run of declarations."""
    source = SEEDED_LADDER.format(declarations="\n".join(declarations))
    chains = compile_dsl(source, _meta()["effects"])["chains"]
    return [step["params"]["seed"] for chain in chains for step in chain["steps"] if step["kind"] == "effect"]


class SeedChainReassignmentTest(unittest.TestCase):
    def test_call_of_reassigned_name_keeps_the_chain_index(self):
        self.assertEqual(_seeds("let b = a()"), [82])

    def test_plain_copy_of_the_chain_matches_the_call_form(self):
        self.assertEqual(_seeds("let b = a"), [82])


class SeedReassignmentIsolationTest(unittest.TestCase):
    """A re-declaration takes its own draw and never rewinds a later one."""

    def test_a_later_let_draws_where_the_chain_left_off(self):
        self.assertEqual(_tail_seed(""), [2])
        self.assertEqual(_tail_seed("let q = perlin()"), [2])

    def test_re_letting_the_name_as_a_partial_advances_the_draw(self):
        # `let a = noise()` starts a new let draw, so the next chain draws 47
        # instead of restarting the baseline 2.
        self.assertEqual(_tail_seed("let a = noise()"), [47])

    def test_re_letting_the_name_as_a_chain_advances_the_draw(self):
        self.assertEqual(_tail_seed("let a = noise().noise()"), [26])

    def test_copying_a_chain_draws_nothing_extra(self):
        # A copy binds the same chain, so the following chain keeps seed 2.
        self.assertEqual(_tail_seed("let q = a"), [2])
        self.assertEqual(_tail_seed("let q = a()"), [2])

    def test_repeated_copies_never_reserve_a_further_let_index(self):
        # Copies are free at any count: four re-copies of the chain leave the
        # next chain at the same seed as no copy at all.
        self.assertEqual(_ladder_seed("let a = noise().noise()"), [2])
        self.assertEqual(
            _ladder_seed(
                "let a = noise().noise()",
                "let q = a",
                "let r = a",
                "let s = a",
                "let t = a",
            ),
            [2],
        )

    def test_each_chain_let_consumes_one_index_and_partial_lets_do_not(self):
        # A two-call chain reserves two draws; partial lets are their own draw.
        self.assertEqual(_ladder_seed(), [22])
        self.assertEqual(_ladder_seed("let c1 = noise().noise()"), [2])
        self.assertEqual(_ladder_seed("let c1 = noise().noise()", "let c2 = noise().noise()"), [26])
        self.assertEqual(_ladder_seed("let q = perlin()", "let c1 = noise().noise()"), [2])

    def test_two_partial_lets_each_take_the_next_index(self):
        # Two partial declarations shift the trailing chain by two draws.
        self.assertEqual(_ladder_seed("let q = perlin()", "let r = noise()"), [85])
        self.assertEqual(_tail_seed("let q = perlin()\nlet r = noise()"), [47])


class SeedChainBoundaryTest(unittest.TestCase):
    """Chain-to-partial reassignment is the boundary: the earlier chain index
    stays consumed, and the reassigned partial draws at its own declaration."""

    def test_reassigning_a_chain_as_a_partial_calls_at_its_own_index(self):
        # The reassigned partial draws first at its own index, and the trailing
        # chain keeps counting from there: the chain's index is never returned.
        self.assertEqual(
            _ladder_seed("let a = noise().noise()", "let a = noise()", "a().write(o0)"),
            [58, 47],
        )

    def test_reassigning_a_chain_as_another_chain_advances_once(self):
        # The second chain replaces the first and reserves its own index, so
        # the trailing chain lands one step on from the single-chain case.
        self.assertEqual(
            _ladder_seed("let a = noise().noise()", "let a = noise().noise()"),
            [26],
        )

    def test_a_chain_binding_is_not_callable(self):
        # Calling a chain directly is rejected before any seed is assigned, so
        # the reassignment boundary never silently reuses the chain's draw.
        with self.assertRaises(DslError) as caught:
            _ladder_seed("let a = noise().noise()", "a().write(o0)")
        self.assertIn('Binding "a" is not callable', str(caught.exception))


if __name__ == "__main__":
    unittest.main()
