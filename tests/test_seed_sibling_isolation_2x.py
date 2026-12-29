"""Program `seed N` inheritance and sibling draw keys on the 2.x compiler.

Pinned behaviour observed in this checkout (verified against compile_dsl):

* `seed N` (after `search`) is program-level: every draw element that does not
  spell its own `seed:` inherits a value derived from the program seed and the
  element's draw key. It is indistinguishable from the same `seed:` literal
  (pixels match), and every declared `inheritsSeed` param is filled too
  (`points/life` `matrixSeed`).
* A draw's key is its per-effect occurrence ordinal (`noise_1`, `noise_2`, ...)
  or an explicit `_id:` label. Consequences, all pinned below:
    - appending a sibling never moves an earlier sibling;
    - adding a draw of a *different* effect inside a chain never moves the
      other siblings;
    - inserting a draw of the *same* effect before a later sibling renumbers
      that sibling (and every later one) - the documented ordinal shift. An
      inline argument draw (`blendTex: noise()`) is such a draw and consumes an
      ordinal of its own effect, so it renumbers later siblings too;
    - giving a sibling an `_id:` pins it, so it survives insertions, renames of
      its neighbours and an explicit `seed:` on any other sibling.
* `_seed: K` is the per-element local seed override: it replaces that element's
  inherited draw and re-keys it at the canonical op name, so the same `_seed`
  draws the same seed wherever it appears and changing one sibling's `_seed`
  never moves its neighbours. It is step metadata (S012 validates a whole
  number in 0..4294967295) and never reaches step params, plan keys or
  uniforms.
* `_seed:` is not a parameter of any bundled effect; `_id:` and `_drawOp:` are
  the only `_`-prefixed arguments an effect accepts. On `use()` the validator
  accepts `_seed: K` as part-level seed scope (`validator.js:788-832`) and
  skips other `_`-prefixed kwargs, so this file only asserts that `_seed` is
  never a step param, plan key or uniform - it does not assert a rejection.

Stdlib unittest only; no third-party test runner required.
"""

import copy
import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _canonical_uniforms, _meta, render_dsl

EFFECTS = _meta()["effects"]
SIBLINGS = "noise().write(o0)\nnoise().write(o1)\nnoise().write(o2)"


def _chains(body, seed=7, search="synth, points, render, mixer"):
    directive = "" if seed is None else f"seed {seed}\n"
    return compile_dsl(f"search {search}\n{directive}{body}\nrender(o0)", EFFECTS)["chains"]


def _seeds(body, seed=7):
    return [chain["steps"][0]["params"].get("seed") for chain in _chains(body, seed)]


def _by_surface(body, seed=7):
    """Map each chain's write target to the seed of its first element."""
    return {chain["steps"][-1].get("surface"): chain["steps"][0]["params"].get("seed")
            for chain in _chains(body, seed)}


def _walk(node, acc=None):
    acc = [] if acc is None else acc
    if isinstance(node, dict):
        for key, value in node.items():
            acc.append(key)
            _walk(value, acc)
    elif isinstance(node, list):
        for value in node:
            _walk(value, acc)
    return acc


def _render(body):
    return bytes(render_dsl(f"search synth\nseed 7\n{body}\nrender(o0)",
                            width=8, height=8).to_rgba8())


