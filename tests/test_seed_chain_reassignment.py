"""Chain reassignment accounting in the 2.x compiler.

A `let` of a chain counts its draws at the declaration. Re-declaring the name
as a partial must start a new let draw (the chain index stays consumed), so a
call through the reassigned partial draws seed 82 rather than restarting at 2.
"""

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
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


class SeedChainReassignmentTest(unittest.TestCase):
    def test_call_of_reassigned_name_keeps_the_chain_index(self):
        self.assertEqual(_seeds("let b = a()"), [82])

    def test_plain_copy_of_the_chain_matches_the_call_form(self):
        self.assertEqual(_seeds("let b = a"), [82])


if __name__ == "__main__":
    unittest.main()
