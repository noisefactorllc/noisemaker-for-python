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


class PointOfUseSavedDrawTest(unittest.TestCase):
    """The rebind programs compiled verbatim, with the saved call at point of use.

    Each program saves a draw, rebinds the callee it came from, then supplies
    the saved call straight to `blendTex`. The blend's input must be the saved
    draw resolved at its use, so a saved call reused at a second site keeps the
    seed it already draws under instead of drawing a fresh texture there.

    These three cases were red on the compiler before the fix, which resolved
    the saved call against the merged callee and linked a fresh producer there.
    They are ordinary assertions: nothing here marks an expected failure or a
    skip, so a regression shows up as a red result.
    """

    def _compile(self, body):
        return compile_dsl(HEADER + body, _meta()["effects"])

    def test_saved_plain_draw_is_reused_at_both_use_sites(self):
        """Model A: 21 and 21 expected; the current compiler links 21 and 50."""
        program = self._compile(
            "let d = noise()\n"
            "let noise = d()\n"
            "noise().blendMode(blendTex: d()).write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(_effect_seeds(program)[0], 21)
        producer = _linked_producer(program)
        self.assertEqual(producer["effect_id"], "synth/noise")
        self.assertEqual(producer["params"]["seed"], 21)

    def test_saved_draw_keeps_the_parameters_of_its_declaration(self):
        """Model B: seed 22, noise 58 at octaves 3 expected; links perlin 65."""
        program = self._compile(
            "let c = perlin(octaves: 3)\n"
            "let perlin = noise()\n"
            "noise().blendMode(blendTex: c()).write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(_effect_seeds(program)[0], 22)
        producer = _linked_producer(program)
        # The rebound callee is noise, so the saved call draws noise carrying
        # the octaves its declaration wrote -- not the perlin it named then.
        self.assertEqual(producer["effect_id"], "synth/noise")
        self.assertEqual(producer["params"]["seed"], 58)
        self.assertEqual(producer["params"]["octaves"], 3)

    def test_saved_draw_through_a_rebound_alias_keeps_its_seed(self):
        """Model C: texture seed 21 expected; the current compiler links 50."""
        program = self._compile(
            "let perlin = noise()\n"
            "let noise = perlin()\n"
            "let d = noise\n"
            "noise().blendMode(blendTex: d()).write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(_effect_seeds(program)[0], 21)
        self.assertEqual(_linked_producer(program)["params"]["seed"], 21)

    def test_saved_draw_with_inherited_args_is_reused_at_a_second_site(self):
        # The same saved call supplied twice must keep one draw under the
        # rebound callee: the second `blendTex` reuses the first's arguments
        # and seed instead of drawing a fresh producer there.
        program = self._compile(
            "let c = perlin(octaves: 3)\n"
            "let perlin = noise()\n"
            "noise().blendMode(blendTex: c()).blendMode(blendTex: c()).write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(_effect_seeds(program)[0], 22)
        producers = _linked_producers(program)
        self.assertEqual([step["effect_id"] for step in producers], ["synth/noise"] * 2)
        self.assertEqual([step["params"]["seed"] for step in producers], [58, 58])
        self.assertEqual([step["params"]["octaves"] for step in producers], [3, 3])

    def test_saved_draw_through_a_rebound_alias_is_reused_at_a_second_site(self):
        program = self._compile(
            "let perlin = noise()\n"
            "let noise = perlin()\n"
            "let d = noise\n"
            "noise().blendMode(blendTex: d()).blendMode(blendTex: d()).write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(_effect_seeds(program)[0], 21)
        producers = _linked_producers(program)
        self.assertEqual([step["effect_id"] for step in producers], ["synth/noise"] * 2)
        self.assertEqual([step["params"]["seed"] for step in producers], [21, 21])


def _linked_producers(program):
    """The effect behind every `blendTex` surface, in source order."""
    producers = []

    def walk(steps):
        for step in steps:
            if step.get("effect_id") == "mixer/blendMode":
                surface = step["surfaces"]["blendTex"][1]
                inline = next(c for c in step["inlineChains"] if c["surface"] == surface)
                producers.append(next(s for s in inline["chain"]["steps"] if s.get("kind") == "effect"))
            for inline in step.get("inlineChains") or ():
                walk(inline["chain"]["steps"])

    for chain in program["chains"]:
        walk(chain["steps"])
    return producers


def _linked_producer(program):
    """Follow `blendTex` to the surface it names and return that chain's effect."""
    blend = _blend(program)
    surface = blend["surfaces"]["blendTex"][1]
    inline = next(c for c in blend["inlineChains"] if c["surface"] == surface)
    return next(s for s in inline["chain"]["steps"] if s.get("kind") == "effect")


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
