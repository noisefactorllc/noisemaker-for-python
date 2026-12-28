"""`_skip: true` omits an inline starter and keeps the live input.

Python 2.x only: the marker is step metadata, so a step carrying `_skip: true`
lowers exactly as if that call were typed out of the chain, and the following
calls keep the input the chain already had. `_skip: false` is consumed and the
authored step stays.

Compares the real compiler's plan against the omitted form and inspects the
step boundary with `_effect_step_inputs` on a synthetic bundle -- no kernels.
"""

import faulthandler
import unittest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _effect_step_inputs, _meta
from noisemaker_cpu.surface import Surface

SEARCH = "search synth, synth3d, mixer, render\n"
SEEDED = SEARCH + "seed 7\n"
SKIPPED_VOLUME = SEARCH + "noise().noise3d(volumeSize: x16, _skip: true).write(o0)\nrender(o0)\n"
OMITTED_VOLUME = SEARCH + "noise().write(o0)\nrender(o0)\n"
SKIPPED_VOLUME_BLEND = (
    SEARCH + "noise().noise3d(volumeSize: x16, _skip: true).blendMode(blendTex: noise()).write(o0)\nrender(o0)\n"
)
OMITTED_VOLUME_BLEND = SEARCH + "noise().blendMode(blendTex: noise()).write(o0)\nrender(o0)\n"
SKIPPED_SOLID = SEARCH + "noise3d(volumeSize: x16).solid(_skip: true).render3d().write(o0)\nrender(o0)\n"
OMITTED_SOLID = SEARCH + "noise3d(volumeSize: x16).render3d().write(o0)\nrender(o0)\n"
FALSE_VOLUME = SEARCH + "noise().noise3d(volumeSize: x16, _skip: false).write(o0)\nrender(o0)\n"
FALSE_SOLID = SEARCH + "noise3d(volumeSize: x16).solid(color: #00ff00, _skip: false).write(o0)\nrender(o0)\n"
LIVE_SOLID = SEARCH + "noise3d(volumeSize: x16).solid(color: #00ff00).write(o0)\nrender(o0)\n"
LIVE_VOLUME = SEARCH + "noise().noise3d(volumeSize: x16).write(o0)\nrender(o0)\n"
# The 2D-only forms: a skipped starter must leave the live 2D input alone, and
# a call after it must keep its place, while the unmarked and false-marked
# forms still replace that input.
FILTERED = "search synth, filter, render\n"
SKIPPED_2D = SEARCH + "noise().solid(_skip: true).write(o0)\nrender(o0)\n"
OMITTED_2D = SEARCH + "noise().write(o0)\nrender(o0)\n"
SKIPPED_FILTER = FILTERED + "noise().solid(_skip: true).invert().write(o0)\nrender(o0)\n"
OMITTED_FILTER = FILTERED + "noise().invert().write(o0)\nrender(o0)\n"
FALSE_2D = SEARCH + "noise().solid(_skip: false).write(o0)\nrender(o0)\n"
LIVE_2D = SEARCH + "noise().solid().write(o0)\nrender(o0)\n"
# A skipped step that carries an argument chain, with a draw after it: the
# skipped compile must leave the following chain's seed draws untouched, so
# these are the real-output pairs the review asked for.
SKIPPED_DRAW = SEEDED + "noise().subdivide(colorTex: noise(), _skip: true).write(o0)\nnoise().write(o1)\n"
OMITTED_DRAW = SEEDED + "noise().write(o0)\nnoise().write(o1)\n"
LIVE_DRAW = SEEDED + "noise().subdivide(colorTex: noise()).write(o0)\nnoise().write(o1)\n"


def _bundle(width=16):
    return {
        "image": Surface(8, 8),
        "volume": Surface(width, width**2),
        "geometry": Surface(width, width**2),
        "volumeSize": width,
    }


class SkippedInlineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A skipped call used to expand its argument chain and could loop; keep
        # a watchdog armed for the whole class so a recurrence prints the live
        # stack (every thread, not just the main one) instead of only hitting
        # the harness timeout with no frames to read.
        faulthandler.dump_traceback_later(30, repeat=False, exit=False)
        cls.effects = _meta()["effects"]

    @classmethod
    def tearDownClass(cls):
        faulthandler.cancel_dump_traceback_later()

    def steps(self, program):
        return compile_dsl(program, self.effects)["chains"][0]["steps"]

    def plan(self, program):
        return [
            (s["kind"], s.get("effect_id"), tuple(sorted((s.get("params") or {}).keys())))
            for s in self.steps(program)
        ]

    def full(self, program):
        """Every chain's steps with values, not just names.

        A skipped step that still compiled its argument chains burns draw
        occurrences here (param values drift, downstream seeds shift) even
        though the step itself is later dropped; comparing values catches it.
        """
        chains = compile_dsl(program, self.effects)["chains"]
        return [[(s["kind"], s.get("effect_id"), s.get("params"), s.get("surfaces")) for s in c["steps"]] for c in chains]

    def seeds(self, program):
        return [s[2].get("seed") for c in self.full(program) for s in c if s[1]]

    def assert_omitted(self, skipped, omitted):
        self.assertEqual(self.plan(skipped), self.plan(omitted))
        self.assertEqual(self.full(skipped), self.full(omitted))
        for step in self.steps(skipped):
            self.assertNotIn("_skip", step)
            self.assertNotIn("_skip", step.get("params") or {})

    def inputs(self, step, bundle):
        return _effect_step_inputs(step, bundle, {}, None, effect=self.effects[step["effect_id"]])

    def test_skipped_inline_volume_generator_compiles_as_omitted(self):
        self.assert_omitted(SKIPPED_VOLUME, OMITTED_VOLUME)
        self.assertEqual([s.get("effect_id") for s in self.steps(SKIPPED_VOLUME)], ["synth/noise", None])
        # Control: the same chain without the marker really does open a volume
        # segment, so the omission above is the marker's doing.
        live = self.steps(LIVE_VOLUME)
        self.assertEqual([s.get("effect_id") for s in live], ["synth/noise", "synth3d/noise3d", None])
        self.assertIs(live[1].get("inline_starter"), True)

    def test_skipped_inline_volume_generator_blend_compiles_as_omitted(self):
        self.assert_omitted(SKIPPED_VOLUME_BLEND, OMITTED_VOLUME_BLEND)
        self.assertEqual(
            [s.get("effect_id") for s in self.steps(SKIPPED_VOLUME_BLEND)],
            ["synth/noise", "mixer/blendMode", None],
        )

    def test_skipped_inline_starter_preserves_live_input_for_render(self):
        # `solid` here is a pure 2D starter: skipping it must leave the live
        # input for `render(o0)`, and the plan must equal the omitted form.
        self.assert_omitted(SKIPPED_2D, OMITTED_2D)
        skipped = self.steps(SKIPPED_2D)
        omitted = self.steps(OMITTED_2D)
        self.assertEqual([s.get("effect_id") for s in skipped], ["synth/noise", None])
        self.assertEqual(
            compile_dsl(SKIPPED_2D, self.effects)["render_surface"],
            compile_dsl(OMITTED_2D, self.effects)["render_surface"],
        )
        for step in skipped:
            self.assertNotIn("_skip", step)
            self.assertNotIn("_skip", step.get("params") or {})
        # Control: unmarked and false-marked `solid` are authored starters that
        # replace the input, so both keep the step and are not the omitted plan.
        for program in (LIVE_2D, FALSE_2D):
            live = self.steps(program)
            self.assertEqual([s.get("effect_id") for s in live], ["synth/noise", "synth/solid", None])
            self.assertIs(live[1].get("inline_starter"), True)
            self.assertNotIn("_skip", live[1].get("params") or {})
            self.assertNotEqual(live, omitted)

    def test_skipped_step_leaves_later_calls_in_place(self):
        self.assert_omitted(SKIPPED_FILTER, OMITTED_FILTER)
        self.assertEqual(
            [s.get("effect_id") for s in self.steps(SKIPPED_FILTER)],
            ["synth/noise", "filter/invert", None],
        )

    def test_skipped_inline_solid_compiles_as_omitted(self):
        self.assert_omitted(SKIPPED_SOLID, OMITTED_SOLID)
        self.assertEqual(
            [s.get("effect_id") for s in self.steps(SKIPPED_SOLID)],
            ["synth3d/noise3d", "render/render3d", None],
        )

    def test_skipped_draw_preserves_downstream_seed_draws(self):
        # The skipped step's own argument chain must not consume draws: the
        # following chain's seed (and every param value) has to match the
        # call typed out of the chain, not the live one.
        self.assert_omitted(SKIPPED_DRAW, OMITTED_DRAW)
        self.assertEqual(self.seeds(SKIPPED_DRAW), [8, 22])
        self.assertEqual(self.seeds(OMITTED_DRAW), [8, 22])
        # Control: with the marker absent the argument chain really does draw,
        # so the equal seeds above are the omission's doing.
        self.assertEqual(self.seeds(LIVE_DRAW), [8, 4, 61])

    def test_fully_skipped_argument_chain_supplies_no_value(self):
        # `noise(_skip: true)` used as a whole argument lowers to nothing: the
        # parameter is not bound to an empty inline surface (which would fail
        # at render as "has not been written"), exactly as when the argument is
        # not typed at all.
        skipped = SEEDED + "noise().blendMode(blendTex: noise(_skip: true), mode: add).write(o0)\n"
        omitted = SEEDED + "noise().blendMode(mode: add).write(o0)\n"
        self.assert_omitted(skipped, omitted)
        self.assertEqual(self.seeds(skipped), self.seeds(omitted))
        self.assertEqual(self.seeds(skipped), [8, None])
        self.assertNotIn("blendTex", self.steps(skipped)[1].get("surfaces") or {})
        # Control: a live inline argument still binds its inline surface.
        live = SEEDED + "noise().blendMode(blendTex: noise(), mode: add).write(o0)\n"
        self.assertIn("blendTex", self.steps(live)[1].get("surfaces") or {})

    def test_skipped_inner_starter_keeps_the_outer_argument_chain(self):
        skipped = SEEDED + "noise().blendMode(blendTex: noise().subdivide(_skip: true), mode: add).write(o0)\n"
        omitted = SEEDED + "noise().blendMode(blendTex: noise(), mode: add).write(o0)\n"
        self.assert_omitted(skipped, omitted)
        self.assertEqual(self.seeds(skipped), self.seeds(omitted))

    def test_skipped_call_still_validates_its_parameter_names(self):
        # Omission is not a licence to misspell an argument: a skipped call is
        # checked against the effect's parameters exactly as a live one is.
        with self.assertRaises(DslError) as caught:
            compile_dsl(SEEDED + "noise().subdivide(colourTex: noise(), _skip: true).write(o0)\n", self.effects)
        self.assertIn('Unknown parameter "colourTex"', str(caught.exception))

    def test_skipped_starter_leaves_live_input_for_the_next_step(self):
        bundle = _bundle()
        skipped = self.steps(SKIPPED_SOLID)[1]
        omitted = self.steps(OMITTED_SOLID)[1]
        self.assertEqual(skipped["effect_id"], "render/render3d")
        for step in (skipped, omitted):
            got = self.inputs(step, bundle)
            self.assertIs(got["inputTex"], bundle["image"])
            self.assertIs(got["inputTex3d"], bundle["volume"])
            self.assertIs(got["inputGeo"], bundle["geometry"])
        self.assertIsNot(skipped.get("inline_starter"), True)

    def test_unskipped_starter_still_releases_the_upstream_volume(self):
        bundle = _bundle()
        step = self.steps(LIVE_SOLID)[1]
        self.assertEqual(step["effect_id"], "synth/solid")
        self.assertIs(step.get("inline_starter"), True)
        got = self.inputs(step, bundle)
        self.assertNotIn("inputTex3d", got)
        self.assertNotIn("inputGeo", got)

    def test_false_volume_generator_marker_still_opens_the_segment(self):
        # A false marker is consumed, not honoured: the volume generator is
        # still an inline starter, so the volume segment is opened exactly as
        # the unmarked call opens it.
        self.assertEqual(self.plan(FALSE_VOLUME), self.plan(LIVE_VOLUME))
        steps = self.steps(FALSE_VOLUME)
        self.assertEqual(
            [s.get("effect_id") for s in steps],
            ["synth/noise", "synth3d/noise3d", None],
        )
        self.assertIs(steps[1].get("inline_starter"), True)
        self.assertEqual(steps[1]["params"].get("volumeSize"), "x16")
        for step in steps:
            self.assertNotIn("_skip", step)
            self.assertNotIn("_skip", step.get("params") or {})

    def test_false_marker_keeps_the_authored_step(self):
        self.assertEqual(self.plan(FALSE_SOLID), self.plan(LIVE_SOLID))
        # `solid` with a false marker is still the authored inline starter, so
        # this chain keeps the live step list; `render3d` is never inserted.
        self.assertEqual(
            [s.get("effect_id") for s in self.steps(FALSE_SOLID)],
            ["synth3d/noise3d", "synth/solid", None],
        )
        self.assertEqual(
            [s.get("effect_id") for s in self.steps(LIVE_SOLID)],
            ["synth3d/noise3d", "synth/solid", None],
        )
        for step in self.steps(FALSE_SOLID):
            self.assertNotIn("_skip", step.get("params") or {})
        solid = self.steps(FALSE_SOLID)[1]
        self.assertEqual(solid["params"].get("color"), [0.0, 1.0, 0.0])
        self.assertIs(solid.get("inline_starter"), True)


if __name__ == "__main__":
    unittest.main()
