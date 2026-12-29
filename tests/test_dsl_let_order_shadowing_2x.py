"""Let-binding order and shadowing edge cases, pinned against the 2.x compiler.

Facts verified against this checkout (src/noisemaker_cpu/dsl/compiler.py):

1. A `let` shadows an effect name at a value position and in the callee
   position: `let noise = 5` then `noise(scaleX: noise)` still draws
   `synth/noise` with the bound 5. The effect name in the callee slot is
   resolved from the catalog, never from the binding.
2. The input surfaces `osc()` / `midi()` / `audio()` are callee keywords, so a
   `let` with the same name never intercepts the call form: `let osc = 5`
   leaves `osc(type: ..., speed: 3)` an Oscillator descriptor, and
   `let midi = 5` / `let audio = 5` leave those calls the unsupported-input
   marker (one warning, no param bound). The binding stays live at a value
   position in the same call's arguments.
3. Forward references are rejected at the read: a chain (or a subchain body,
   or an inline texture argument) that reads a let declared by a later
   statement reports "Variable used before assignment". A let's own value may
   forward-reference a later let (that is allowed), but not the declaration
   form that names nothing resolvable.
4. Statement order: a chain sees the latest let declared at or before it; a
   later `let` of the same name rebinds it for later chains only. A let's
   value captures its names at declaration, so rebinding an argument name
   after the declaration does not change the value already built.

Stdlib unittest only (pytest is not installed in this sandbox).
"""

import contextlib
import io
import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]


def _compile(body, search="synth"):
    warnings = io.StringIO()
    with contextlib.redirect_stderr(warnings):
        program = compile_dsl(f"search {search}\n{body}\nrender(o0)\n", EFFECTS)
    return program, warnings.getvalue()


def _steps(program, chain=0):
    return program["chains"][chain]["steps"]


def _param(program, name, chain=0):
    for step in _steps(program, chain):
        if step.get("kind") == "effect":
            return step["params"].get(name)
    return None


class EffectNameShadowingTest(unittest.TestCase):
    def test_a_let_shadows_an_effect_name_at_both_positions(self):
        program, _ = _compile("let noise = 5\nnoise(scaleX: noise).write(o0)")
        self.assertEqual(_steps(program)[0]["effect_id"], "synth/noise")
        self.assertEqual(_param(program, "scaleX"), 5.0)

    def test_a_let_shadowing_a_chained_effect_name_leaves_the_chain_step(self):
        program, _ = _compile(
            "let invert = 2\nnoise(scaleX: invert).invert().write(o0)", "synth, filter"
        )
        effect_ids = [s["effect_id"] for s in _steps(program) if s.get("kind") == "effect"]
        self.assertEqual(effect_ids, ["synth/noise", "filter/invert"])
        self.assertEqual(_param(program, "scaleX"), 2.0)

    def test_a_shadowed_name_does_not_make_a_value_binding_callable(self):
        with self.assertRaises(DslError) as caught:
            _compile("let v = 5\nv().write(o0)")
        self.assertIn('Binding "v" is not callable', str(caught.exception))


class InputNameShadowingTest(unittest.TestCase):
    def test_a_let_named_osc_does_not_intercept_osc_calls(self):
        # `osc` is live as a value in the same call's arguments.
        program, warnings = _compile(
            "let osc = 5\nnoise(scaleX: osc(type: oscKind.sine, speed: osc)).write(o0)"
        )
        descriptor = _param(program, "scaleX")
        self.assertEqual(descriptor["type"], "Oscillator")
        self.assertEqual(descriptor["speed"], 5.0)
        self.assertEqual(warnings, "")

    def test_a_let_named_midi_or_audio_does_not_intercept_those_calls(self):
        for name in ("midi", "audio"):
            with self.subTest(name=name):
                program, warnings = _compile(
                    f"let {name} = 5\nnoise(scaleX: {name}(band: {name})).write(o0)"
                )
                self.assertNotIn("scaleX", _steps(program)[0]["params"])
                self.assertEqual(warnings.count(f"{name}() is unsupported"), 1)