class ProgramSeedInheritanceTests(unittest.TestCase):
    def test_directive_seed_reaches_every_sibling(self):
        self.assertEqual(_seeds(SIBLINGS), [8, 22, 61])

    def test_directive_seed_is_absent_without_the_directive(self):
        self.assertEqual(_seeds(SIBLINGS, None), [None, None, None])
        for params in (c["steps"][0]["params"] for c in _chains(SIBLINGS, None)):
            self.assertEqual(params, {})

    def test_directive_seed_is_deterministic_per_program_seed(self):
        self.assertEqual(_seeds(SIBLINGS, 0), [88, 82, 60])
        self.assertEqual(_seeds(SIBLINGS, 4294967295), [67, 45, 28])
        self.assertEqual(len(set(_seeds(SIBLINGS))), 3, "siblings must be distinct")

    def test_inherited_seed_matches_the_explicit_literal(self):
        inherited = _chains("noise().write(o0)")[0]["steps"][0]
        explicit = _chains("noise(seed: 8).write(o0)")[0]["steps"][0]
        self.assertEqual(inherited["effect_id"], explicit["effect_id"])
        self.assertEqual(inherited["params"], explicit["params"])
        self.assertNotIn("explicit_params", inherited)
        self.assertEqual(explicit["explicit_params"], ["seed"])
        self.assertIsInstance(inherited["params"]["seed"], int)

    def test_inherited_seed_renders_like_the_explicit_literal(self):
        self.assertEqual(_render("noise().write(o0)"), _render("noise(seed: 8).write(o0)"))
        self.assertEqual(_render("perlin().write(o0)"), _render("perlin(seed: 60).write(o0)"))
        self.assertNotEqual(_render("noise().write(o0)"), _render("perlin().write(o0)"))

    def test_program_seed_reaches_other_effects_in_their_own_ranges(self):
        body = "noise().write(o0)\nperlin().write(o1)\ncurl().write(o2)"
        steps = [chain["steps"][0] for chain in _chains(body)]
        self.assertEqual([(s["effect_id"], s["params"]["seed"]) for s in steps],
                         [("synth/noise", 8), ("synth/perlin", 60), ("synth/curl", 501)])

    def test_inherits_seed_params_are_filled_beside_the_seed_param(self):
        body = "noise().pointsEmit().life().pointsRender().write(o0)"
        steps = _chains(body)[0]["steps"]
        self.assertEqual(steps[0]["params"], {"seed": 8})
        self.assertEqual(steps[1]["params"], {"seed": 93})
        self.assertEqual(steps[2]["params"], {"matrixSeed": 210})
        self.assertEqual(_chains(body, None)[0]["steps"][2]["params"], {})


class SiblingDrawKeyTests(unittest.TestCase):
    def test_appending_a_sibling_does_not_shift_the_others(self):
        base = _by_surface(SIBLINGS)
        grown = _by_surface(SIBLINGS + "\nnoise().write(o4)")
        self.assertEqual(base, {"o0": 8, "o1": 22, "o2": 61})
        self.assertEqual({k: grown[k] for k in base}, base)
        self.assertEqual(grown["o4"], 33)

    def test_a_draw_of_another_effect_inside_a_chain_shifts_nobody(self):
        base = _by_surface(SIBLINGS)
        widened = _by_surface("noise().write(o0)\nnoise().curl().write(o1)\nnoise().write(o2)")
        self.assertEqual(widened, base)
        self.assertEqual(_chains("noise().curl().write(o1)")[0]["steps"][1]["params"]["seed"], 501)

    def test_inserting_a_same_effect_draw_renumbers_the_later_siblings(self):
        # Ordinal keying: occurrence #2 is now the inserted draw, so o1 and o2
        # take the seeds that #3 and #4 hold. This is the documented shift, not
        # an isolation guarantee.
        base = _by_surface(SIBLINGS)
        self.assertEqual(base, {"o0": 8, "o1": 22, "o2": 61})
        inserted = _by_surface("noise().write(o0)\nnoise().write(o4)\nnoise().write(o1)\nnoise().write(o2)")
        self.assertEqual(inserted, {"o0": 8, "o4": 22, "o1": 61, "o2": 33})

    def test_an_inline_argument_draw_consumes_an_ordinal_of_its_effect(self):
        # `blendTex: noise()` is itself a noise draw, so the following siblings
        # renumber; only the chain that owns the argument keeps its seed.
        self.assertEqual(_by_surface(SIBLINGS), {"o0": 8, "o1": 22, "o2": 61})
        self.assertEqual(
            _by_surface("noise().blendMode(blendTex: noise()).write(o0)\nnoise().write(o1)\nnoise().write(o2)"),
            {"o0": 8, "o1": 61, "o2": 33})
        self.assertEqual(
            _by_surface("noise().blendMode(blendTex: noise()).noise().write(o0)\nnoise().write(o1)"),
            {"o0": 8, "o1": 33})


