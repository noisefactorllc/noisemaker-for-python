"""Bare alias, bare texture argument and nested inline texture invariants (2.x).

Complements tests/test_bare_alias.py, tests/test_bare_texture_argument.py and
tests/test_nested_inline_texture.py with combinations those modules leave open:

* a bare effect-name alias (`let a = noise`, `let b = a`, `b()`) forwards to the
  effect and draws the same seed the equivalent direct call draws, including
  when the call is an inline texture argument and when it sits two levels deep;
* an unbound bare surface token stays unset even where the parameter declares a
  non-`none` default (`filter/lighting.heightTex` defaults to `inputTex`), so it
  must not inherit that default's `@current` marker while an omitted argument
  still does -- asserted on a genuinely nested inline chain, not a top-level call;
* nested inline scopes keep one chain per call site down to the innermost
  generator, including an unset bare leaf and an alias used twice in sibling
  arguments of one call.

Real catalog and real rendering; nothing is mocked (stdlib unittest).
"""

from __future__ import annotations

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import render_dsl

HEADER = "search synth, filter, mixer\nseed 7\n"
NOISE = "synth/noise"
SUBDIVIDE = "synth/subdivide"
LIGHTING = "filter/lighting"
COMBINE = "mixer/channelCombine"


def _compile(*statements, header=HEADER):
    source = "\n".join((header.rstrip("\n"), *statements, "render(o0)"))
    return compile_dsl(f"{source}\n", renderer._meta()["effects"])


def _steps(*statements, header=HEADER):
    program = _compile(*statements, header=header)
    return [step for chain in program["chains"] for step in chain["steps"] if step["kind"] == "effect"]


def _node(step):
    """Projection of one effect step: its id, seed, surfaces and inline children."""
    return {
        "effect_id": step["effect_id"],
        "seed": step["params"].get("seed"),
        "surfaces": dict(step["surfaces"]),
        "explicit": list(step.get("explicit_params") or ()),
        "inline": [(child["surface"], _node(child["chain"]["steps"][0])) for child in step.get("inlineChains") or ()],
    }


def _flatten(step):
    """Every effect step below `step`, outer call list first, then inline chains."""
    out = [step]
    for _surface, child in _node(step)["inline"]:
        out.extend(_flatten(_find_step(step, child["effect_id"])))
    return out


def _find_step(parent, effect_id):
    for child in parent.get("inlineChains") or ():
        for step in child["chain"]["steps"]:
            if step.get("kind") == "effect" and step["effect_id"] == effect_id:
                return step
    raise AssertionError(f"no inline {effect_id} under {parent['effect_id']}")


def _only_effect(step_id, *statements):
    matches = [step for step in _steps(*statements) if step["effect_id"] == step_id]
    assert len(matches) == 1, [step["effect_id"] for step in _steps(*statements)]
    return matches[0]


def _inline_effects(step):
    """The effect steps of `step`'s single inline chain, in call order."""
    chains = step.get("inlineChains") or []
    assert len(chains) == 1, f"{step['effect_id']}: expected one inline chain, got {len(chains)}"
    return [child for child in chains[0]["chain"]["steps"] if child.get("kind") == "effect"]


def _descend_chain(step, levels):
    """Follow `levels` single-child inline chains down from `step`."""
    node = _node(step)
    surfaces = []
    for _ in range(levels):
        assert len(node["inline"]) == 1, node
        surface, node = node["inline"][0]
        surfaces.append(surface)
    return surfaces, node


def _render(body, header=HEADER):
    return render_dsl(f"{header}{body}\nrender(o0)\n", width=16, height=16).to_rgba8()


