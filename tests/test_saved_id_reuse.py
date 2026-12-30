"""A repeated use of an explicit `_id:` on copies of a saved call is rejected.

`let c = a(_id: "q")` saves the call `a` while `a` still names a chain, so the
`_id:` written there belongs to the saved draw. Copying `c` twice (`let d = c`
and `let e = c`) must still charge that one `_id:` twice and fail S011, as the
engine and the pre-2.x compiler do; the id must not be re-originated per copy.
One use keeps working and still draws the id's seed.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

HEADER = """search synth, mixer
seed 7
let a = noise().noise()
let c = a(_id: "q")
let a = noise
"""

ONE_USE = HEADER + """let d = c
d().write(o0)
render(o0)
"""

TWO_USES = HEADER + """let d = c
let e = c
d().write(o0)
e().write(o1)
render(o0)
"""

# A `_id:` written directly on a let's effect call, not on a saved call's copy.
DIRECT_TWO_USES = """search synth
seed 7
let c = noise(_id: "q")
c().write(o0)
c().write(o1)
render(o0)
"""

DIRECT_ONE_USE = """search synth
seed 7
let c = noise(_id: "q")
c().write(o0)
render(o0)
"""


def _steps(source):
    return [
        step
        for chain in compile_dsl(source, EFFECTS)["chains"]
        for step in chain["steps"]
    ]


def _seeds(source):
    return [
        step["params"]["seed"]
        for step in _steps(source)
        if step["kind"] == "effect" and "seed" in step.get("params", {})
    ]


def _element_ids(source):
    return [step.get("element_id") for step in _steps(source)]


class SavedIdReuseTest(unittest.TestCase):
    def test_one_use_of_a_copied_call_still_draws_seed_93(self):
        self.assertEqual(_seeds(ONE_USE), [93])

    def test_one_use_of_a_copied_call_keeps_the_written_id(self):
        self.assertEqual(_element_ids(ONE_USE), ["q", None])

    def test_two_uses_of_a_copied_call_fail_s011(self):
        with self.assertRaises(DslError) as raised:
            compile_dsl(TWO_USES, EFFECTS)
        self.assertIn(
            '_id: "q" is in a \'let\' value used more than once', str(raised.exception)
        )

    def test_the_rejection_points_at_the_saved_id(self):
        with self.assertRaises(DslError) as raised:
            compile_dsl(TWO_USES, EFFECTS)
        self.assertEqual((raised.exception.line, raised.exception.column), (4, 16))

    def test_copies_without_a_written_id_draw_the_same_seed_twice(self):
        source = (
            "search synth\nseed 7\nlet a = noise().noise()\nlet c = a()\n"
            "let a = noise\nlet d = c\nlet e = c\n"
            "d().write(o0)\ne().write(o1)\nrender(o0)\n"
        )
        self.assertEqual(_seeds(source), [32, 32])

    def test_a_copy_of_a_copy_still_charges_the_one_written_id(self):
        # The marker must survive a second copy: `d` is itself a let holding the
        # saved call, so using `d` twice is the same double charge as `c` twice.
        copy_of_copy = HEADER + "let d = c\nlet e = d\nd().write(o0)\ne().write(o1)\nrender(o0)\n"
        with self.assertRaises(DslError) as raised:
            compile_dsl(copy_of_copy, EFFECTS)
        self.assertEqual((raised.exception.line, raised.exception.column), (4, 16))

    def test_a_chain_rebound_over_the_saved_callee_fails_s011_too(self):
        source = (
            'search synth, mixer\nseed 7\nlet a = noise().noise()\n'
            'let c = a(_id: "q")\nlet a = noise()\nlet d = c\nlet e = c\n'
            "d().write(o0)\ne().write(o1)\nrender(o0)\n"
        )
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn(
            '_id: "q" is in a \'let\' value used more than once', str(raised.exception)
        )


class DirectLetIdControlTest(unittest.TestCase):
    def test_a_let_written_id_used_twice_still_fails(self):
        with self.assertRaises(DslError) as raised:
            compile_dsl(DIRECT_TWO_USES, EFFECTS)
        self.assertIn(
            '_id: "q" is in a \'let\' value used more than once', str(raised.exception)
        )

    def test_a_let_written_id_used_once_still_draws_seed_93(self):
        self.assertEqual(_seeds(DIRECT_ONE_USE), [93])

    def test_distinct_ids_on_two_lets_stay_distinct_and_warn_s010(self):
        source = (
            'search synth\nseed 7\nlet c = noise(_id: "q")\nlet c2 = noise(_id: "q")\n'
            "c().write(o0)\nc2().write(o1)\nrender(o0)\n"
        )
        plan = compile_dsl(source, EFFECTS)
        self.assertEqual([d["code"] for d in plan["diagnostics"]], ["S010"])


class PartScopeSavedIdTest(unittest.TestCase):
    """A part body charges the saved `_id:` per use of the part, not per copy."""

    PART_HEAD = HEADER + "part p { let d = c\nd().write(o0) }\n"

    def test_one_copy_inside_a_part_used_once_keeps_the_written_id(self):
        source = self.PART_HEAD + 'use(p, _id: "P")\nrender(o0)\n'
        self.assertEqual(_element_ids(source), ["q", None])
        self.assertEqual(_seeds(source), [62])

    def test_two_copies_inside_one_part_fail_s011(self):
        source = (
            HEADER
            + "part p { let d = c\nlet e = c\nd().write(o0)\ne().write(o1) }\n"
            + 'use(p, _id: "P")\nrender(o0)\n'
        )
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertEqual((raised.exception.line, raised.exception.column), (4, 16))

    def test_the_same_part_used_twice_still_charges_the_one_written_id(self):
        # Each use makes its own copy, but both copies share the single `_id:`
        # written in the let value, so the second use must still fail S011.
        source = self.PART_HEAD + 'use(p, _id: "P")\nuse(p, _id: "R")\nrender(o0)\n'
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertIn(
            '_id: "q" is in a \'let\' value used more than once', str(raised.exception)
        )


class ScopeCrossingSavedIdTest(unittest.TestCase):
    """The one saved `_id:` is charged across the program and part scopes.

    Each `use` is its own occurrence scope, but the marker belongs to the
    saved `let` value, so a part body and the program body still share it.
    """

    def test_a_main_use_and_a_part_use_still_charge_the_one_written_id(self):
        source = (
            HEADER
            + "let d = c\nd().write(o0)\n"
            + "part p { let e = c\ne().write(o1) }\n"
            + 'use(p, _id: "P")\nrender(o0)\n'
        )
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertEqual((raised.exception.line, raised.exception.column), (4, 16))

    def test_two_parts_each_using_the_saved_call_once_fail_s011(self):
        # Two `use`s are two scopes; both copies still charge the single `_id:`
        # written on `c`, so the second scope's copy fails instead of being
        # re-originated.
        source = (
            HEADER
            + "part p { let d = c\nd().write(o0) }\n"
            + "part r { let e = c\ne().write(o0) }\n"
            + 'use(p, _id: "P")\nuse(r, _id: "R")\nrender(o0)\n'
        )
        with self.assertRaises(DslError) as raised:
            compile_dsl(source, EFFECTS)
        self.assertEqual((raised.exception.line, raised.exception.column), (4, 16))
        self.assertIn(
            '_id: "q" is in a \'let\' value used more than once', str(raised.exception)
        )


class UnusedCopyTest(unittest.TestCase):
    def test_an_unused_copy_does_not_charge_the_written_id(self):
        source = HEADER + "let d = c\nlet e = c\nd().write(o0)\nrender(o0)\n"
        self.assertEqual(_element_ids(source), ["q", None])
        self.assertEqual(_seeds(source), [93])


class ShadowingControlTest(unittest.TestCase):
    def test_a_builtin_name_shadowed_by_a_value_still_calls_the_effect(self):
        source = (
            "search synth\nseed 7\nlet noise = 5\n"
            "noise(scaleX: noise).write(o0)\nrender(o0)\n"
        )
        steps = _steps(source)
        self.assertEqual(steps[0]["effect_id"], "synth/noise")
        self.assertEqual(steps[0]["params"]["scaleX"], 5)


if __name__ == "__main__":
    unittest.main()
