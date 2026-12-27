"""A stored generator pipeline is a value, not a callable.

`let a = noise().blur()` stores a finished generator chain: it holds its own
seed draw and can only be passed as a surface. Calling it (`a().write(o0)`) is
rejected as not callable; a stored pipeline that is never written is not a
chain, so a bare `noise().blur()` statement fails with "Generator chain must
end with write(oN)".
"""

from __future__ import annotations

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import DslError, compile_dsl

HEADER = "search synth, filter, mixer\nseed 7\n"


def _compile(body):
    return compile_dsl(f"{HEADER}{body}\nrender(o0)\n", renderer._meta()["effects"])


def _steps(body):
    return _compile(body)["chains"][0]["steps"]


def _effect_steps(body):
    return [step for step in _steps(body) if step["kind"] == "effect"]


class StoredPipelineTest(unittest.TestCase):
    def test_stored_pipeline_holds_its_own_draw(self):
        # The stored chain consumes seed index 2, so the following draw is 22.
        steps = _effect_steps("let a = noise().blur()\nnoise().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])
        self.assertEqual([step["params"]["seed"] for step in steps], [22])

    def test_stored_pipeline_feeds_the_mix_as_a_surface(self):
        steps = _steps("let a = noise().blur()\nnoise().blendMode(blendTex: a).write(o0)")
        self.assertEqual(
            [step.get("effect_id") for step in steps], ["synth/noise", "mixer/blendMode", None]
        )
        # The mix draws seed 22; the captured inline noise behind the blur is 96.
        self.assertEqual(steps[0]["params"]["seed"], 22)
        # A stored pipeline is consumed only through a surface input, never copied
        # into the chain as steps of its own.
        self.assertEqual(steps[2]["kind"], "write")
        self.assertEqual(tuple(steps[1]["surfaces"]["blendTex"]), ("surface", "inline:0"))
        self.assertEqual(steps[1]["explicit_params"], ["blendTex"])
        inline = steps[1]["inlineChains"]
        self.assertEqual([chain["surface"] for chain in inline], ["inline:0"])
        wired = inline[0]["chain"]["steps"]
        self.assertEqual([step["effect_id"] for step in wired], ["synth/noise", "filter/blur"])
        self.assertEqual(wired[0]["params"]["seed"], 96)

    def test_calling_a_stored_pipeline_fails(self):
        # Calling the stored chain is not a call: the effect seed 96 stays held by
        # the binding, so the compiler rejects the call instead of drawing again.
        with self.assertRaisesRegex(DslError, 'Binding "a" is not callable'):
            _compile("let a = noise().blur()\na().write(o0)")

    def test_a_call_is_still_callable(self):
        # Distinguishing the two: `noise()` stores a partial, so `a()` is a call.
        steps = _effect_steps("let a = noise()\na().write(o0)")
        self.assertEqual([step["params"]["seed"] for step in steps], [96])

    def test_unwritten_standalone_pipeline_fails(self):
        # A call, not a binding: a generator chain must be written.
        with self.assertRaisesRegex(DslError, r"Generator chain must end with write\(oN\)"):
            _compile("noise().blur()")
        with self.assertRaisesRegex(DslError, r"Generator chain must end with write\(oN\)"):
            _compile("noise()")


if __name__ == "__main__":
    unittest.main()
