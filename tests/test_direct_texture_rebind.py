"""A captured draw stays captured when its callee is rebound (Python 2.x).

The saved call is supplied directly to `blendTex` after `let a = noise`
rebinds the callee the texture was captured from. Both the direct form and
the `let d = blendMode(blendTex: c)` form must compile and keep the saved
source as the blend input.

Without the rebind the saved callee still names the chain `noise().noise()`,
which is not an effect, so the pinned compiler refuses the call; those
programs are asserted to raise `Unknown effect "a"`.
"""

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import _meta

HEADER = "search synth, mixer\nseed 7\n"

UNREBOUND = r'Unknown effect "a"'


def _program(body):
    return compile_dsl(HEADER + body + "\nrender(o0)\n", _meta()["effects"])


def _blend(program):
    return next(s for s in program["chains"][0]["steps"] if s.get("effect_id") == "mixer/blendMode")


def _producer(program):
    blend = _blend(program)
    inline = blend["inlineChains"][0]["chain"]["steps"]
    return next(s for s in inline if s.get("kind") == "effect")


class DirectTextureRebindTest(unittest.TestCase):
    def test_direct_saved_call_compiles_after_rebind(self):
        program = _program(
            "let a = noise().noise()\n"
            "let c = a()\n"
            "let a = noise\n"
            "noise().blendMode(blendTex: c).write(o0)"
        )
        outer = program["chains"][0]["steps"][0]
        self.assertEqual(outer["effect_id"], "synth/noise")
        self.assertEqual(outer["params"]["seed"], 61)
        # The rebound `a` is not the texture: the blend input is the saved source.
        blend = _blend(program)
        self.assertEqual(blend["surfaces"]["blendTex"], ("surface", "inline:0"))
        producer = _producer(program)
        self.assertEqual(producer["effect_id"], "synth/noise")
        self.assertEqual(producer["params"]["seed"], 32)
        self.assertEqual(_effect_seeds(program), [61, None, 32])

    def test_unrebound_callee_rebind_is_refused(self):
        with self.assertRaisesRegex(Exception, UNREBOUND):
            _program(
                "let a = noise().noise()\n"
                "let c = a()\n"
                "noise().blendMode(blendTex: c).write(o0)"
            )

    def test_saved_call_through_let_still_loads_the_texture(self):
        program = _program(
            "let a = noise().noise()\n"
            "let c = a()\n"
            "let a = noise\n"
            "let d = blendMode(blendTex: c)\n"
            "solid().d().write(o0)"
        )
        steps = program["chains"][0]["steps"]
        self.assertEqual(steps[0]["effect_id"], "synth/solid")
        blend = _blend(program)
        self.assertEqual(blend["surfaces"]["blendTex"], ("surface", "inline:0"))
        inline = blend["inlineChains"][0]["chain"]["steps"]
        self.assertTrue(inline)
        self.assertEqual(inline[0]["effect_id"], "synth/noise")
        self.assertEqual(inline[0]["params"]["seed"], 32)
        self.assertEqual(_effect_seeds(program), [None, None, 32])

    def test_ordinary_call_without_rebind_is_refused(self):
        with self.assertRaisesRegex(Exception, UNREBOUND):
            _program(
                "let a = noise().noise()\n"
                "let c = a()\n"
                "noise().blendMode(blendTex: c()).write(o0)"
            )

    def test_copied_call_survives_rebind(self):
        program = _program(
            "let a = noise().noise()\n"
            "let c = a()\n"
            "let a = noise\n"
            "let e = c\n"
            "noise().blendMode(blendTex: e).write(o0)"
        )
        self.assertEqual(program["chains"][0]["steps"][0]["params"]["seed"], 61)
        self.assertEqual(_producer(program)["effect_id"], "synth/noise")
        self.assertEqual(_producer(program)["params"]["seed"], 32)

    def test_unrebound_copied_call_is_refused(self):
        with self.assertRaisesRegex(Exception, UNREBOUND):
            _program(
                "let a = noise().noise()\n"
                "let c = a()\n"
                "let e = c\n"
                "noise().blendMode(blendTex: e).write(o0)"
            )

    def test_rebound_callee_called_as_statement_is_refused(self):
        with self.assertRaisesRegex(Exception, UNREBOUND):
            _program(
                "let a = noise().noise()\n"
                "let c = a()\n"
                "let a = noise\n"
                "c().write(o0)"
            )

    def test_rebound_callee_called_as_copied_statement_is_refused(self):
        with self.assertRaisesRegex(Exception, UNREBOUND):
            _program(
                "let a = noise().noise()\n"
                "let c = a()\n"
                "let d = c\n"
                "let a = noise\n"
                "d().write(o0)"
            )

    def test_plain_partial_is_untouched(self):
        program = _program(
            "let a = noise()\n"
            "let c = a()\n"
            "let a = noise\n"
            "noise().blendMode(blendTex: c).write(o0)"
        )
        self.assertEqual(_producer(program)["effect_id"], "synth/noise")
        self.assertEqual(_effect_seeds(program), [22, None, 83])


