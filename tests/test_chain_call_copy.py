"""A copied capture keeps its chain when the callee name is rebound later.

`let c = a()` stores the call `a`. A later `let a = ...` rebinds that name, so
copying `c` afterwards must re-declare the held call under the destination name
instead of dropping the captured chain.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

PROGRAM = """search synth
seed 7
let a = noise().noise()
let c = a()
let a = noise()
let d = c
d().write(o0)
render(o0)
"""

REBOUND_CHAIN_CAPTURE = """search synth, mixer
seed 7
let a = noise().blendMode(blendTex: noise())
let c = a()
let a = noise().noise()
let a = noise()
let d = c
d().write(o0)
render(o0)
"""

# The same capture, copied into a card that rebinds the callee to a bare alias
# (`let a = noise`). The copy resolves the alias, so it draws the stamp `let c`
# reserved, and the chain's `blendTex` argument is not expanded into a second
# effect: the copy re-declares the held draw, it does not re-run the chain.
BARE_CALLEE_COPY_IN_CARD = """search synth, mixer
seed 7
let a = noise().blendMode(blendTex: noise())
let c = a()
let a = noise
let d = c
d().write(o0)
render(o0)
"""

# A bare effect name stays an alias, so `d` is a partial whose callee is the
# alias itself. `c = a()` was declared while `a` still named a chain, so that
# declaration saved the draw: the copy resolves it under `let:c` with `a_1`,
# not under the copying let's own key.
BARE_PROGRAM = PROGRAM.replace("let a = noise()\nlet d", "let a = noise\nlet d")

BARE_PERLIN_PROGRAM = BARE_PROGRAM.replace("let a = noise\n", "let a = perlin\n")

BLEND_TEX_COPY = BARE_PROGRAM.replace(
    "search synth", "search synth, mixer"
).replace("d().write(o0)", "noise().blendMode(blendTex: d).write(o0)")


def _steps(source):
    return compile_dsl(source, EFFECTS)["chains"][0]["steps"]


def _effects(source):
    return [step for step in _steps(source) if step["kind"] == "effect"]


def _seeds(source):
    return [effect["params"]["seed"] for effect in _effects(source) if "seed" in effect.get("params", {})]


def _inline_effects(source):
    inline = [
        chain
        for step in _steps(source)
        for chain in step.get("inlineChains") or ()
    ]
    return [
        inner
        for chain in inline
        for inner in chain["chain"]["steps"]
        if inner["kind"] == "effect"
    ]


class ChainCallCopyTest(unittest.TestCase):
    def test_copied_capture_keeps_the_chain_after_the_callee_is_rebound(self):
        effects = _effects(PROGRAM)
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0]["effect_id"], "synth/noise")
        self.assertEqual(effects[0]["params"]["seed"], 60)
        self.assertEqual([step["kind"] for step in _steps(PROGRAM)], ["effect", "write"])

    def test_copied_capture_of_a_rebound_chain_draws_seed_3(self):
        effects = _effects(REBOUND_CHAIN_CAPTURE)
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0]["effect_id"], "synth/noise")
        self.assertEqual(effects[0]["params"]["seed"], 3)
        self.assertEqual(effects[0]["surfaces"], {})

    def test_calling_the_original_chain_binding_is_still_an_error(self):
        source = """search synth
let a = noise().noise()
a().write(o0)
render(o0)
"""
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn('Binding "a" is not callable', str(raised.exception))

    def test_calling_a_capture_of_a_chain_is_still_an_error(self):
        source = """search synth
let a = noise().noise()
let c = a()
c().write(o0)
render(o0)
"""
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn('Unknown effect "a"', str(raised.exception))

    def test_a_chain_capture_as_a_surface_argument_is_still_an_error(self):
        source = """search synth, mixer
