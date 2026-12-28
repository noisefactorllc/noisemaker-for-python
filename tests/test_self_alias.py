"""A let whose whole value is its own bare name is reported as a cycle.

`let noise = noise`, `let b = b` and `let n = n` all declare a name from a bare
read of that same name. The declaration can never resolve: on a first
declaration there is nothing to copy, and a repeated one would alias the
earlier binding onto itself. The pinned CPU compiler refuses every such let
with S001 — "Automation cycle detected: b -> b" at the identifier — before
capture runs, so it fires for a first declaration, for a repeated one, and
after a value binding alike, whether or not the name already has a binding.

Only a bare name equal to the declared name is caught. A captured call
(`let b = b()`), a distinct copy (`let a = b`) and a value named like a builtin
(`let noise = 5`) keep working. The engine diagnostic positions below are the
engine's, not this compiler's own choices: 3:13 for `let noise = noise` and 3:9
for `let b = b`, both at the identifier.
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


def _compile(*statements):
    source = "\n".join(("search synth, mixer", "seed 7", *statements, "render(o0)"))
    return compile_dsl(source, _effects())


def _effect_steps(program):
    return [
        step
        for chain in program["chains"]
        for step in chain["steps"]
        if step["kind"] == "effect"
    ]


class DirectSelfAliasTest(unittest.TestCase):
    def test_a_bare_self_alias_after_a_builtin_reports_s001_at_the_identifier(self):
        # `noise` names no binding yet, so this is not a copy of anything.
        with self.assertRaises(DslError) as caught:
            _compile("let noise = noise", "noise().write(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual(str(error), "<dsl>:3:13: Automation cycle detected: noise -> noise")
        self.assertEqual((error.line, error.column), (3, 13))

    def test_a_first_declaration_self_alias_reports_s001(self):
        # No earlier `b` exists; the declaration is still a cycle.
        with self.assertRaises(DslError) as caught:
            _compile("let b = b", "noise().write(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual(str(error), "<dsl>:3:9: Automation cycle detected: b -> b")
        self.assertEqual((error.line, error.column), (3, 9))

    def test_a_repeated_declaration_self_alias_reports_s001(self):
        with self.assertRaises(DslError) as caught:
            _compile("let b = noise()", "let b = b", "b().write(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual(str(error), "<dsl>:4:9: Automation cycle detected: b -> b")
        self.assertEqual((error.line, error.column), (4, 9))

    def test_an_unused_repeated_self_alias_is_rejected_at_declaration(self):
        with self.assertRaises(DslError) as caught:
            _compile("let b = noise()", "let b = b", "noise().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertEqual(str(caught.exception), "<dsl>:4:9: Automation cycle detected: b -> b")

    def test_a_chain_binding_self_alias_reports_s001(self):
        # `let b = noise().noise()` binds a chain; `let c = b` copies it, and a
        # bare `let b = b` over it is still a direct self-alias.
        with self.assertRaises(DslError) as caught:
            _compile("let b = noise().noise()", "let c = b", "let b = b", "noise().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertEqual(str(caught.exception), "<dsl>:5:9: Automation cycle detected: b -> b")

    def test_a_self_alias_after_a_string_value_reports_s001(self):
        # A value binding resolves lazily, so the self-alias is caught here
        # rather than through the value-binding cycle path.
        with self.assertRaises(DslError) as caught:
            _compile('let n = "abc"', "let n = n", "noise().write(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S001")
        self.assertEqual(str(error), "<dsl>:4:9: Automation cycle detected: n -> n")
        self.assertEqual((error.line, error.column), (4, 9))


class ValidSelfReferenceControlTest(unittest.TestCase):
    def test_an_earlier_captured_call_still_compiles(self):
        program = _compile("let b = noise()", "let b = b()", "b().write(o0)")
        steps = _effect_steps(program)
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])
        self.assertEqual(steps[0]["params"]["seed"], 37)

    def test_a_distinct_copy_keeps_the_original_draw(self):
        copy = _effect_steps(_compile("let b = noise()", "let a = b", "a().write(o0)"))
        direct = _effect_steps(_compile("let b = noise()", "b().write(o0)"))
        self.assertEqual(len(copy), 1)
        self.assertEqual([step["params"]["seed"] for step in copy], [22])
        self.assertEqual(copy[0]["params"]["seed"], direct[0]["params"]["seed"])

    def test_a_chain_binding_used_as_a_texture_still_compiles(self):
        # The chain-binding control: reading a chain as a surface argument
        # expands the chain's own draws, with no self-alias involved.
        program = _compile("let b = noise().noise()", "noise().blendMode(blendTex: b).write(o0)")
        inline = [
            [step["params"]["seed"] for step in entry["chain"]["steps"] if step["kind"] == "effect"]
            for step in _effect_steps(program)
            for entry in step.get("inlineChains") or ()
        ]
        self.assertEqual(inline, [[22, 85]])

    def test_a_redeclared_partial_still_draws_its_own_index(self):
        steps = _effect_steps(
            _compile("let b = noise()", "let b = noise()", "b().write(o0)")
        )
        self.assertEqual([step["params"]["seed"] for step in steps], [49])

    def test_shadowing_a_builtin_with_a_value_still_works(self):
        steps = _effect_steps(_compile("let noise = 5", "noise(scaleX: noise).write(o0)"))
        self.assertEqual([step["effect_id"] for step in steps], ["synth/noise"])
        self.assertEqual(steps[0]["params"]["scaleX"], 5.0)

    def test_an_element_id_survives_a_distinct_copy(self):
        steps = _effect_steps(
            _compile('let b = noise(_id: "k")', "let a = b", "a().write(o0)")
        )
        self.assertEqual([step["element_id"] for step in steps], ["k"])
        self.assertEqual([step["state_key"] for step in steps], ["id_k@synth.noise"])


if __name__ == "__main__":
    unittest.main()