class CapturedDrawControlsTest(unittest.TestCase):
    """The plain cases the rebind must leave alone, as seed-for-seed controls."""

    def test_part_use_keeps_the_saved_texture_seed(self):
        plain = _program(
            "let c = noise()\n"
            "part p {\n"
            "  let e = c\n"
            "  noise().blendMode(blendTex: e).write(o0)\n"
            "}\n"
            "use(p)"
        )
        rebound = _program(
            "let c = noise()\n"
            "part p {\n"
            "  let noise = noise\n"
            "  let e = c\n"
            "  noise().blendMode(blendTex: e).write(o0)\n"
            "}\n"
            "use(p)"
        )
        # The string form `blendTex: e` takes the part's outer prefix, so the
        # seed is the declaration's, and the rebind must not shift it.
        self.assertEqual(_effect_seeds(plain), [24, None, 34])
        self.assertEqual(_effect_seeds(rebound), [24, None, 34])
        # Neither program names an element with `_id`, so the rebind must not
        # invent one: the captured draw adds no key of its own.
        self.assertEqual(plain.get("elementKeys"), rebound.get("elementKeys"))

    def test_saved_texture_with_id_keeps_its_state_key_outside_a_part(self):
        plain = _program('let c = noise(_id: "x")\nlet e = c\ne().write(o0)')
        rebound = _program('let c = noise(_id: "x")\nlet noise = noise\nlet e = c\ne().write(o0)')
        self.assertEqual(_effect_seeds(plain), [23])
        self.assertEqual(_effect_seeds(rebound), [23])
        self.assertEqual(plain["elementKeys"], {"x": {"op": "synth.noise", "key": "id_x@synth.noise"}})
        self.assertEqual(rebound["elementKeys"], plain["elementKeys"])
        self.assertEqual(rebound["chains"][0]["steps"][0]["state_key"], "id_x@synth.noise")

    def test_duplicate_id_on_a_captured_draw_matches_the_direct_path(self):
        body = (
            'noise().blendMode(blendTex: c(_id: "q"))\n'
            '  .blendMode(blendTex: c(_id: "q")).write(o0)'
        )
        captured = _program(
            "let a = noise().noise()\n"
            "let c = a()\n"
            "let a = noise\n" + body
        )
        direct = _program("let c = noise()\n" + body)
        # Both paths claim "q" for the first invocation; the repeat draws under
        # the saved occurrence with no state key of its own, so the two
        # invocations stay distinct elements.
        self.assertEqual(_seed_keys(captured), [(61, None), (93, "id_q@synth.noise"), (32, None)])
        self.assertEqual(_seed_keys(direct), [(22, None), (93, "id_q@synth.noise"), (83, None)])
        self.assertEqual(captured["elementKeys"], direct["elementKeys"])
        self.assertEqual(captured["elementKeys"], {"q": {"op": "synth.noise", "key": "id_q@synth.noise"}})
        for program in (captured, direct):
            duplicates = [d for d in program["diagnostics"] if d["code"] == "S010"]
            self.assertEqual(len(duplicates), 1)

    def test_duplicate_id_on_a_captured_draw_in_a_part_keeps_the_outer_prefix(self):
        program = _program(
            "let a = noise().noise()\n"
            "let c = a()\n"
            "let a = noise\n"
            "part p {\n"
            '  noise().blendMode(blendTex: c(_id: "q"))\n'
            '    .blendMode(blendTex: c(_id: "q")).write(o0)\n'
            "}\n"
            'use(p, _id: "u")'
        )
        self.assertEqual(
            _seed_keys(program),
            [(21, None), (72, "id_u/q@synth.noise"), (78, None)],
        )
        self.assertEqual(program["elementKeys"], {"u/q": {"op": "synth.noise", "key": "id_u/q@synth.noise"}})


def _seed_keys(program):
    keys = []

    def walk(steps):
        for step in steps:
            if step.get("effect_id") == "synth/noise":
                keys.append(((step.get("params") or {}).get("seed"), step.get("state_key")))
            for inline in step.get("inlineChains") or ():
                walk(inline["chain"]["steps"])

    for chain in program["chains"]:
        walk(chain["steps"])
    return keys


def _effect_seeds(program):
    seeds = []

    def walk(steps):
        for step in steps:
            if step.get("kind") == "effect":
                seeds.append((step.get("params") or {}).get("seed"))
            for inline in step.get("inlineChains") or ():
                walk(inline["chain"]["steps"])

    for chain in program["chains"]:
        walk(chain["steps"])
    return seeds


if __name__ == "__main__":
    unittest.main()
