"""Call-binding edge cases: rebound partials, recursive arguments through a
copy, and chain-call copy isolation (stdlib unittest).

Every expectation here was observed on this tree (compiler md5 51ce7493...).
The recursion cases assert the *copy* is what closes the loop: each one carries
a control program without the copying let that behaves differently.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta


def _effects():
    return _meta()["effects"]


def _compile(*statements, seed=7, search="synth, mixer, filter"):
    source = "\n".join((f"search {search}", f"seed {seed}", *statements, "render(o0)"))
    return compile_dsl(source, _effects())


def _walk(steps, depth=0):
    for step in steps:
        if step["kind"] == "effect":
            yield depth, step
        for bundle in step.get("inlineChains") or ():
            yield from _walk(bundle["chain"]["steps"], depth + 1)


def _draws(program):
    """(inline depth, effect id, seed) for every effect the program draws."""
    return [
        (depth, step["effect_id"], (step.get("params") or {}).get("seed"))
        for chain in program["chains"]
        for depth, step in _walk(chain["steps"])
    ]


def _ids(program):
    return [effect_id for _depth, effect_id, _seed in _draws(program)]


def _seeds(program):
    return [seed for _depth, _id, seed in _draws(program) if seed is not None]


def _chains(program):
    """Per write-chain shape: (effect id, own seed, inline read seeds), or "write"."""
    shapes = []
    for chain in program["chains"]:
        shape = []
        for step in chain["steps"]:
            if step["kind"] == "effect":
                inline = [
                    (inner.get("params") or {}).get("seed")
                    for bundle in step.get("inlineChains") or ()
                    for inner in bundle["chain"]["steps"]
                    if inner["kind"] == "effect"
                ]
                shape.append((step["effect_id"], (step.get("params") or {}).get("seed"), inline))
            else:
                shape.append(step["kind"])
        shapes.append(shape)
    return shapes


class ReboundPartialTest(unittest.TestCase):
    """A partial captured before its callee name is rebound keeps that callee."""

    def test_rebound_to_the_same_effect_through_a_copy(self):
        program = _compile(
            "let c = solid()",
            "let solid = noise()",
            "let d = c",
            "d().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/noise"])
        self.assertEqual(_seeds(program), [50])

    def test_rebound_to_a_plain_name_alias_through_a_copy(self):
        program = _compile(
            "let c = solid()",
            "let solid = noise",
            "let d = c",
            "d().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/noise"])
        self.assertEqual(_seeds(program), [30])

    def test_rebound_to_a_different_effect_through_a_copy(self):
        program = _compile(
            "let c = solid()",
            "let solid = perlin()",
            "let d = c",
            "d().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/perlin"])
        self.assertEqual(_seeds(program), [87])

    def test_the_copy_resolves_the_callee_where_the_copy_is_declared(self):
        # `d = c` sits between two rebindings of `solid`: the copy takes the
        # callee as of its own statement (perlin), not the latest one (noise).
        program = _compile(
            "let c = solid()",
            "let solid = perlin()",
            "let d = c",
            "let solid = noise()",
            "d().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/perlin"])
        self.assertEqual(_seeds(program), [87])

    def test_a_copy_declared_after_both_rebindings_takes_the_last_callee(self):
        # Control for the case above: move the same copy after `noise()` and
        # the callee follows, so the previous assertion is not a constant.
        program = _compile(
            "let c = solid()",
            "let solid = perlin()",
            "let solid = noise()",
            "let d = c",
            "d().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/noise"])
        self.assertEqual(_seeds(program), [50])

    def test_a_copy_advances_the_binding_index_on_redeclaration(self):
        # `let d = a` copies the partial but still consumes the let draw for
        # `d`, so the redeclared `d` draws the next index while the copy itself
        # keeps the original seed.
        copied = _compile(
            "let a = noise()",
            "let d = a",
            "d().write(o0)",
        )
        self.assertEqual(_seeds(copied), [96])
        redeclared = _compile(
            "let a = noise()",
            "let d = a",
            "let d = noise()",
            "d().write(o0)",
        )
        self.assertEqual(_seeds(redeclared), [47])


class RecursiveArgumentThroughCopyTest(unittest.TestCase):
    """A copy must not turn a recursive argument into a silent non-cycle."""

    def test_a_copy_of_an_effect_that_reads_a_forward_name_reports_s005(self):
        # `a` reads `noise().b()` before `b` exists; `let b = a` then binds the
        # callee that the read calls back into, so reaching it through the copy
        # is a texture recursion rather than an unknown effect.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = blendMode(blendTex: noise().b())",
                "let b = a",
                "noise().b().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: a -> a", str(caught.exception))

    def test_without_the_copy_that_program_is_an_unknown_effect(self):
        # Control: drop the copying let and the same chain is unresolvable, so
        # the S005 above comes from the copy re-declaring `a` as `b`.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let a = blendMode(blendTex: noise().b())",
                "noise().b().write(o0)",
            )
        self.assertNotEqual(caught.exception.code, "S005")
        self.assertIn('Unknown effect "b"', str(caught.exception))

    def test_a_copy_of_a_self_reading_partial_reports_s005(self):
        # `c` is declared in terms of `c()` and then copied to `d`: expanding
        # the copy re-enters the declaring let, which is a texture recursion.
        with self.assertRaises(DslError) as caught:
            _compile(
                "let c = blendMode(blendTex: c())",
                "let d = c",
                "noise().d().write(o0)",
            )
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: c -> c", str(caught.exception))

    def test_a_unused_self_reading_partial_still_compiles(self):
        # Control: without any copy the same let is never expanded, so it stays
        # a declaration-time no-op and the noise draw is untouched.
        program = _compile(
            "let c = blendMode(blendTex: c())",
            "noise().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/noise"])
        self.assertEqual(_seeds(program), [8])

    def test_a_capture_reached_through_a_copy_survives_rebinding_the_argument(self):
        # `b2` captured `b` at declaration. A later `let b = perlin()` and
        # `let b2 = solid()` must not reach the copy: `b3 = b2` still draws the
        # captured noise, while a direct `b2()` in the same program draws solid.
        copied = _compile(
            "let b = noise()",
            "let b2 = blendMode(blendTex: b)",
            "let b = perlin()",
            "let b3 = b2",
            "let b2 = solid()",
            "noise().b3().write(o0)",
        )
        self.assertEqual(_ids(copied), ["synth/noise", "mixer/blendMode", "synth/noise"])
        self.assertEqual(_seeds(copied), [22, 22])

        direct = _compile(
            "let b = noise()",
            "let b2 = blendMode(blendTex: b)",
            "let b = perlin()",
            "let b2 = solid()",
            "noise().b2().write(o0)",
        )
        self.assertEqual(_ids(direct), ["synth/noise", "synth/solid"])

    def test_a_called_argument_capture_reached_through_a_copy_keeps_its_texture(self):
        # Same shape as the test above but the captured argument is a call
        # (`b()`), which is captured in callee position rather than as a bare
        # identifier: the copy must still hold the noise texture.
        program = _compile(
            "let b = noise()",
            "let b2 = blendMode(blendTex: b())",
            "let b = perlin()",
            "let b3 = b2",
            "let b2 = solid()",
            "noise().b3().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/noise", "mixer/blendMode", "synth/noise"])
        self.assertEqual(_seeds(program), [22, 22])


class ChainCallCopyIsolationTest(unittest.TestCase):
    """Calling a copy must not mutate the binding it was copied from."""

    def test_a_named_argument_on_the_copy_does_not_leak_to_the_original(self):
        # `q` carries the blendTex read, `p` must stay a bare blendMode. The
        # argument's noise draw is seeded 49 from its own occurrence, next to
        # the generator's 22 and the copy's 61.
        program = _compile(
            "let p = blendMode()",
            "let q = p(blendTex: noise())",
            "noise().p().write(o0)",
            "noise().q().write(o1)",
        )
        self.assertEqual(
            _chains(program),
            [
                [("synth/noise", 22, []), ("mixer/blendMode", None, []), "write"],
                [("synth/noise", 61, []), ("mixer/blendMode", None, [49]), "write"],
            ],
        )

    def test_the_original_and_the_copy_keep_their_own_reads_under_call_swap(self):
        # Same two calls, reversed: the seeds swap chains with the bindings and
        # the argument read follows the copy rather than the call order.
        program = _compile(
            "let p = blendMode()",
            "let q = p(blendTex: noise())",
            "noise().q().write(o0)",
            "noise().p().write(o1)",
        )
        self.assertEqual(
            _chains(program),
            [
                [("synth/noise", 22, []), ("mixer/blendMode", None, [49]), "write"],
                [("synth/noise", 61, []), ("mixer/blendMode", None, []), "write"],
            ],
        )

    def test_a_copy_of_a_copy_still_draws_one_texture(self):
        program = _compile(
            "let p = noise()",
            "let q = p",
            "let r = q",
            "r().write(o0)",
        )
        self.assertEqual(_ids(program), ["synth/noise"])
        self.assertEqual(_seeds(program), [28])

    def test_calling_the_original_partial_after_copying_it_is_unchanged(self):
        # The argument added to `q` must not appear on `p`, even after `r = q`:
        # `p` still draws its own bare blendMode while `r` keeps the read.
        program = _compile(
            "let p = blendMode()",
            "let q = p(blendTex: noise())",
            "let r = q",
            "noise().r().write(o0)",
            "noise().p().write(o1)",
        )
        self.assertEqual(
            _chains(program),
            [
                [("synth/noise", 22, []), ("mixer/blendMode", None, [49]), "write"],
                [("synth/noise", 61, []), ("mixer/blendMode", None, []), "write"],
            ],
        )


if __name__ == "__main__":
    unittest.main()
