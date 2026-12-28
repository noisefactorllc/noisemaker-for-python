"""Non-effect `let` names must not shadow catalog effect calls (2.x, stdlib unittest).

A `let` whose value is a plain value (number, color, `osc(...)`, array literal)
binds a value under that name.  When the name also happens to be a catalog
effect (`noise`, `blur`), calling it as an effect — at the chain head or after a
dot — must still resolve against the catalog, while reading the name as a value
argument must still yield the bound value.  An effect-bound `let`
(`let t = blur(radiusX: 2)`) keeps the opposite behaviour: the name is a stored
effect and is expanded wherever it is used, at the chain head and chained.

Every expectation is read back from the real shipped `compile_dsl`; no pytest or
json5 is imported, so the file runs under plain `python3 -m unittest`.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

EFFECTS = _meta()["effects"]

DIRECT_CHAIN = (
    "search synth, filter\n"
    "noise(scaleX: 3).blur(radiusX: 2).write(o0)\n"
    "render(o0)\n"
)


def _plan(source):
    return compile_dsl(source, EFFECTS)


def _steps(plan, index=0):
    return plan["chains"][index]["steps"]


def _effects(plan, index=0):
    return [step for step in _steps(plan, index) if step["kind"] == "effect"]


def _shape(plan):
    """A comparable, order-preserving view of every chain's steps."""
    return [
        [
            (step["kind"], step.get("effect_id"), step.get("params"), step.get("surface"))
            for step in chain["steps"]
        ]
        for chain in plan["chains"]
    ]


def _render(source):
    return render_dsl(source, width=4, height=4, time=0.25).to_rgba8()


class NonEffectLetDoesNotShadowCatalogEffectTest(unittest.TestCase):
    """A value `let` sharing a catalog effect name leaves effect calls intact."""

    def assert_shadowed_equals_direct(self, source):
        shadowed = _plan(source)
        direct = _plan(DIRECT_CHAIN)
        self.assertEqual(_shape(shadowed), _shape(direct))
        self.assertEqual(shadowed["diagnostics"], [])
        self.assertEqual(
            [step["effect_id"] for step in _effects(shadowed)],
            ["synth/noise", "filter/blur"],
        )
        self.assertEqual(_render(source), _render(DIRECT_CHAIN))

    def test_numeric_let_matching_head_and_dot_effect_names(self):
        source = (
            "search synth, filter\n"
            "let noise = 0.5\n"
            "let blur = 0.25\n"
            "noise(scaleX: 3).blur(radiusX: 2).write(o0)\n"
            "render(o0)\n"
        )
        self.assert_shadowed_equals_direct(source)
        effect_steps = _effects(_plan(source))
        # The head call takes the effect's own argument, not the bound value,
        # and the dot call keeps its explicit radius.
        self.assertEqual(effect_steps[0]["params"], {"scaleX": 3.0})
        self.assertEqual(effect_steps[1]["params"], {"radiusX": 2.0})

    def test_color_let_matching_head_effect_name(self):
        self.assert_shadowed_equals_direct(
            "search synth, filter\n"
            "let noise = #ff0000\n"
            "noise(scaleX: 3).blur(radiusX: 2).write(o0)\n"
            "render(o0)\n"
        )

    def test_osc_let_matching_dot_effect_name(self):
        self.assert_shadowed_equals_direct(
            "search synth, filter\n"
            "let blur = osc(type: sine, min: 0.1, max: 0.9)\n"
            "noise(scaleX: 3).blur(radiusX: 2).write(o0)\n"
            "render(o0)\n"
        )

    def test_array_let_matching_dot_effect_name(self):
        self.assert_shadowed_equals_direct(
            "search synth, filter\n"
            "let blur = [1, 2]\n"
            "noise(scaleX: 3).blur(radiusX: 2).write(o0)\n"
            "render(o0)\n"
        )

    def test_shadowed_names_still_resolve_as_value_arguments(self):
        plan = _plan(
            "search synth, filter\n"
            "let noise = 0.5\n"
            "let blur = 0.25\n"
            "noise(scaleX: noise).blur(radiusX: blur).write(o0)\n"
            "render(o0)\n"
        )
        effect_steps = _effects(plan)
        self.assertEqual(effect_steps[0]["params"], {"scaleX": 0.5})
        self.assertEqual(effect_steps[1]["params"], {"radiusX": 0.25})

    def test_array_let_still_resolves_as_a_color_value(self):
        plan = _plan(
            "search synth, filter\n"
            "let noise = [1, 0, 0]\n"
            "solid(color: noise).blur(radiusX: 2).write(o0)\n"
            "render(o0)\n"
        )
        effect_steps = _effects(plan)
        self.assertEqual(effect_steps[0]["effect_id"], "synth/solid")
        self.assertEqual(effect_steps[0]["params"]["color"], [1.0, 0.0, 0.0])


