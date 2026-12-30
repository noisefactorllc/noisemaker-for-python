"""A stored generator pipeline is a value, not a callable.

`let a = noise().blur()` stores a finished generator chain: it holds its own
seed draw and can only be passed as a surface. Calling it (`a().write(o0)`) is
rejected as not callable; a stored pipeline that is never written is not a
chain, so a bare `noise().blur()` statement fails with "Generator chain must
end with write(oN)".
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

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

    def test_stored_pipeline_is_not_callable_through_a_copy(self):
        # The distinction is the stored value, not the binding name: a plain
        # alias of a stored pipeline is rejected the same way, while an alias of
        # a partial (`noise()`) stays callable.
        with self.assertRaisesRegex(DslError, 'Binding "b" is not callable'):
            _compile("let a = noise().blur()\nlet b = a\nb().write(o0)")
        with self.assertRaisesRegex(DslError, 'Binding "a" is not callable'):
            _compile("let a = noise().blur()\nlet b = a\na().write(o0)")
        steps = _effect_steps("let a = noise()\nlet b = a\nb().write(o0)")
        self.assertEqual([step["params"]["seed"] for step in steps], [96])

    def test_a_copy_of_a_stored_pipeline_is_still_a_surface(self):
        # Copying must not turn the value into a call: the copy is consumed once,
        # as a surface, into an inline chain that keeps the declaration's draws.
        steps = _steps("let a = noise().blur()\nlet b = a\nnoise().blendMode(blendTex: b).write(o0)")
        self.assertEqual([step.get("effect_id") for step in steps], ["synth/noise", "mixer/blendMode", None])
        self.assertEqual(steps[0]["params"]["seed"], 22)
        self.assertEqual(tuple(steps[1]["surfaces"]["blendTex"]), ("surface", "inline:0"))
        wired = steps[1]["inlineChains"][0]["chain"]["steps"]
        self.assertEqual([step["effect_id"] for step in wired], ["synth/noise", "filter/blur"])
        self.assertEqual(wired[0]["params"]["seed"], 96)

    def test_an_unused_stored_pipeline_draws_nothing(self):
        # Declaring the chain holds its draws; it adds no chain to the plan, so
        # the following call still draws the declaration-order index 22.
        plan = _compile("let a = noise().blur()\nnoise().write(o0)")
        self.assertEqual(len(plan["chains"]), 1)
        self.assertEqual(
            [step["params"]["seed"] for step in _effect_steps("let a = noise().blur()\nnoise().write(o0)")],
            [22],
        )
        # A body holding only the declaration compiles to no chain at all.
        self.assertEqual(_compile("let a = noise().blur()")["chains"], [])

    def test_stored_pipeline_reused_twice_keeps_one_draw(self):
        # Two surface uses of one stored pipeline expand one shared draw (96),
        # and the two sibling chains draw 22 and 61 in declaration order.
        plan = _compile(
            "let a = noise().blur()\n"
            "noise().blendMode(blendTex: a).write(o1)\n"
            "noise().blendMode(blendTex: a).write(o0)"
        )
        self.assertEqual(
            [
                next(step for step in chain["steps"] if step["kind"] == "effect")["params"]["seed"]
                for chain in plan["chains"]
            ],
            [22, 61],
        )
        for chain in plan["chains"]:
            inline = [step for step in chain["steps"] if step.get("inlineChains")]
            self.assertEqual(len(inline), 1)
            wired = inline[0]["inlineChains"][0]["chain"]["steps"]
            self.assertEqual([step["effect_id"] for step in wired], ["synth/noise", "filter/blur"])
            self.assertEqual(wired[0]["params"]["seed"], 96)

    def test_stored_pipeline_is_a_surface_not_a_chain_segment(self):
        # Passing the stored chain must not splice its steps into the caller's
        # chain: the blur stays inside the inline argument chain.
        steps = _steps("let a = noise().blur()\nnoise().blendMode(blendTex: a).write(o0)")
        self.assertNotIn("filter/blur", [step.get("effect_id") for step in steps])
        self.assertEqual([step["kind"] for step in steps], ["effect", "effect", "write"])

    def test_stored_pipeline_nested_inside_a_stored_pipeline(self):
        # A declaration may consume another declaration: `b` wraps `a`, so the
        # use of `b` expands two levels of inline chains, each keeping its own
        # declaration-time draw (96 inside `a`, 85 for `b`'s own mixer input)
        # while the writing chain draws the last index, 61.
        steps = _steps(
            "let a = noise().blur()\n"
            "let b = noise().blendMode(blendTex: a).blur()\n"
            "noise().blendMode(blendTex: b).write(o0)"
        )
        # The caller's chain draws 61 and consumes `b` as one surface.
        self.assertEqual(steps[0]["params"]["seed"], 61)
        self.assertEqual(tuple(steps[1]["surfaces"]["blendTex"]), ("surface", "inline:1"))
        outer = steps[1]["inlineChains"]
        self.assertEqual([chain["surface"] for chain in outer], ["inline:1"])
        # `b`'s chain is its own drawn mixer input (85) plus the blur.
        wired = outer[0]["chain"]["steps"]
        self.assertEqual(
            [step.get("effect_id") for step in wired], ["synth/noise", "mixer/blendMode", "filter/blur"]
        )
        self.assertEqual(wired[0]["params"]["seed"], 85)
        # `a` is wired below that step as a surface, not spliced into `b`.
        self.assertEqual(tuple(wired[1]["surfaces"]["blendTex"]), ("surface", "inline:0"))
        inner = wired[1]["inlineChains"]
        self.assertEqual([chain["surface"] for chain in inner], ["inline:0"])
        innermost = inner[0]["chain"]["steps"]
        self.assertEqual([step["effect_id"] for step in innermost], ["synth/noise", "filter/blur"])
        self.assertEqual(innermost[0]["params"]["seed"], 96)
        # Neither stored chain leaked into the top-level plan.
        self.assertEqual(len(_compile("let a = noise().blur()\nnoise().write(o0)")["chains"]), 1)

    def test_one_stored_pipeline_in_two_surface_slots_keeps_one_draw(self):
        # A stored pipeline fed to two texture inputs of one mixer is one held
        # draw expanded twice, not two draws: both inline chains carry seed 96
        # and the writing chain still takes declaration-order index 22.
        steps = _steps("let a = noise().blur()\nnoise().alphaMask(blendTex: a, baseTex: a).write(o0)")
        self.assertEqual([step["kind"] for step in steps], ["effect", "effect", "write"])
        self.assertEqual(steps[0]["params"]["seed"], 22)
        surfaces = steps[1]["surfaces"]
        self.assertEqual(tuple(surfaces["blendTex"]), ("surface", "inline:0"))
        self.assertEqual(tuple(surfaces["baseTex"]), ("surface", "inline:1"))
        self.assertEqual(sorted(steps[1]["explicit_params"]), ["baseTex", "blendTex"])
        inline = steps[1]["inlineChains"]
        self.assertEqual([chain["surface"] for chain in inline], ["inline:0", "inline:1"])
        for chain in inline:
            wired = chain["chain"]["steps"]
            self.assertEqual([step["effect_id"] for step in wired], ["synth/noise", "filter/blur"])
            self.assertEqual(wired[0]["params"]["seed"], 96)

    def test_internal_inline_surface_is_not_a_write_or_read_target(self):
        # A stored pipeline binds no surface name: it lowers to the internal
        # "inline:N" marker, which is a value, not a target. Writing to it or
        # reading from it must be refused, not recorded as a surface.
        with self.assertRaisesRegex(DslError, r"write\(surface\) requires a current image"):
            _compile("let a = noise().blur()\nnoise().write(a)")
        with self.assertRaisesRegex(DslError, r"read\(surface\) must begin a chain"):
            _compile("let a = noise().blur()\nread(a).write(o0)")
        # The same program with an ordinary output keeps o0 the only surface.
        steps = _steps("let a = noise().blur()\nnoise().blendMode(blendTex: a).write(o0)")
        self.assertEqual([step.get("surface") for step in steps if step["kind"] == "write"], ["o0"])
        # Rejecting the internal marker must not narrow real output tokens: the
        # parser keeps zero-padded spellings verbatim, so write(o00) still binds.
        padded = _steps("let a = noise().blur()\nnoise().write(o00)")
        self.assertEqual([step.get("surface") for step in padded if step["kind"] == "write"], ["o00"])


if __name__ == "__main__":
    unittest.main()