class BareAliasForwardingTest(unittest.TestCase):
    def test_multi_hop_bare_alias_draws_the_let_partial_seed(self):
        # Baseline is the single-let partial call, as in test_bare_alias.py: a
        # chain-level `noise()` opens its own slot and draws a different seed.
        direct = _steps("let d = noise()", "d().write(o0)")
        self.assertEqual([step["effect_id"] for step in direct], [NOISE])
        chained = _steps("let a = noise", "let b = a", "let d = b()", "d().write(o0)")
        self.assertEqual([step["effect_id"] for step in chained], [NOISE])
        self.assertEqual(chained[0]["params"]["seed"], direct[0]["params"]["seed"])
        self.assertEqual(chained[0]["params"]["seed"], 50)

    def test_alias_of_a_captured_partial_keeps_its_explicit_seed(self):
        step = _only_effect(NOISE, "let t = noise(seed: 3)", "let a = t", "a().write(o0)")
        self.assertEqual(step["params"]["seed"], 3)

    def test_alias_of_a_captured_partial_is_not_drawn_without_a_call(self):
        # `let a = t` copies a partial; only `a()` draws, so the seed is the one
        # the captured partial already fixed, not a fresh draw.
        step = _only_effect(NOISE, "let t = noise()", "let a = t", "a().write(o0)")
        self.assertEqual(step["params"]["seed"], 69)

    def test_multi_hop_alias_draws_no_extra_step(self):
        steps = _steps("let a = noise", "let b = a", "let c = b", "c().write(o0)")
        self.assertEqual([step["effect_id"] for step in steps], [NOISE])

    def test_bare_alias_call_matches_a_direct_call_as_an_inline_argument(self):
        # New: the alias must forward inside a texture argument too, where the
        # inline chain draws its own seed. A `noise` that resolved to nothing
        # would leave the argument unset and drop the leaf entirely.
        direct = _only_effect(SUBDIVIDE, f"subdivide(colorTex: {NOISE.split('/')[1]}()).write(o0)")
        aliased = _only_effect(SUBDIVIDE, "let a = noise", "subdivide(colorTex: a()).write(o0)")
        via_hop = _only_effect(SUBDIVIDE, "let a = noise", "let b = a", "subdivide(colorTex: b()).write(o0)")
        for step in (direct, aliased, via_hop):
            surfaces, leaf = _descend_chain(step, 1)
            self.assertEqual(len(set(surfaces)), 1)
            self.assertEqual((leaf["effect_id"], leaf["seed"]), (NOISE, 13.0))
        self.assertNotEqual(13, 69)  # not the partial-binding seed

    def test_multi_hop_alias_inside_a_two_level_inline_argument(self):
        direct = _only_effect(
            SUBDIVIDE, "subdivide(colorTex: subdivide(colorTex: noise())).write(o0)"
        )
        aliased = _only_effect(
            SUBDIVIDE, "let a = noise", "let b = a", "subdivide(colorTex: subdivide(colorTex: b())).write(o0)"
        )
        surfaces, leaf = _descend_chain(aliased, 2)
        self.assertEqual(len(set(surfaces)), 2)
        self.assertEqual((leaf["effect_id"], leaf["seed"]), (NOISE, 48.0))
        self.assertEqual(leaf["seed"], _descend_chain(direct, 2)[1]["seed"])

    def test_bare_alias_still_cannot_be_a_surface_argument(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = noise", "subdivide(colorTex: a).write(o0)")
        self.assertIn('Parameter "colorTex" must be a surface reference', str(caught.exception))

    def test_multiple_hop_alias_cycle_reports_s001(self):
        with self.assertRaises(DslError) as caught:
            _compile("let a = noise", "let b = a", "let noise = b", "noise().write(o0)")
        self.assertEqual(caught.exception.code, "S001")
        self.assertIn("Automation cycle detected: noise -> b -> noise", str(caught.exception))


class BareTextureArgumentDefaultTest(unittest.TestCase):
    def test_bare_token_does_not_inherit_an_input_tex_default(self):
        spec = renderer._meta()["effects"][LIGHTING]["params"]["heightTex"]
        self.assertEqual(spec["type"], "surface")
        self.assertEqual(spec["default"], "inputTex")
        bare = _only_effect(LIGHTING, "noise().lighting(heightTex: zz).write(o0)")
        self.assertNotIn("heightTex", bare["surfaces"])
        self.assertEqual(list(bare["explicit_params"]), ["heightTex"])

    def test_omitted_argument_still_gets_the_input_tex_default(self):
        omitted = _only_effect(LIGHTING, "noise().lighting().write(o0)")
        self.assertEqual(dict(omitted["surfaces"]), {"heightTex": "@current"})

    def test_explicit_input_tex_still_lowers_to_current(self):
        explicit = _only_effect(LIGHTING, "noise().lighting(heightTex: inputTex).write(o0)")
        self.assertEqual(dict(explicit["surfaces"]), {"heightTex": "@current"})

    def test_bare_token_renders_like_none_not_like_the_default(self):
        bare = _render("noise().lighting(heightTex: zz).write(o0)")
        none = _render("noise().lighting(heightTex: none).write(o0)")
        default = _render("noise().lighting(heightTex: inputTex).write(o0)")
        self.assertEqual(len(bare), 16 * 16 * 4)
        self.assertEqual(bare, none)
        self.assertNotEqual(bare, default)

    def test_bare_token_in_a_nested_inline_leaf_stays_unset(self):
        # The lighting call sits inside subdivide's inline chain, one level below
        # the chain that owns the texture argument. The bare token is still left
        # unset there, while the same call with the argument omitted picks up
        # the @current default -- the two must not be conflated at either depth.
        bare = _only_effect(SUBDIVIDE, "subdivide(colorTex: noise().lighting(heightTex: zz)).write(o0)")
        self.assertEqual(dict(bare["surfaces"]), {"colorTex": ("surface", "inline:0")})
        levelled = _inline_effects(bare)
        self.assertEqual([child["effect_id"] for child in levelled], [NOISE, LIGHTING])
        self.assertEqual(dict(levelled[1]["surfaces"]), {})
        self.assertEqual(list(levelled[1]["explicit_params"]), ["heightTex"])

        omitted = _inline_effects(_only_effect(SUBDIVIDE, "subdivide(colorTex: noise().lighting()).write(o0)"))
        self.assertEqual(dict(omitted[1]["surfaces"]), {"heightTex": "@current"})
        self.assertEqual(list(omitted[1].get("explicit_params") or ()), [])


class NestedInlineTextureScopeTest(unittest.TestCase):
    def test_three_levels_resolve_inward_to_the_inline_leaf(self):
        outer = _only_effect(
            SUBDIVIDE,
            "subdivide(colorTex: subdivide(colorTex: subdivide(colorTex: noise(seed: 5)))).write(o0)",
        )
        surfaces, leaf = _descend_chain(outer, 3)
        # Three nesting levels own three distinct inline scopes; the innermost
        # chain holds the generator, which is not itself a wrapper.
        self.assertEqual(len(surfaces), 3)
        self.assertEqual(len(set(surfaces)), 3)
        self.assertEqual((leaf["effect_id"], leaf["seed"]), (NOISE, 5.0))
        self.assertEqual(leaf["surfaces"], {})
        self.assertEqual(leaf["inline"], [])

    def test_deepest_bare_token_keeps_its_scope_but_binds_nothing(self):
        # New: the bare token at the deepest level leaves that subdivide's
        # colorTex unset, yet the level still owns its own inline chain.
        outer = _only_effect(
            SUBDIVIDE, "subdivide(colorTex: subdivide(colorTex: subdivide(colorTex: zz))).write(o0)"
        )
        surfaces, deepest = _descend_chain(outer, 2)
        self.assertEqual(len(surfaces), 2)
        self.assertEqual(len(set(surfaces)), 2)
        self.assertEqual(deepest["effect_id"], SUBDIVIDE)
        self.assertEqual(deepest["surfaces"], {})
        self.assertEqual(deepest["explicit"], ["colorTex"])
        self.assertEqual(deepest["inline"], [])

    def test_unset_bare_leaf_keeps_its_scope_without_a_surface(self):
        outer = _only_effect(SUBDIVIDE, "subdivide(colorTex: subdivide(colorTex: zz)).write(o0)")
        surfaces, inner = _descend_chain(outer, 1)
        self.assertEqual(len(set(surfaces)), 1)
        self.assertEqual(inner["effect_id"], SUBDIVIDE)
        self.assertEqual(inner["surfaces"], {})
        self.assertEqual(inner["inline"], [])

    def test_alias_used_twice_gets_one_chain_per_call_site(self):
        step = _only_effect(
            COMBINE, "let a = noise(seed: 3)", "channelCombine(rTex: a, gTex: a).write(o0)"
        )
        tree = _node(step)
        self.assertEqual(sorted(tree["surfaces"]), ["gTex", "rTex"])
        self.assertEqual(len(tree["inline"]), 2)
        surfaces = [surface for surface, _child in tree["inline"]]
        self.assertEqual(len(set(surfaces)), 2)
        for _surface, child in tree["inline"]:
            self.assertEqual((child["effect_id"], child["seed"]), (NOISE, 3.0))
            self.assertEqual(child["inline"], [])

    def test_nested_alias_partial_scopes_do_not_merge(self):
        outer = _only_effect(
            SUBDIVIDE,
            "let a = subdivide(colorTex: noise(seed: 3))",
            "subdivide(colorTex: a).write(o0)",
        )
        tree = _node(outer)
        self.assertEqual(len(tree["inline"]), 1)
        inner_surface, level1 = tree["inline"][0]
        self.assertEqual(level1["effect_id"], SUBDIVIDE)
        self.assertEqual(len(level1["inline"]), 1)
        inner_scope_surface, leaf = level1["inline"][0]
        # The outer chain's marker names the middle chain's scope, and the middle
        # chain's own marker names a different scope for the noise leaf.
        self.assertEqual(tree["surfaces"]["colorTex"], ("surface", inner_surface))
        self.assertEqual(level1["surfaces"]["colorTex"], ("surface", inner_scope_surface))
        self.assertNotEqual(inner_surface, inner_scope_surface)
        self.assertEqual((leaf["effect_id"], leaf["seed"]), (NOISE, 3.0))


if __name__ == "__main__":
    unittest.main()