class PinnedSiblingIsolationTests(unittest.TestCase):
    PINNED = 'noise(_id: "a").write(o0)\nnoise(_id: "b").write(o1)\nnoise(_id: "c").write(o2)'

    def test_id_pinned_siblings_keep_their_seeds_across_insertions(self):
        base = _by_surface(self.PINNED)
        self.assertEqual(base, {"o0": 6, "o1": 46, "o2": 88})
        self.assertEqual(_by_surface('noise(_id: "q").write(o4)\n' + self.PINNED),
                         {"o4": 32, "o0": 6, "o1": 46, "o2": 88})
        self.assertEqual(
            _by_surface('noise(_id: "a").write(o0)\nnoise(_id: "q").write(o4)\n'
                        'noise(_id: "b").write(o1)\nnoise(_id: "c").write(o2)'),
            {"o0": 6, "o4": 32, "o1": 46, "o2": 88})
        self.assertEqual(_by_surface(self.PINNED + '\nnoise(_id: "d").write(o4)'),
                         {"o0": 6, "o1": 46, "o2": 88, "o4": 38})

    def test_labelling_one_sibling_leaves_the_unlabelled_ones_on_their_ordinal(self):
        # A sibling without `_id:` keeps drawing under its occurrence ordinal,
        # so labelling a neighbour neither pins nor moves it.
        self.assertEqual(_by_surface('noise(_id: "a").write(o0)\nnoise().write(o1)\nnoise(_id: "c").write(o2)'),
                         {"o0": 6, "o1": 22, "o2": 88})
        self.assertEqual(_by_surface('noise(_id: "a").write(o0)\nnoise(_id: "b").write(o1)\nnoise().write(o2)'),
                         {"o0": 6, "o1": 46, "o2": 61})
        self.assertEqual(_by_surface('noise().write(o0)\nnoise().write(o1)'),
                         {"o0": 8, "o1": 22})

    def test_explicit_seed_on_one_pinned_sibling_leaves_the_others_alone(self):
        self.assertEqual(
            _by_surface('noise(_id: "a").write(o0)\nnoise(_id: "b", seed: 3).write(o1)\n'
                        'noise(_id: "c").write(o2)'),
            {"o0": 6, "o1": 3.0, "o2": 88})

    def test_relabelling_one_sibling_leaves_the_others_alone(self):
        self.assertEqual(
            _by_surface('noise(_id: "a").write(o0)\nnoise(_id: "b2").write(o1)\n'
                        'noise(_id: "c").write(o2)'),
            {"o0": 6, "o1": 26, "o2": 88})

    def test_pinned_sibling_pixels_ignore_its_neighbours(self):
        alone = _render('noise(_id: "c").perlin(seed: 3).write(o0)')
        neighbour = _render('noise(_id: "a").write(o1)\nnoise(_id: "c").perlin(seed: 3).write(o0)')
        two = _render('noise(_id: "a").write(o1)\nnoise(_id: "q").write(o2)\n'
                      'noise(_id: "c").perlin(seed: 3).write(o0)')
        self.assertEqual(alone, neighbour)
        self.assertEqual(alone, two)


class CompileRepeatabilityTests(unittest.TestCase):
    BODY = SIBLINGS + "\nnoise(seed: 3).write(o4)\nnoise().curl().write(o5)"

    def test_two_compiles_of_one_program_are_identical(self):
        self.assertEqual(_chains(self.BODY), _chains(self.BODY))

    def test_compiling_does_not_mutate_effect_metadata(self):
        snapshot = copy.deepcopy(EFFECTS)
        _chains(self.BODY)
        self.assertEqual(EFFECTS, snapshot)

    def test_render_output_is_repeatable(self):
        self.assertEqual(_render(SIBLINGS), _render(SIBLINGS))