let a = noise().noise()
let b = a()
noise().blendMode(blendTex: b).write(o0)
render(o0)
"""
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn('Unknown effect "a"', str(raised.exception))


class BareCalleeCopyTest(unittest.TestCase):
    def test_a_bare_callee_partial_draws_under_the_saving_let(self):
        self.assertEqual(_seeds(BARE_PROGRAM), [32])

    def test_a_bare_perlin_callee_partial_draws_under_the_saving_let(self):
        self.assertEqual(_seeds(BARE_PERLIN_PROGRAM), [43])

    def test_copying_a_bare_partial_keeps_the_draw(self):
        source = BARE_PROGRAM.replace("d().write(o0)", "let e = d\nd().write(o0)")
        self.assertEqual(_seeds(source), [32])

    def test_a_later_partial_let_draws_the_next_index(self):
        source = BARE_PROGRAM.replace("d().write(o0)", "let d = noise()\nd().write(o0)")
        self.assertEqual(_seeds(source), [50])

    def test_copying_a_bare_partial_to_call_it_draws_its_own_let(self):
        source = BARE_PROGRAM.replace("d().write(o0)", "let e = d()\ne().write(o0)")
        self.assertEqual(_seeds(source), [52])

    def test_a_bare_partial_called_with_an_id_draws_that_id(self):
        source = BARE_PROGRAM.replace("d().write(o0)", 'd(_id: "z").write(o0)')
        self.assertEqual(_seeds(source), [97])

    def test_a_bare_partial_as_a_surface_argument_keeps_both_draws(self):
        self.assertEqual(_seeds(BLEND_TEX_COPY), [61])
        self.assertEqual([effect["params"]["seed"] for effect in _inline_effects(BLEND_TEX_COPY)], [32])


def _card(declarations, tail="d().write(o0)"):
    return "search synth\nseed 7\n" + declarations + tail + "\nrender(o0)\n"


class SavedDeferredCopyTest(unittest.TestCase):
    def test_copying_a_chain_capture_through_a_bare_callee_keeps_seed_7(self):
        source = _card(
            "let b = noise().noise()\nlet a = b()\nlet c = a()\nlet b = noise\nlet d = c\n"
        )
        self.assertEqual(_seeds(source), [7])

    def test_a_saved_draw_takes_the_id_of_the_declaring_call(self):
        source = _card(
            'let b = noise().noise()\nlet a = b(_id: "q")\nlet c = a()\nlet b = noise\nlet d = c\n'
        )
        self.assertEqual(_seeds(source), [93])

    def test_a_copy_with_an_id_resolves_the_saved_draw(self):
        source = _card(
            'let b = noise().noise()\nlet a = b()\nlet c = a(_id: "q")\nlet b = noise\nlet d = c\n'
        )
        self.assertEqual(_seeds(source), [93])

    def test_two_copies_of_a_chain_draw_once(self):
        source = _card(
            "let a = noise().noise()\nlet c = a()\nlet d = c()\nlet a = noise\nlet e = d\n",
            "e().write(o0)",
        )
        self.assertEqual(_seeds(source), [25])

    def test_copying_the_copy_of_a_chain_keeps_the_same_single_draw(self):
        # `d = c` and `e = d` both copy the capture declared before the rebind,
        # so `e` draws the one stamp `let c` reserved rather than a second one.
        source = _card(
            "let a = noise().noise()\nlet c = a()\nlet a = noise\nlet d = c\nlet e = d\n",
            "e().write(o0)",
        )
        self.assertEqual(_seeds(source), [32])
        self.assertEqual([step["kind"] for step in _steps(source)], ["effect", "write"])

    def test_a_copy_straddling_the_rebind_still_draws_one_stamp(self):
        # `d` copies before the rebind and `e` after it; the declaration saved
        # one stamp, so both copies resolve that same draw instead of adding a
        # second effect for the later copy. Seed 32 is the stamp `let c`
        # reserved for `a_1`, the same one `test_copying_the_copy_of_a_chain...`
        # observes without the straddling copy.
        source = _card(
            "let a = noise().noise()\nlet c = a()\nlet d = c\nlet a = noise\nlet e = c\n",
            "e().write(o0)",
        )
        self.assertEqual(_seeds(source), [32])
        self.assertEqual([step["kind"] for step in _steps(source)], ["effect", "write"])

    def test_a_copy_of_a_chain_capture_under_a_null_rebind_still_errors(self):
        # The null rebind is rejected at the let, so a copy declared after it
        # can never quietly draw the chain the capture came from.
        source = _card("let a = noise().noise()\nlet c = a()\nlet a = null\nlet d = c\n")
        with self.assertRaises(DslError) as raised:
            _steps(source)
        self.assertIn("Cannot assign null or undefined", str(raised.exception))
        self.assertEqual(raised.exception.code, "S004")

    def test_a_bare_alias_rebind_of_a_chain_callee_does_not_expand_the_chain(self):
        # `let a = noise` is a plain alias, so the copy resolves it and draws
        # the saved stamp; the chain's `blendTex: noise()` argument is not
        # re-run, so the card holds one effect and no inline chain.
        self.assertEqual(_seeds(BARE_CALLEE_COPY_IN_CARD), [32])
        self.assertEqual(_inline_effects(BARE_CALLEE_COPY_IN_CARD), [])


if __name__ == "__main__":
    unittest.main()
