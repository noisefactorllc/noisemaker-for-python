"""Let arguments capture the bindings they mention (no oracle).

A `let` sees the bindings that existed when it was declared, so a name that a
later `let` re-declares cannot change what an earlier replacement reads:

    let a = noise()
    let c = blendMode(blendTex: a())
    let a = a()            # reads the captured noise(), never itself

The replacement must use the captured binding, not the name's current value.
Capturing applies to arguments only: a callee keeps resolving where it is used.
"""

import unittest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

HEADER = "search synth, mixer\nseed 7\n"
TAIL = "\nnoise().c().noise().write(o0)\nrender(o0)"
# `let c = blendMode(blendTex: <source>())` with the replacement's own name.
REPLACEMENT = "let c = noise()\nlet c = blendMode(blendTex: c())"


def _compile(body, tail=TAIL):
    return compile_dsl(HEADER + body + tail, _meta()["effects"])


def _steps(chain):
    """Flatten a compiled chain, inlining nested sources in source order."""
    out = []
    for step in chain["steps"]:
        out.append(step)
        for inline in step.get("inlineChains") or ():
            out.append({"surface": inline["surface"], "chain": inline["chain"]})
            out.extend(_steps(inline["chain"]))
    return out


def _effects(program):
    return [
        (step["effect_id"], step["params"].get("seed"))
        for step in _steps(program["chains"][0])
        if "effect_id" in step
    ]


def _nested_steps(chain):
    return [
        (step["effect_id"], step["params"].get("seed"))
        for step in _steps(chain)
        if "effect_id" in step
    ]


def _nested(program):
    """The compiled source chains, as lists of (effect_id, seed)."""
    return [
        _nested_steps(inline["chain"])
        for step in program["chains"][0]["steps"]
        for inline in step.get("inlineChains") or ()
    ]


def _kinds(program):
    return [step["kind"] for step in program["chains"][0]["steps"]]


class ReplacementCapturesEarlierBindingTest(unittest.TestCase):
    def test_replacement_reads_the_old_binding_not_itself(self):
        program = _compile(REPLACEMENT)
        self.assertEqual(
            _effects(program),
            [
                ("synth/noise", 22),
                ("mixer/blendMode", None),
                ("synth/noise", 83),
                ("synth/noise", 61),
            ],
        )
        self.assertEqual(_nested(program), [[("synth/noise", 83)]])

    def test_existing_draws_are_preserved(self):
        program = _compile(REPLACEMENT)
        self.assertEqual(_kinds(program), ["effect", "effect", "effect", "write"])
        seeds = [
            step["params"].get("seed")
            for step in program["chains"][0]["steps"]
            if step["kind"] == "effect"
        ]
        self.assertEqual(seeds, [22, None, 61])


class ArgumentCaptureTest(unittest.TestCase):
    """Every bound name in a let's arguments is captured at declaration."""

    def test_argument_capture_survives_redeclaring_the_argument(self):
        program = _compile(
            "let a = noise()\nlet c = blendMode(blendTex: a())\nlet a = a()"
        )
        self.assertEqual(_nested(program), [[("synth/noise", 96)]])
        self.assertEqual(
            _effects(program),
            [
                ("synth/noise", 22),
                ("mixer/blendMode", None),
                ("synth/noise", 96),
                ("synth/noise", 61),
            ],
        )

    def test_argument_capture_survives_a_replacement_of_another_effect(self):
        program = _compile(
            "let a = noise()\nlet c = blendMode(blendTex: a())\nlet a = perlin()"
        )
        self.assertEqual(_nested(program), [[("synth/noise", 96)]])
        self.assertEqual(
            _effects(program)[:2], [("synth/noise", 22), ("mixer/blendMode", None)]
        )

    def test_captured_argument_does_not_recurse(self):
        program = _compile(
            'let c = noise()\nlet b = blendMode(blendTex: c())\nlet c = b(_id: "q")'
        )
        self.assertEqual(_nested(program), [[("synth/noise", 83)]])
        self.assertEqual(_kinds(program), ["effect", "effect", "effect", "write"])