class ForwardReferenceTest(unittest.TestCase):
    def test_a_chain_reading_a_later_let_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile("noise(scaleX: x).write(o0)\nlet x = 20")
        message = str(caught.exception)
        self.assertIn("Variable used before assignment: 'x'", message)
        self.assertTrue(message.startswith("<dsl>:2:15:"), message)

    def test_a_subchain_body_reading_a_later_let_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                'noise().subchain("s") { .invert(amount: x) }.write(o0)\nlet x = 1',
                "synth, filter",
            )
        self.assertIn("Variable used before assignment: 'x'", str(caught.exception))

    def test_an_inline_texture_argument_reading_a_later_let_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "noise().blendMode(blendTex: solid(color: x)).write(o0)\nlet x = 1",
                "synth, mixer",
            )
        self.assertIn("Variable used before assignment: 'x'", str(caught.exception))

    def test_a_let_value_may_reference_a_later_let(self):
        program, _ = _compile(
            "let a = osc(type: oscKind.sine, speed: b)\nlet b = 5\n"
            "noise(scaleX: a).write(o0)"
        )
        self.assertEqual(_param(program, "scaleX")["speed"], 5.0)

    def test_a_later_let_is_still_pending_when_its_use_is_early(self):
        # The binding is declared between the two chains, so only the second
        # chain may read it; the first one must not see it.
        with self.assertRaises(DslError):
            _compile("noise(scaleX: x).write(o0)\nlet x = 1\nnoise(scaleY: x).write(o1)")


class LetOrderTest(unittest.TestCase):
    def test_each_chain_sees_the_latest_let_before_it(self):
        program, _ = _compile(
            "let x = 10\nnoise(scaleX: x).write(o0)\nlet x = 90\nnoise(scaleX: x).write(o1)"
        )
        self.assertEqual(_param(program, "scaleX", 0), 10.0)
        self.assertEqual(_param(program, "scaleX", 1), 90.0)

    def test_a_let_after_the_first_chain_is_invisible_to_it(self):
        program, _ = _compile(
            "let x = 1\nnoise(scaleX: x).write(o0)\nlet y = 2\nnoise(scaleY: y).write(o1)"
        )
        self.assertNotIn("scaleY", _steps(program, 0)[0]["params"])
        self.assertEqual(_param(program, "scaleY", 1), 2.0)

    def test_a_let_value_captures_its_arguments_at_declaration(self):
        # `y` is built from `x = 1`; a later `let x = 7` must not rewrite it,
        # while a chain reading `x` directly sees the rebound value.
        program, _ = _compile(
            "let x = 2\nlet y = osc(type: oscKind.sine, speed: x)\nlet x = 7\n"
            "noise(scaleX: y, scaleY: x).write(o0)"
        )
        self.assertEqual(_param(program, "scaleX")["speed"], 2.0)
        self.assertEqual(_param(program, "scaleY"), 7.0)

    def test_two_declarations_then_a_read_use_the_last_one(self):
        program, _ = _compile("let x = 1\nlet x = 2\nnoise(scaleX: x).write(o0)")
        self.assertEqual(_param(program, "scaleX"), 2.0)


class DeferredValueTest(unittest.TestCase):
    def test_a_bare_alias_re_resolves_but_an_argument_is_captured(self):
        # `let y = x` stores an alias to `x`, so a later `let x` is seen; a
        # name inside a value's arguments is captured at declaration instead.
        program, _ = _compile(
            "let x = 2\nlet y = x\nlet z = osc(type: oscKind.sine, speed: x)\n"
            "let x = 7\nnoise(scaleX: y, scaleY: z).write(o0)"
        )
        self.assertEqual(_param(program, "scaleX"), 7.0)
        self.assertEqual(_param(program, "scaleY")["speed"], 2.0)

    def test_a_bare_value_naming_a_later_let_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile("let y = x\nlet x = 1\nnoise(scaleX: y).write(o0)")
        message = str(caught.exception)
        self.assertIn("Variable used before assignment: 'x'", message)
        self.assertTrue(message.startswith("<dsl>:2:9:"), message)

    def test_a_later_let_rebinding_an_effect_name_keeps_the_earlier_chain(self):
        program, _ = _compile(
            "noise(scaleX: 1).write(o0)\nlet noise = 5\nnoise(scaleX: noise).write(o1)"
        )
        self.assertEqual(_param(program, "scaleX", 0), 1.0)
        self.assertEqual(_param(program, "scaleX", 1), 5.0)
        self.assertEqual(_steps(program, 1)[0]["effect_id"], "synth/noise")


class CalleePositionTest(unittest.TestCase):
    def test_a_pending_name_in_callee_position_is_not_a_pending_read(self):
        # The callee slot resolves from the catalog; a name declared later is
        # an unknown effect there, not "used before assignment".
        with self.assertRaises(DslError) as caught:
            _compile("noise().write(o0)\nx().write(o1)\nlet x = solid")
        self.assertIn('Unknown effect "x"', str(caught.exception))

    def test_a_let_named_from_does_not_intercept_from(self):
        program, _ = _compile(
            "let from = 5\nfrom(synth, noise()).write(o0)\nnoise(scaleX: from).write(o1)"
        )
        self.assertEqual(_steps(program)[0]["effect_id"], "synth/noise")
        self.assertEqual(_param(program, "scaleX", 1), 5.0)


