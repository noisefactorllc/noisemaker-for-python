"""GAP-838 nested-chain and bare-alias let cycles fail instead of recursing.

Upstream `noisemaker` #1211 fixed a compiler stack overflow: a let whose saved
texture argument reaches back to the let being expanded must report a
compilation diagnostic (a coded S005 texture cycle, or the port's existing
"Unknown effect" error) rather than expand without end.

Three programs are covered, all through the real shipped compiler:

1. self-cycle ``let c = blendMode(blendTex: noise().c())``;
2. mutual cycle between two generator-nested partials;
3. redeclared bare-alias cycle, where ``c = a()`` copies a chain binding and a
   later ``let a`` rebinds the name the copy's callee mentions.

Each case is compiled with a lowered recursion limit, so an unbounded expansion
surfaces as ``RecursionError`` and fails the test instead of passing on a deep
CPython stack. Unused-binding and earlier-different-binding controls must still
compile, which keeps the failures from being vacuous.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

# Deep enough for the compiler's own nesting, far too shallow for an unbounded
# let expansion; an overflow shows up as RecursionError, never as a DslError.
RECURSION_LIMIT = 150

SELF_CYCLE = (
    "let c = blendMode(blendTex: noise().c())",
    "noise().c().write(o0)",
)

MUTUAL_CYCLE = (
    "let a = blendMode(blendTex: noise().b())",
    "let b = blendMode(blendTex: noise().a())",
    "noise().a().write(o0)",
)

REDECLARED_BARE_ALIAS_CYCLE = (
    "let a = noise().noise()",
    "let c = a()",
    "let a = blendMode(blendTex: c)",
    "noise().a().write(o0)",
)

# Controls: same lets, but nothing expands the cyclic binding.
SELF_CYCLE_UNUSED = (
    "let c = blendMode(blendTex: noise().c())",
    "noise().write(o0)",
)

MUTUAL_CYCLE_UNUSED = (
    "let a = blendMode(blendTex: noise().b())",
    "let b = blendMode(blendTex: noise().a())",
    "noise().write(o0)",
)

REDECLARED_CYCLE_UNUSED = (
    "let a = noise().noise()",
    "let c = a()",
    "let a = blendMode(blendTex: c)",
    "noise().write(o0)",
)

# `a` names a partial before `c` copies it, so `blendTex: c` reaches that
# earlier binding instead of the redeclaration.
EARLIER_DIFFERENT_BINDING = (
    "let a = noise()",
    "let c = a()",
    "let a = blendMode(blendTex: c)",
    "noise().a().write(o0)",
)


def _effects():
    return _meta()["effects"]


def _compile(*statements, seed=7, search="synth, mixer"):
    source = "\n".join((f"search {search}", f"seed {seed}", *statements, "render(o0)"))
    return compile_dsl(source, _effects())


def _compile_shallow(*statements, seed=7, search="synth, mixer"):
    """Compile with a recursion limit too low for an unbounded expansion."""
    previous = sys.getrecursionlimit()
    sys.setrecursionlimit(RECURSION_LIMIT)
    try:
        return _compile(*statements, seed=seed, search=search)
    finally:
        sys.setrecursionlimit(previous)


def _all_steps(program):
    """Every step, including those inside inline (surface argument) chains."""
    found = []

    def walk(steps):
        for step in steps:
            found.append(step)
            for bundle in step.get("inlineChains") or ():
                walk(bundle["chain"]["steps"])

    for chain in program["chains"]:
        walk(chain["steps"])
    return found


def _effect_ids(program):
    def walk(steps):
        found = []
        for step in steps:
            if step["kind"] == "effect":
                found.append(step["effect_id"])
            for bundle in step.get("inlineChains") or ():
                found.extend(walk(bundle["chain"]["steps"]))
        return found

    return [effect_id for chain in program["chains"] for effect_id in walk(chain["steps"])]


def _seeds(program):
    return [
        (step["effect_id"], step["params"]["seed"])
        for step in _all_steps(program)
        if step["kind"] == "effect" and "seed" in step["params"]
    ]


class LetCycleFailureTest(unittest.TestCase):
    def test_self_cycle_after_a_generator_reports_s005(self):
        with self.assertRaises(DslError) as caught:
            _compile_shallow(*SELF_CYCLE)
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: c -> c", str(caught.exception))
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 29))

    def test_mutual_cycle_through_generator_nested_partials_reports_s005(self):
        with self.assertRaises(DslError) as caught:
            _compile_shallow(*MUTUAL_CYCLE)
        self.assertEqual(caught.exception.code, "S005")
        self.assertIn("Texture argument cycle detected: a -> b -> a", str(caught.exception))
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 29))

    def test_redeclared_bare_alias_cycle_is_a_compilation_error(self):
        # The copy `c = a()` saved the chain `a`, and the redeclaration rebinds
        # `a`; expanding it names a callee that is not an effect. The port
        # reports that as a compilation error rather than overflowing, and the
        # error is not silent.
        with self.assertRaises(DslError) as caught:
            _compile_shallow(*REDECLARED_BARE_ALIAS_CYCLE)
        self.assertIn('Unknown effect "a"', str(caught.exception))
        self.assertEqual((caught.exception.line, caught.exception.column), (5, 29))
        self.assertIsNone(caught.exception.code)

    def test_every_case_fails_without_a_recursion_error(self):
        # The lowered limit makes an unbounded expansion a RecursionError, so a
        # passing case here is proof the compiler stopped on its own.
        for program in (SELF_CYCLE, MUTUAL_CYCLE, REDECLARED_BARE_ALIAS_CYCLE):
            with self.subTest(program=program[0]):
                try:
                    _compile_shallow(*program)
                except DslError:
                    continue
                except RecursionError:  # pragma: no cover - regression guard
                    self.fail(f"unbounded let expansion: {program}")
                self.fail(f"expected a compilation error for: {program}")


class LetCycleControlTest(unittest.TestCase):
    def test_an_unused_self_cycle_let_still_compiles(self):
        program = _compile(*SELF_CYCLE_UNUSED)
        self.assertEqual(_seeds(program), [("synth/noise", 22)])
        self.assertEqual(_effect_ids(program), ["synth/noise"])

    def test_unused_mutual_cycle_lets_still_compile(self):
        program = _compile(*MUTUAL_CYCLE_UNUSED)
        self.assertEqual(_seeds(program), [("synth/noise", 61)])
        self.assertEqual(_effect_ids(program), ["synth/noise"])

    def test_an_unused_redeclared_alias_cycle_still_compiles(self):
        program = _compile(*REDECLARED_CYCLE_UNUSED)
        self.assertEqual(_seeds(program), [("synth/noise", 61)])

    def test_an_earlier_different_binding_still_compiles(self):
        program = _compile(*EARLIER_DIFFERENT_BINDING)
        self.assertEqual(
            _effect_ids(program),
            ["synth/noise", "mixer/blendMode", "synth/noise"],
        )
        self.assertEqual(_seeds(program), [("synth/noise", 22), ("synth/noise", 83)])

    def test_the_controls_share_the_failing_programs_lets(self):
        # Non-vacuity: the controls differ from the failing programs only in the
        # statement that expands the cyclic binding.
        self.assertEqual(len(SELF_CYCLE_UNUSED), len(SELF_CYCLE))
        self.assertEqual(SELF_CYCLE_UNUSED[0], SELF_CYCLE[0])
        self.assertEqual(MUTUAL_CYCLE_UNUSED[:2], MUTUAL_CYCLE[:2])
        self.assertEqual(REDECLARED_CYCLE_UNUSED[:3], REDECLARED_BARE_ALIAS_CYCLE[:3])
        with self.assertRaises(DslError):
            _compile_shallow(*REDECLARED_BARE_ALIAS_CYCLE)


if __name__ == "__main__":
    unittest.main()