class SharedCaptureTest(unittest.TestCase):
    """Two lets may capture the same earlier binding, each independently."""

    def test_two_lets_capture_the_same_binding(self):
        program = _compile(
            "let a = noise()\nlet c = blendMode(blendTex: a())\nlet d = blendMode(blendTex: a())\nlet a = perlin()"
        )
        # Both captures read the noise() that existed at declaration time, not
        # the perlin() that replaced the name afterwards; only the capture that
        # is actually drawn appears as an inline chain.
        self.assertEqual(_nested(program), [[("synth/noise", 96)]])
        self.assertEqual(_effects(program)[:4], [
            ("synth/noise", 22),
            ("mixer/blendMode", None),
            ("synth/noise", 96),
            ("synth/noise", 61),
        ])
        self.assertNotIn("elementKeys", program)

    def test_one_capture_reused_twice_keeps_its_seed(self):
        program = _compile(
            "let a = noise()\nlet c = blendMode(blendTex: a())\nlet a = perlin()",
            "\nnoise().c().c().write(o0)\nrender(o0)",
        )
        self.assertEqual(_nested(program), [[("synth/noise", 96)], [("synth/noise", 96)]])


class CalleeIsNotCapturedTest(unittest.TestCase):
    """A callee resolves where it is used; only arguments are captured."""

    def test_bound_value_does_not_shadow_the_effect_it_calls(self):
        program = _compile(
            "let noise = 5\nlet p = noise(scaleX: noise)",
            "p().write(o0)\nrender(o0)",
        )
        steps = [step for step in _steps(program["chains"][0]) if "effect_id" in step]
        self.assertEqual([(s["effect_id"], s["params"].get("scaleX")) for s in steps],
                         [("synth/noise", 5)])

    def test_numeric_alias_in_callee_keeps_effect_and_captures_its_args(self):
        # `noise` is a numeric let, so the callee stays the effect while the
        # `octaves: noise` argument still reads the bound 5.
        program = _compile(
            "let noise = 5\nlet p = blendMode(blendTex: noise(octaves: noise))",
            "\nnoise().p().write(o0)\nrender(o0)",
        )
        self.assertEqual(
            _effects(program),
            [("synth/noise", 22), ("mixer/blendMode", None), ("synth/noise", 85)],
        )
        inline = [
            step
            for step in program["chains"][0]["steps"]
            for chain in step.get("inlineChains") or ()
            for step in chain["chain"]["steps"]
            if "effect_id" in step
        ]
        self.assertEqual([(s["effect_id"], s["params"].get("octaves")) for s in inline],
                         [("synth/noise", 5)])

    def test_bare_identifier_alias_keeps_the_old_binding(self):
        program = _compile(
            "let a = noise()\nlet b = a\nlet a = perlin()",
            "noise().b().write(o0)\nrender(o0)",
        )
        steps = [step for step in _steps(program["chains"][0]) if "effect_id" in step]
        # `a` is perlin by now; `b` still calls the captured noise chain.
        self.assertEqual([s["effect_id"] for s in steps], ["synth/noise", "synth/noise"])