class LocalSeedOverrideTests(unittest.TestCase):
    """`_seed: K` is a per-element override, not a shift of its neighbours."""

    def test_local_seed_replaces_only_its_own_element(self):
        self.assertEqual(_seeds(SIBLINGS), [8, 22, 61])
        self.assertEqual(_seeds("noise().write(o0)\nnoise(_seed: 5).write(o1)\nnoise().write(o2)"),
                         [8, 61, 61])
        self.assertEqual(_seeds("noise().write(o0)\nnoise(_seed: 42).write(o1)\nnoise().write(o2)"),
                         [8, 8, 61])

    def test_changing_a_sibling_local_seed_leaves_the_others_alone(self):
        one = _by_surface("noise().write(o0)\nnoise(_seed: 3).write(o1)\nnoise().write(o2)")
        other = _by_surface("noise().write(o0)\nnoise(_seed: 5).write(o1)\nnoise().write(o2)")
        self.assertEqual((one["o0"], one["o2"]), (8, 61))
        self.assertEqual((other["o0"], other["o2"]), (8, 61))
        self.assertEqual((one["o1"], other["o1"]), (93, 61))

    def test_making_a_sibling_local_leaves_the_others_alone(self):
        # Swapping a sibling between inherited and `_seed` (or between two
        # `_seed` values) consumes no draw, so the other siblings keep theirs.
        for middle in ("noise()", "noise(_seed: 5)", "noise(_seed: 42)"):
            with self.subTest(middle=middle):
                body = f"noise().write(o0)\n{middle}.write(o1)\nnoise().write(o2)"
                self.assertEqual((_by_surface(body)["o0"], _by_surface(body)["o2"]), (8, 61))

    def test_local_seed_is_the_only_thing_three_siblings_change(self):
        base = "noise().write(o0)\nnoise(_seed: 5).write(o1)\nnoise().write(o2)\nnoise().write(o3)"
        self.assertEqual(_by_surface(base), {"o0": 8, "o1": 61, "o2": 61, "o3": 33})
        self.assertEqual(_by_surface(base.replace("_seed: 5", "_seed: 42")),
                         {"o0": 8, "o1": 8, "o2": 61, "o3": 33})
        self.assertEqual(_by_surface(base.replace("(_seed: 5)", "()")),
                         {"o0": 8, "o1": 22, "o2": 61, "o3": 33})
        self.assertEqual(_by_surface(base.replace("noise(_seed: 5)", "noise(_seed: 5).curl(seed: 3)")),
                         {"o0": 8, "o1": 61, "o2": 61, "o3": 33})
        self.assertEqual(_by_surface(base + "\nnoise().write(o4)"),
                         {"o0": 8, "o1": 61, "o2": 61, "o3": 33, "o4": 79})

    def test_growing_a_sibling_chain_shifts_only_later_ordinal_draws(self):
        # Pinned as shipped: a `_seed` element is keyed by the canonical op name,
        # so its own draw is stable, but an extra effect in a sibling consumes an
        # occurrence ordinal and therefore moves the draws of chain siblings that
        # have no `_seed`. Isolation is exact for `_seed` elements only.
        base = _seeds("noise().write(o0)\nnoise(_seed: 5).write(o1)\nnoise().write(o2)")
        grown = _seeds("noise().write(o0)\nnoise(_seed: 5).noise(octaves: 2).write(o1)\nnoise().write(o2)")
        self.assertEqual(base, [8, 61, 61])
        self.assertEqual(grown[0], 8)
        self.assertEqual(grown[1], 61)
        self.assertNotEqual(grown[2], base[2])

    def test_same_local_seed_draws_the_same_seed_anywhere(self):
        # The key is the canonical op name, so locality is position-independent.
        self.assertEqual(_seeds("noise(_seed: 3).write(o0)"), [93])
        self.assertEqual(_seeds("noise().write(o0)\nnoise(_seed: 3).write(o1)"), [8, 93])
        self.assertEqual(_seeds("noise(_seed: 3).write(o0)\nnoise(_seed: 3).write(o1)"), [93, 93])
        self.assertEqual(_seeds("noise(_seed: 3).write(o0)"),
                         _seeds("noise().write(o0)\nnoise(_seed: 3).write(o1)")[1:])
        # ... including inside an inline argument chain and beside an `_id:`.
        self.assertEqual(
            _by_surface("noise().blendMode(blendTex: noise(_seed: 3)).write(o0)"), {"o0": 8})
        inline = _chains("noise().blendMode(blendTex: noise(_seed: 3)).write(o0)")[0]
        self.assertEqual(inline["steps"][1]["inlineChains"][0]["chain"]["steps"][0]["params"],
                         {"seed": 93})
        self.assertEqual(_by_surface('noise(_id: "a", _seed: 5).write(o0)'), {"o0": 61})

    def test_local_seed_is_validated_as_a_uint32_whole_number(self):
        self.assertEqual(_seeds("noise(_seed: 4294967295).write(o0)"), [17])
        for bad in ("noise(_seed: 4294967296).write(o0)", "noise(_seed: -1).write(o0)",
                    "noise(_seed: 1.5).write(o0)", 'noise(_seed: "3").write(o0)'):
            with self.subTest(body=bad):
                with self.assertRaises(DslError) as raised:
                    _chains(bad)
                self.assertEqual(raised.exception.code, "S012")

    def test_explicit_seed_param_wins_over_the_local_seed(self):
        self.assertEqual(_seeds("noise(seed: 5, _seed: 3).write(o0)"), [5.0])

    def test_a_repeated_local_seed_takes_the_last_value(self):
        self.assertEqual(_seeds("noise(_seed: 1, _seed: 2).write(o0)"), [28])

    def test_local_seed_without_a_program_seed_is_dropped(self):
        # `_seed` replaces an inherited draw; with no `seed N` directive there
        # is nothing to replace, so the step keeps no seed parameter. The
        # marker is still recorded as provided and never becomes a param.
        step = _chains("noise(_seed: 5).write(o0)", None)[0]["steps"][0]
        self.assertEqual(step["params"], {})
        self.assertEqual(step["explicit_params"], ["_seed"])

    def test_a_local_seed_is_position_independent(self):
        # Keyed at the canonical op name, so a reused binding, a part body and
        # a top-level draw with the same `_seed` all draw the same seed.
        self.assertEqual(_seeds("let n = noise(_seed: 2)\nn().write(o0)\nn().write(o1)"), [28, 28])
        part = 'part p { noise(_seed: 4).write(o0) }\n'
        self.assertEqual(_seeds(part + 'use(p, _id: "a")\nuse(p, _id: "b")'), [79, 79])
        # The unused part declaration is not a chain; only the top-level draw
        # compiles, and it draws under the same canonical key.
        self.assertEqual(_seeds(part + "noise(_seed: 4).write(o1)"), [79])