class PartBodyLetOrderTest(unittest.TestCase):
    def test_a_part_body_chain_cannot_read_a_later_body_let(self):
        # A statement part body declares its lets in body order, so a body
        # chain that reads a later body let is rejected rather than carrying
        # the bare name into the plan.
        with self.assertRaises(DslError) as caught:
            _compile(
                "part p {\n"
                "  noise(scaleX: y).write(o0)\n"
                "  let y = 3\n"
                "}\n"
                "use(p)"
            )
        self.assertIn("Variable used before assignment: 'y'", str(caught.exception))

    def test_a_part_body_chain_sees_body_lets_in_order(self):
        program, _ = _compile(
            "part p {\n"
            "  let x = 1\n"
            "  noise(scaleX: x).write(o0)\n"
            "  let x = 2\n"
            "  noise(scaleX: x).write(o1)\n"
            "}\n"
            "use(p)"
        )
        self.assertEqual(_param(program, "scaleX", 0), 1.0)
        self.assertEqual(_param(program, "scaleX", 1), 2.0)

    def test_a_part_body_chain_still_reads_an_outer_earlier_let(self):
        program, _ = _compile(
            "let g = 6\n"
            "part p {\n"
            "  noise(scaleX: g).write(o0)\n"
            "}\n"
            "use(p)"
        )
        self.assertEqual(_param(program, "scaleX"), 6.0)

    def test_an_outer_later_let_stays_pending_after_a_part_use(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "part p {\n"
                "  let a = 1\n"
                "  noise(scaleX: a).write(o1)\n"
                "}\n"
                "use(p)\n"
                "noise(scaleY: z).write(o0)\n"
                "let z = 3"
            )
        self.assertIn("Variable used before assignment: 'z'", str(caught.exception))


class PartBodyProgramPendingTest(unittest.TestCase):
    """A body chain is still inside the program's statement window.

    Verified against this checkout: the two part-expansion paths used to
    replace the pending set with body-relative names only, so a body chain
    that read a later *program* `let` carried the bare name into the plan
    (`{'scaleX': 'z'}`) while the same shape at program level raises S003.
    """

    def test_a_statement_body_chain_cannot_read_a_later_program_let(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "part p {\n"
                "  noise(scaleX: z).write(o0)\n"
                "}\n"
                "use(p)\n"
                "let z = 3"
            )
        message = str(caught.exception)
        self.assertIn("Variable used before assignment: 'z'", message)
        self.assertTrue(message.startswith("<dsl>:3:17:"), message)

    def test_an_in_chain_body_cannot_read_a_later_program_let(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "part p {\n"
                "  noise(scaleX: z)\n"
                "}\n"
                "noise().use(p).write(o0)\n"
                "let z = 3"
            )
        self.assertIn("Variable used before assignment: 'z'", str(caught.exception))

    def test_an_in_chain_body_cannot_read_a_later_body_let(self):
        # The chain path declares a body's lets as it walks them, so a later
        # body let is pending there too.
        with self.assertRaises(DslError) as caught:
            _compile(
                "part p {\n"
                "  noise(scaleX: q)\n"
                "  let q = 2\n"
                "}\n"
                "noise().use(p).write(o0)"
            )
        self.assertIn("Variable used before assignment: 'q'", str(caught.exception))

    def test_nested_use_body_cannot_read_an_outer_later_body_let(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "part inner {\n"
                "  noise(scaleX: z)\n"
                "}\n"
                "part outer {\n"
                "  use(inner).write(o0)\n"
                "  let z = 3\n"
                "}\n"
                "use(outer)"
            )
        self.assertIn("Variable used before assignment: 'z'", str(caught.exception))

    def test_nested_use_body_reads_an_outer_earlier_body_let(self):
        program, _ = _compile(
            "part inner {\n"
            "  noise(scaleX: z)\n"
            "}\n"
            "part outer {\n"
            "  let z = 3\n"
            "  use(inner).write(o0)\n"
            "}\n"
            "use(outer)"
        )
        self.assertEqual(_param(program, "scaleX"), 3.0)

    def test_a_body_local_let_shadows_a_pending_program_let(self):
        # A body let with a name the program declares later resolves normally:
        # the body's own declaration is the earlier one at that read.
        program, _ = _compile(
            "part p {\n"
            "  let z = 1\n"
            "  noise(scaleX: z).write(o0)\n"
            "}\n"
            "use(p)\n"
            "let z = 3"
        )
        self.assertEqual(_param(program, "scaleX"), 1.0)

    def test_a_body_local_let_shadows_a_program_let_only_inside_the_body(self):
        program, _ = _compile(
            "let x = 9\n"
            "part p {\n"
            "  let x = 1\n"
            "  noise(scaleX: x).write(o0)\n"
            "}\n"
            "use(p)\n"
            "noise(scaleY: x).write(o1)"
        )
        self.assertEqual(_param(program, "scaleX", 0), 1.0)
        self.assertEqual(_param(program, "scaleY", 1), 9.0)

    def test_a_body_let_shadowing_midi_and_audio_stays_a_value(self):
        program, warnings = _compile(
            "part p {\n"
            "  let midi = 3\n"
            "  let audio = 4\n"
            "  noise(scaleX: midi, scaleY: audio).write(o0)\n"
            "}\n"
            "use(p)"
        )
        self.assertEqual(
            (_param(program, "scaleX"), _param(program, "scaleY")), (3.0, 4.0)
        )
        self.assertEqual(warnings, "")