class EffectBoundLetExpandsTest(unittest.TestCase):
    """An effect-bound `let` still stores, resolves, and expands the effect."""

    def test_generator_effect_let_expands_at_chain_head(self):
        source = (
            "search synth, filter\n"
            "let n = noise(scaleX: 3)\n"
            "let t = blur(radiusX: 2)\n"
            "n().t().write(o0)\n"
            "render(o0)\n"
        )
        plan = _plan(source)
        self.assertEqual(_shape(plan), _shape(_plan(DIRECT_CHAIN)))
        self.assertEqual(
            [step["effect_id"] for step in _effects(plan)],
            ["synth/noise", "filter/blur"],
        )
        self.assertEqual(_render(source), _render(DIRECT_CHAIN))

    def test_filter_effect_let_expands_chained_after_a_generator(self):
        source = (
            "search synth, filter\n"
            "let t = blur(radiusX: 2)\n"
            "noise(scaleX: 3).t().write(o0)\n"
            "render(o0)\n"
        )
        plan = _plan(source)
        self.assertEqual(_shape(plan), _shape(_plan(DIRECT_CHAIN)))
        self.assertEqual(_render(source), _render(DIRECT_CHAIN))

    def test_filter_effect_let_expands_at_chain_head_after_read(self):
        plan = _plan(
            "search synth, filter\n"
            "let t = blur(radiusX: 2)\n"
            "read(o0).t().write(o1)\n"
            "render(o1)\n"
        )
        steps = _steps(plan)
        self.assertEqual([step["kind"] for step in steps], ["read", "effect", "write"])
        self.assertEqual(steps[1]["effect_id"], "filter/blur")
        self.assertEqual(steps[1]["params"], {"radiusX": 2.0})

    def test_the_same_effect_let_expands_in_two_chains(self):
        plan = _plan(
            "search synth, filter\n"
            "let t = blur(radiusX: 2)\n"
            "noise().t().write(o0)\n"
            "noise().t().write(o1)\n"
            "render(o0)\n"
        )
        self.assertEqual(
            [[step["effect_id"] for step in _effects(plan, i)] for i in (0, 1)],
            [["synth/noise", "filter/blur"], ["synth/noise", "filter/blur"]],
        )


class NonVacuityTest(unittest.TestCase):
    """The baseline is not trivially reachable without the lets."""

    def test_unshadowed_value_name_is_not_a_catalog_effect(self):
        with self.assertRaises(DslError) as raised:
            _plan(
                "search synth, filter\n"
                "noise().unboundTex().write(o0)\n"
                "render(o0)\n"
            )
        self.assertIn('Unknown effect "unboundTex"', str(raised.exception))

    def test_unbound_effect_let_name_is_not_callable_as_an_effect(self):
        with self.assertRaises(DslError) as raised:
            _plan(
                "search synth, filter\n"
                "let t = blur(radiusX: 2)\n"
                "noise().missing().write(o0)\n"
                "render(o0)\n"
            )
        self.assertIn('Unknown effect "missing"', str(raised.exception))

    def test_direct_and_shadowed_renderings_are_pixel_identical_yet_distinct_from_alt(self):
        shadowed = _render(
            "search synth, filter\n"
            "let noise = 0.5\n"
            "noise(scaleX: 3).blur(radiusX: 2).write(o0)\n"
            "render(o0)\n"
        )
        direct = _render(DIRECT_CHAIN)
        alternate = _render(
            "search synth, filter\n"
            "noise(scaleX: 3).blur(radiusX: 9).write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(shadowed, direct)
        self.assertNotEqual(direct, alternate)


if __name__ == "__main__":
    unittest.main()
