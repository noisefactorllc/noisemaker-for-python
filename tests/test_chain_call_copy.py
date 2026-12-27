"""A copied capture keeps its chain when the callee name is rebound later.

`let c = a()` stores the call `a`. A later `let a = ...` rebinds that name, so
copying `c` afterwards must re-declare the held call under the destination name
instead of dropping the captured chain.
"""

import unittest

from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

PROGRAM = """search synth
seed 7
let a = noise().noise()
let c = a()
let a = noise()
let d = c
d().write(o0)
render(o0)
"""

REBOUND_CHAIN_CAPTURE = """search synth, mixer
seed 7
let a = noise().blendMode(blendTex: noise())
let c = a()
let a = noise().noise()
let a = noise()
let d = c
d().write(o0)
render(o0)
"""


def _steps(source):
    return compile_dsl(source, EFFECTS)["chains"][0]["steps"]


def _effects(source):
    return [step for step in _steps(source) if step["kind"] == "effect"]


class ChainCallCopyTest(unittest.TestCase):
    def test_copied_capture_keeps_the_chain_after_the_callee_is_rebound(self):
        effects = _effects(PROGRAM)
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0]["effect_id"], "synth/noise")
        self.assertEqual(effects[0]["params"]["seed"], 60)
        self.assertEqual([step["kind"] for step in _steps(PROGRAM)], ["effect", "write"])

    def test_copied_capture_of_a_rebound_chain_draws_seed_3(self):
        effects = _effects(REBOUND_CHAIN_CAPTURE)
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0]["effect_id"], "synth/noise")
        self.assertEqual(effects[0]["params"]["seed"], 3)
        self.assertEqual(effects[0]["surfaces"], {})

    def test_calling_the_original_chain_binding_is_still_an_error(self):
        source = """search synth
let a = noise().noise()
a().write(o0)
render(o0)
"""
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn('Binding "a" is not callable', str(raised.exception))

    def test_calling_a_capture_of_a_chain_is_still_an_error(self):
        source = """search synth
let a = noise().noise()
let c = a()
c().write(o0)
render(o0)
"""
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn('Unknown effect "a"', str(raised.exception))

    def test_a_chain_capture_as_a_surface_argument_is_still_an_error(self):
        source = """search synth, mixer
let a = noise().noise()
let b = a()
noise().blendMode(blendTex: b).write(o0)
render(o0)
"""
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn('Unknown effect "a"', str(raised.exception))


if __name__ == "__main__":
    unittest.main()