class UnderscoreSeedTests(unittest.TestCase):
    def test_no_bundled_effect_declares_an_underscore_parameter(self):
        leaked = [(effect_id, name) for effect_id, spec in EFFECTS.items()
                  for name in (spec.get("params") or {}) if name.startswith("_")]
        self.assertEqual(leaked, [])

    def test_use_id_pins_a_part_draw_and_stays_out_of_params(self):
        part = 'part p { noise().write(o0) }'
        self.assertEqual(_seeds(part + '\nuse(p, _id: "u")'), [21])
        self.assertEqual(_seeds(part + '\nuse(p, _id: "u")'), _seeds(part + '\nuse(p, _id: "u")'))

    def test_non_underscore_use_arguments_still_report_the_missing_let(self):
        part = 'part p { noise().write(o0) }'
        with self.assertRaises(DslError) as raised:
            _chains(part + '\nuse(p, zz: 3)')
        self.assertEqual(str(raised.exception).split(": ", 1)[1], "part 'p' has no let 'zz'")

    def test_underscore_lookalikes_never_fold_into_seed(self):
        with self.assertRaises(DslError):
            _chains("noise(_seeds: 3).write(o0)")
        with self.assertRaises(DslError):
            _chains("noise(_skip: 1).write(o0)")
        self.assertEqual(_seeds("noise().write(o0)"), [8])

    def test_skip_marker_is_step_metadata_not_a_seed(self):
        # `_skip: true` drops the step; `_skip: false` keeps it unchanged and
        # neither reaches params.
        dropped = _chains("noise(_skip: true)\nnoise().write(o0)")
        self.assertEqual([len(chain["steps"]) for chain in dropped], [0, 2])
        self.assertEqual(_seeds("noise(_skip: false).write(o0)"), [8])
        self.assertEqual(_chains("noise(_skip: false).write(o0)")[0]["steps"][0]["params"],
                         {"seed": 8})

    def test_no_compiled_key_or_param_starts_with_an_underscore(self):
        body = ('noise(_id: "a").blendMode(blendTex: noise()).noise().write(o0)\n'
                'let p = noise()\np(_id: "k").curl().write(o1)')
        chains = _chains(body)
        self.assertEqual([k for k in _walk(chains) if k.startswith("_")], [])
        self.assertEqual(_by_surface(body), {"o0": 6, "o1": 52})
        for chain in chains:
            for step in chain["steps"]:
                for name in (step.get("params") or {}):
                    self.assertFalse(name.startswith("_"), name)

    def test_a_local_seed_never_appears_in_params_or_plan_keys(self):
        chains = _chains('noise(_id: "a", _seed: 5).blendMode(blendTex: noise(_seed: 3)).write(o0)')
        self.assertEqual([k for k in _walk(chains) if k.startswith("_")], [])
        self.assertEqual(chains[0]["steps"][0]["params"], {"seed": 61})
        self.assertEqual(chains[0]["steps"][0]["state_key"], "id_a@synth.noise")

    def test_no_canonical_uniform_starts_with_an_underscore(self):
        uniforms = _canonical_uniforms(8, 8, 0.0, 7, {})
        self.assertEqual([k for k in uniforms if k.startswith("_")], [])
        self.assertEqual(uniforms["seed"], 7.0)


if __name__ == "__main__":
    unittest.main()