class DiagnosticNamesTest(unittest.TestCase):
    """Errors name the authored binding, never the private capture alias."""

    def test_calling_a_captured_value_names_the_authored_binding(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = 3\nlet c = blendMode(blendTex: a())")
        self.assertEqual(str(caught.exception), '<dsl>:4:29: Binding "a" is not callable')
        self.assertNotIn("'", str(caught.exception))

    def test_uncalled_captured_argument_compiles(self):
        program = _compile(
            "let a = noise()\nlet c = blendMode(blendTex: a)\nlet a = noise().noise()",
            "\nnoise().c().write(o0)\nrender(o0)",
        )
        self.assertEqual(_nested(program), [[("synth/noise", 96)]])
        self.assertEqual(
            _effects(program),
            [("synth/noise", 33), ("mixer/blendMode", None), ("synth/noise", 96)],
        )

    def test_octaves_read_the_captured_number(self):
        program = _compile(
            "let n = 3\nlet c = noise(octaves: n)\nlet n = 5",
            "\nc().write(o0)\nrender(o0)",
        )
        steps = [step for step in _steps(program["chains"][0]) if "effect_id" in step]
        self.assertEqual([s["params"].get("octaves") for s in steps], [3.0])


class CaptureBoundaryTest(unittest.TestCase):
    """A let captures once, however many times a name appears in its arguments."""

    def test_a_name_repeated_in_one_argument_list_is_captured_once(self):
        program = _compile(
            "let n = 3\nlet c = noise(scaleX: n, scaleY: n)\nlet n = 5",
            "\nc().write(o0)\nrender(o0)",
        )
        self.assertEqual(
            _effects(program), [("synth/noise", 83)]
        )
        noise = [
            step
            for step in _steps(program["chains"][0])
            if step.get("effect_id") == "synth/noise"
        ]
        self.assertEqual(
            [(s["params"].get("scaleX"), s["params"].get("scaleY")) for s in noise],
            [(3.0, 3.0)],
        )

    def test_a_replacement_that_captures_its_own_name_reads_the_old_binding(self):
        # `a` is redeclared as a blendMode whose argument captures the earlier
        # `a()`; the capture must resolve to the first noise, not recurse.
        program = _compile(
            "let a = noise()\nlet c = blendMode(blendTex: a())\n"
            "let a = blendMode(blendTex: a())",
            "\nnoise().c().write(o0)\nrender(o0)",
        )
        self.assertEqual(
            _effects(program),
            [("synth/noise", 22), ("mixer/blendMode", None), ("synth/noise", 96)],
        )
        self.assertEqual(_nested(program), [[("synth/noise", 96)]])

    def test_capture_through_a_bare_alias_survives_rebinding_the_alias(self):
        # `b` copies `a`; `c` captures `b()`. Rebinding `b` afterwards must not
        # change what `c` draws.
        program = _compile(
            "let a = noise()\nlet b = a\nlet c = blendMode(blendTex: b())\n"
            "let b = perlin()",
            "\nnoise().c().write(o0)\nrender(o0)",
        )
        self.assertEqual(
            _effects(program),
            [("synth/noise", 22), ("mixer/blendMode", None), ("synth/noise", 96)],
        )
        self.assertEqual(_nested(program), [[("synth/noise", 96)]])

    def test_capture_inside_a_part_body_reads_the_binding_at_declaration(self):
        source = (
            HEADER
            + "part layer {\n"
            + "  let n = 3\n"
            + "  let c = noise(scaleX: n)\n"
            + "  let n = 5\n"
            + "  c().write(o0)\n"
            + "}\n"
            + 'use(layer, _id: "one")\n'
            + "render(o0)"
        )
        program = compile_dsl(source, _meta()["effects"])
        noise = [
            step
            for step in _steps(program["chains"][0])
            if step.get("effect_id") == "synth/noise"
        ]
        self.assertEqual([s["params"].get("scaleX") for s in noise], [3.0])
        self.assertEqual([s["params"].get("seed") for s in noise], [87])

    def test_two_distinct_captured_names_keep_their_old_values(self):
        program = _compile(
            "let n = 3\nlet k = 2\nlet c = noise(scaleX: n, scaleY: k)\nlet n = 5\nlet k = 7",
            "\nc().write(o0)\nrender(o0)",
        )
        noise = [
            step
            for step in _steps(program["chains"][0])
            if step.get("effect_id") == "synth/noise"
        ]
        self.assertEqual(
            [(s["params"].get("scaleX"), s["params"].get("scaleY")) for s in noise],
            [(3.0, 2.0)],
        )

    def test_capture_does_not_travel_through_a_value_alias(self):
        # `m` copies `n`, but a plain value let is read where it is used, so
        # rebinding `n` before `c` is drawn is what `c`'s argument sees.
        program = _compile(
            "let n = 3\nlet m = n\nlet c = noise(scaleX: m)\nlet n = 5",
            "\nc().write(o0)\nrender(o0)",
        )
        noise = [
            step
            for step in _steps(program["chains"][0])
            if step.get("effect_id") == "synth/noise"
        ]
        self.assertEqual([s["params"].get("scaleX") for s in noise], [5.0])

    def test_names_inside_a_nested_subchain_argument_are_captured(self):
        program = _compile(
            "let n = 3\nlet k = 2\n"
            "let c = blendMode(blendTex: noise().noise(scaleX: n, octaves: k))\n"
            "let n = 5\nlet k = 9",
            "\nnoise().c().write(o0)\nrender(o0)",
        )
        inline = [
            step
            for step in program["chains"][0]["steps"]
            for chain in step.get("inlineChains") or ()
            for step in chain["chain"]["steps"]
            if step.get("effect_id") == "synth/noise" and "scaleX" in step["params"]
        ]
        self.assertEqual(
            [(s["params"].get("scaleX"), s["params"].get("octaves")) for s in inline],
            [(3.0, 2.0)],
        )


if __name__ == "__main__":
    unittest.main()