class TrailingPartBodyLetTest(unittest.TestCase):
    """Lets written after a body's last chain still declare.

    Verified against this checkout: the statement `use(p)` path only declared
    body lets it walked past on the way to a chain, so lets trailing the last
    chain were dropped and their declaration-time checks never ran, while the
    program level and an in-chain `use` both raised. Each case below asserts
    the same diagnostic the other two paths give.
    """

    def test_a_trailing_body_let_cannot_read_itself(self):
        with self.assertRaises(DslError) as caught:
            _compile("part p {\n  noise(scaleX: 1).write(o0)\n  let b = b\n}\nuse(p)")
        self.assertIn("Automation cycle detected: b -> b", str(caught.exception))

    def test_a_trailing_body_let_binding_an_unknown_name_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile("part p {\n  noise(scaleX: 1).write(o0)\n  let a = nothere\n}\nuse(p)")
        self.assertIn("Variable used before assignment: 'nothere'", str(caught.exception))

    def test_a_trailing_body_let_binding_null_is_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile("part p {\n  noise(scaleX: 1).write(o0)\n  let a = null\n}\nuse(p)")
        self.assertIn("Cannot assign null or undefined", str(caught.exception))

    def test_two_trailing_body_lets_forming_a_cycle_are_rejected(self):
        with self.assertRaises(DslError) as caught:
            _compile(
                "part p {\n  noise(scaleX: 1).write(o0)\n  let a = b\n  let b = a\n}\nuse(p)"
            )
        self.assertIn("Variable used before assignment: 'b'", str(caught.exception))

    def test_a_valid_trailing_body_let_leaves_the_chains_alone(self):
        program, _ = _compile(
            "part p {\n  noise(scaleX: 1).write(o0)\n  let a = 5\n}\nuse(p)"
        )
        self.assertEqual(_param(program, "scaleX"), 1.0)

    def test_an_in_chain_use_and_a_statement_use_agree_on_the_cycle(self):
        # The in-chain body has no write of its own; the statement body needs
        # one, so compare the diagnostic after its location prefix.
        with self.assertRaises(DslError) as in_chain:
            _compile("part p {\n  noise(scaleX: 1)\n  let b = b\n}\nnoise().use(p).write(o0)")
        with self.assertRaises(DslError) as statement:
            _compile("part p {\n  noise(scaleX: 1).write(o0)\n  let b = b\n}\nuse(p)")
        self.assertEqual(
            str(in_chain.exception).split(": ", 1)[1],
            str(statement.exception).split(": ", 1)[1],
        )


class MultipleLetTest(unittest.TestCase):
    def test_several_lets_between_chains_evaluate_in_statement_order(self):
        program, _ = _compile(
            "let a = 1\nlet b = osc(type: oscKind.sine, speed: a)\n"
            "noise(scaleX: a, scaleY: b).write(o0)\n"
            "let a = osc(type: oscKind.tri, speed: 2)\nnoise(scaleX: a).write(o1)"
        )
        self.assertEqual(_param(program, "scaleX", 0), 1.0)
        self.assertEqual(_param(program, "scaleY", 0)["speed"], 1.0)
        rebound = _param(program, "scaleX", 1)
        self.assertEqual((rebound["oscType"], rebound["speed"]), (1, 2.0))


if __name__ == "__main__":
    unittest.main()
