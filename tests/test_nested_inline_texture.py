"""Nested texture partials resolve inward to the innermost generator call.

A texture argument such as `subdivide(colorTex: subdivide(colorTex: noise()))`
is not a re-entry into its own chain: each call site owns a separate inline
chain, and the innermost call supplies the generator. The same holds when one
captured partial is used again in a sibling texture argument -- every argument
gets its own chain starting at that partial.

Effects come from the real catalog (`_meta()['effects']`), as in
tests/test_recursive_argument.py; nothing is mocked.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import _meta

SUBDIVIDE = "synth/subdivide"
NOISE = "synth/noise"


def _effects():
    return _meta()["effects"]


def _compile(*statements, search="synth, filter", seed=7):
    source = "\n".join((f"search {search}", f"seed {seed}", *statements, "render(o0)"))
    return compile_dsl(source, _effects())


def _steps(program):
    return [step for chain in program["chains"] for step in chain["steps"]]


def _effect_steps(steps):
    return [step for step in steps if step.get("kind") == "effect"]


def _top_effects(program):
    return _effect_steps(_steps(program))


def _inline_steps(step):
    """The effect steps of the one inline chain attached to `step`."""
    chains = step.get("inlineChains") or []
    assert len(chains) == 1, f"{step.get('effect_id')}: expected one inline chain, got {len(chains)}"
    steps = chains[0]["chain"]["steps"]
    effects = _effect_steps(steps)
    assert len(effects) == len(steps), "inline chain holds non-effect steps"
    return effects


def _descend(step, levels):
    """Follow `levels` inline chains down from `step`, one effect per level."""
    current = step
    for _ in range(levels):
        effects = _inline_steps(current)
        assert len(effects) == 1, (
            f"expected one effect per inline level, got {[e['effect_id'] for e in effects]}"
        )
        current = effects[0]
    return current


def _all_effects(steps):
    for step in _effect_steps(steps):
        yield step
        for chain in step.get("inlineChains") or []:
            yield from _all_effects(chain["chain"]["steps"])


class NestedInlineTextureTest(unittest.TestCase):
    def test_three_level_subdivide_resolves_to_the_inner_noise(self):
        program = _compile(
            "subdivide(colorTex: subdivide(colorTex: subdivide(colorTex: noise()))).write(o0)"
        )
        effects = _top_effects(program)
        self.assertEqual([step["effect_id"] for step in effects], [SUBDIVIDE])

        inner_one = _descend(effects[0], 1)
        inner_two = _descend(effects[0], 2)
        innermost = _descend(effects[0], 3)
        self.assertEqual(inner_one["effect_id"], SUBDIVIDE)
        self.assertEqual(inner_two["effect_id"], SUBDIVIDE)
        self.assertEqual(innermost["effect_id"], NOISE)

        # Outer call list first: each level owns a distinct inline surface.
        surfaces = [
            effects[0]["surfaces"]["colorTex"],
            inner_one["surfaces"]["colorTex"],
            inner_two["surfaces"]["colorTex"],
        ]
        self.assertEqual(len({surface[1] for surface in surfaces}), 3)
        self.assertIsNone(innermost.get("inlineChains"))

        # The noise generator appears exactly once across the whole plan.
        self.assertEqual(
            [step["effect_id"] for step in _all_effects(_steps(program))],
            [SUBDIVIDE, SUBDIVIDE, SUBDIVIDE, NOISE],
        )

    def test_nested_partial_inside_a_call_reaches_the_inner_noise(self):
        program = _compile(
            "let t = noise(seed: 3)",
            "subdivide(colorTex: subdivide(colorTex: subdivide(colorTex: t))).write(o0)",
        )
        effects = _top_effects(program)
        self.assertEqual(len(effects), 1)
        innermost = _descend(effects[0], 3)
        self.assertEqual(innermost["effect_id"], NOISE)
        self.assertAlmostEqual(innermost["params"]["seed"], 3.0)

    def test_a_let_bound_nested_partial_compiles_and_keeps_its_depth(self):
        # The same nesting declared once in a let is not a self-cycle either:
        # the let is expanded where it is called, not where it is declared.
        program = _compile(
            "let t = subdivide(colorTex: subdivide(colorTex: noise(seed: 3)))",
            "t().write(o0)",
        )
        effects = _top_effects(program)
        self.assertEqual([step["effect_id"] for step in effects], [SUBDIVIDE])
        innermost = _descend(effects[0], 2)
        self.assertEqual(innermost["effect_id"], NOISE)
        self.assertAlmostEqual(innermost["params"]["seed"], 3.0)

    def test_repeated_captured_partial_in_sibling_texture_arguments_resolves(self):
        program = _compile(
            "let t = noise(seed: 3)",
            "channelCombine(rTex: subdivide(colorTex: t), gTex: subdivide(colorTex: t), "
            "bTex: subdivide(colorTex: t)).write(o0)",
            search="synth, filter, mixer",
        )
        effects = _top_effects(program)
        self.assertEqual([step["effect_id"] for step in effects], ["mixer/channelCombine"])
        combine = effects[0]
        surfaces = [combine["surfaces"][name] for name in ("rTex", "gTex", "bTex")]
        self.assertEqual(len({surface[1] for surface in surfaces}), 3)
        self.assertEqual(len(combine["inlineChains"]), 3)
        for surface in surfaces:
            entry = [c for c in combine["inlineChains"] if c["surface"] == surface[1]]
            self.assertEqual(len(entry), 1)
            wrapper = _effect_steps(entry[0]["chain"]["steps"])
            self.assertEqual([step["effect_id"] for step in wrapper], [SUBDIVIDE])
            leaf = _descend(wrapper[0], 1)
            self.assertEqual(leaf["effect_id"], NOISE)
            self.assertAlmostEqual(leaf["params"]["seed"], 3.0)

    def test_mixed_depths_in_sibling_texture_arguments_keep_their_own_inner_noise(self):
        program = _compile(
            "let t = noise(seed: 3)",
            "channelCombine(rTex: t, gTex: subdivide(colorTex: t), "
            "bTex: subdivide(colorTex: subdivide(colorTex: t))).write(o0)",
            search="synth, filter, mixer",
        )
        combine = _top_effects(program)[0]
        by_surface = {c["surface"]: c for c in combine["inlineChains"]}
        # One chain per texture argument, even where `t` is used again: the bare
        # rTex copy, the shallow gTex wrapper and the two-level bTex nesting.
        self.assertEqual(
            set(by_surface),
            {combine["surfaces"][name][1] for name in ("rTex", "gTex", "bTex")},
        )

        shallow_surface = combine["surfaces"]["gTex"][1]
        deep_surface = combine["surfaces"]["bTex"][1]
        self.assertNotEqual(shallow_surface, deep_surface)

        shallow = _effect_steps(by_surface[shallow_surface]["chain"]["steps"])
        deep = _effect_steps(by_surface[deep_surface]["chain"]["steps"])
        self.assertEqual([step["effect_id"] for step in shallow], [SUBDIVIDE])
        self.assertEqual([step["effect_id"] for step in deep], [SUBDIVIDE])

        shallow_leaf = _descend(shallow[0], 1)
        deep_leaf = _descend(deep[0], 2)
        self.assertEqual(shallow_leaf["effect_id"], NOISE)
        self.assertEqual(deep_leaf["effect_id"], NOISE)
        self.assertAlmostEqual(shallow_leaf["params"]["seed"], 3.0)
        self.assertAlmostEqual(deep_leaf["params"]["seed"], 3.0)

    def test_repeated_nested_partial_keeps_per_level_params_and_own_chain(self):
        # A partial whose own argument is itself a two-level wrapper, used in
        # two sibling texture arguments: each argument gets a separate chain,
        # and each call site keeps its own `mode` rather than inheriting the
        # level above it.
        program = _compile(
            "let t = noise(seed: 3)",
            "channelCombine(rTex: subdivide(colorTex: subdivide(colorTex: t), mode: 2), "
            "gTex: subdivide(colorTex: subdivide(colorTex: t), mode: 4)).write(o0)",
            search="synth, filter, mixer",
        )
        combine = _top_effects(program)[0]
        self.assertEqual(len(combine["inlineChains"]), 2)
        modes = []
        for chain in combine["inlineChains"]:
            wrapper = _effect_steps(chain["chain"]["steps"])
            self.assertEqual([step["effect_id"] for step in wrapper], [SUBDIVIDE])
            mid = _descend(wrapper[0], 1)
            self.assertEqual(mid["effect_id"], SUBDIVIDE)
            leaf = _descend(wrapper[0], 2)
            self.assertEqual(leaf["effect_id"], NOISE)
            self.assertAlmostEqual(leaf["params"]["seed"], 3.0)
            modes.append(wrapper[0]["params"]["mode"])
        # Each sibling call site keeps the mode it was written with; the mid
        # level was declared without one and falls back to its own default
        # rather than inheriting the wrapper's.
        self.assertEqual(modes, [2.0, 4.0])

    def test_four_levels_keep_one_effect_per_level_and_distinct_surfaces(self):
        # The depth-3 case holds one level deeper: no level duplicates the
        # generator it wraps, and every level owns its own inline surface.
        program = _compile(
            "subdivide(colorTex: subdivide(colorTex: subdivide(colorTex: "
            "subdivide(colorTex: noise(seed: 5))))).write(o0)"
        )
        outer = _top_effects(program)
        self.assertEqual([step["effect_id"] for step in outer], [SUBDIVIDE])
        chain = [outer[0]] + [_descend(outer[0], level) for level in (1, 2, 3, 4)]
        self.assertEqual([step["effect_id"] for step in chain], [SUBDIVIDE] * 4 + [NOISE])
        surfaces = [step["surfaces"]["colorTex"][1] for step in chain[:4]]
        self.assertEqual(len(set(surfaces)), 4)
        self.assertAlmostEqual(chain[4]["params"]["seed"], 5.0)
        self.assertEqual(
            [step["effect_id"] for step in _all_effects(_steps(program))],
            [SUBDIVIDE] * 4 + [NOISE],
        )

    def test_deep_nesting_keeps_one_inline_surface_per_level(self):
        # Depth is not capped: twelve wrappers still yield twelve wrappers and
        # one leaf, all on distinct surfaces, with the leaf seed untruncated.
        for levels in (6, 12):
            with self.subTest(levels=levels):
                program = _compile("subdivide(colorTex: " * levels + "noise(seed: 5)" + ")" * levels + ".write(o0)")
                effects = list(_all_effects(_steps(program)))
                self.assertEqual(
                    [step["effect_id"] for step in effects], [SUBDIVIDE] * levels + [NOISE]
                )
                surfaces = [
                    step["surfaces"]["colorTex"][1] for step in effects if step["surfaces"]
                ]
                self.assertEqual(len(surfaces), levels)
                self.assertEqual(len(set(surfaces)), levels)
                self.assertAlmostEqual(effects[-1]["params"]["seed"], 5.0)

    def test_same_let_at_two_levels_of_one_argument_keeps_two_chains(self):
        program = _compile(
            "let t = noise(seed: 3)",
            "subdivide(colorTex: subdivide(colorTex: t)).write(o0)",
        )
        outer = _top_effects(program)[0]
        middle = _descend(outer, 1)
        leaf = _descend(outer, 2)
        self.assertEqual((middle["effect_id"], leaf["effect_id"]), (SUBDIVIDE, NOISE))
        self.assertAlmostEqual(leaf["params"]["seed"], 3.0)
        # The bare `t` and the wrapping subdivide never share an inline surface.
        self.assertNotEqual(
            outer["surfaces"]["colorTex"][1], middle["surfaces"]["colorTex"][1]
        )

    def test_every_inline_surface_marker_resolves_exactly_once(self):
        # A plan's surface markers are a contract: a texture argument may only
        # name a surface some inline chain declares, and no chain may reuse
        # another chain's name. Broken sharing (one chain object entered twice,
        # or a sibling chain grafted in) shows up here before it shows up in a
        # rendered frame.
        programs = (
            "subdivide(colorTex: subdivide(colorTex: subdivide(colorTex: noise(seed: 5)))).write(o0)",
            "let t = noise(seed: 3)",
            "channelCombine(rTex: subdivide(colorTex: subdivide(colorTex: t), mode: 2), "
            "gTex: subdivide(colorTex: subdivide(colorTex: t), mode: 4)).write(o0)",
        )
        for statements in (programs[:1], programs[1:]):
            with self.subTest(statements=statements[0]):
                program = _compile(*statements, search="synth, filter, mixer")
                references, declared = [], []

                def visit(steps):
                    for step in _effect_steps(steps):
                        for value in step["surfaces"].values():
                            if isinstance(value, tuple) and value[0] == "surface":
                                references.append(value[1])
                        for bundle in step.get("inlineChains") or ():
                            declared.append(bundle["surface"])
                            visit(bundle["chain"]["steps"])

                for chain in program["chains"]:
                    visit(chain["steps"])
                self.assertGreaterEqual(len(declared), 2)
                self.assertEqual(sorted(set(references) - set(declared)), [])
                self.assertEqual(len(declared), len(set(declared)))

    def test_repeated_partial_in_sibling_blend_texture_arguments_resolves(self):
        program = _compile(
            "let t = noise(seed: 3)",
            "noise().blendMode(blendTex: subdivide(colorTex: t))"
            ".blendMode(blendTex: subdivide(colorTex: subdivide(colorTex: t))).write(o0)",
            search="synth, filter, mixer",
        )
        blends = [step for step in _top_effects(program) if step["effect_id"] == "mixer/blendMode"]
        self.assertEqual(len(blends), 2)
        first = _descend(blends[0], 2)
        second = _descend(blends[1], 3)
        self.assertEqual(first["effect_id"], NOISE)
        self.assertEqual(second["effect_id"], NOISE)
        self.assertAlmostEqual(first["params"]["seed"], 3.0)
        self.assertAlmostEqual(second["params"]["seed"], 3.0)


if __name__ == "__main__":
    unittest.main()
