"""A ``let`` value binding never shadows an effect, member or built-in call.

Every assertion is pinned against this checkout's compiler (see
``tests/test_dsl_let_order_shadowing_2x.py`` for the resolution rules):

* the callee slot of a chain call resolves from the effect catalog, so
  ``let noise = 5`` then ``noise(scaleX: noise)`` still draws ``synth/noise``
  and the bound 5 lands at the value position;
* the same holds for a rebound name, a ``from(synth, ...)`` argument, and an
  inline chain or subchain body;
* built-in IO calls (``read``/``write``/``read3d``/``write3d``) stay calls
  while the binding stays live in the enclosing call's arguments;
* a member effect with a shadowed enum root keeps its default (0) while an
  explicit number or a live binding still passes through.

Stdlib unittest only (pytest is not installed in this sandbox).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl  # noqa: E402
from noisemaker_cpu.renderer import _meta, render_dsl  # noqa: E402


def _effects():
    return _meta()["effects"]


def _compile(source):
    return compile_dsl(source, _effects())


def _steps(plan, chain=0):
    return plan["chains"][chain]["steps"]


class ValueLetShadowingTest(unittest.TestCase):
    def test_value_let_binding_does_not_shadow_effect_calls(self):
        cases = [
            (
                "let_shadows_noise",
                "search synth\nlet noise = 5\nnoise(scaleX: noise).write(o0)\nrender(o0)\n",
                "synth/noise",
                "scaleX",
                5,
            ),
            (
                "let_shadows_invert",
                "search synth, filter\nlet invert = 2\nnoise(scaleX: invert).invert().write(o0)\nrender(o0)\n",
                "synth/noise",
                "scaleX",
                2,
            ),
            (
                "let_shadows_solid",
                "search synth\nlet solid = #ff0000\nsolid(color: solid).write(o0)\nrender(o0)\n",
                "synth/solid",
                "color",
                [1.0, 0.0, 0.0],
            ),
            (
                "let_shadows_reassigned",
                "search synth\nlet noise = noise(scaleX: 2)\nlet noise = 5\n"
                "noise(scaleX: noise).write(o0)\nrender(o0)\n",
                "synth/noise",
                "scaleX",
                5,
            ),
            (
                "let_shadows_from",
                "search synth\nlet noise = 5\nfrom(synth, noise(scaleX: noise)).write(o0)\nrender(o0)\n",
                "synth/noise",
                "scaleX",
                5,
            ),
            (
                "let_shadows_partial_over_value",
                "search synth\nlet noise = 5\nlet p = noise(scaleX: noise)\np().write(o0)\nrender(o0)\n",
                "synth/noise",
                "scaleX",
                5,
            ),
        ]
        for name, source, check_effect, check_param, expected in cases:
            with self.subTest(case=name):
                effect_steps = [step for step in _steps(_compile(source)) if step["kind"] == "effect"]
                matching = [step for step in effect_steps if step["effect_id"] == check_effect]
                self.assertTrue(matching, name)
                self.assertEqual(matching[0]["params"][check_param], expected, name)

    def test_value_let_binding_does_not_shadow_inline_chain_or_subchain_calls(self):
        inline_src = (
            "search synth, mixer\n"
            "let solid = #ff0000\n"
            "noise().blendMode(tex: solid(color: solid)).write(o0)\n"
            "render(o0)\n"
        )
        blend_step = _steps(_compile(inline_src))[1]
        self.assertEqual(blend_step["effect_id"], "mixer/blendMode")
        inline_steps = blend_step["inlineChains"][0]["chain"]["steps"]
        self.assertEqual(inline_steps[0]["effect_id"], "synth/solid")
        self.assertEqual(inline_steps[0]["params"]["color"], [1.0, 0.0, 0.0])

        subchain_src = (
            'search synth, filter\n'
            'let invert = 2\n'
            'noise(scaleX: invert).subchain("s") { .invert() }.write(o0)\n'
            'render(o0)\n'
        )
        steps = _steps(_compile(subchain_src))
        self.assertEqual(steps[0]["effect_id"], "synth/noise")
        self.assertEqual(steps[0]["params"]["scaleX"], 2)
        self.assertEqual(steps[1]["effect_id"], "filter/invert")

    def test_value_let_binding_does_not_shadow_builtin_io_calls(self):
        read_src = (
            "search synth, filter\n"
            "let read = 5\n"
            "noise(scaleX: read).write(o0)\n"
            "read(o0).invert().write(o1)\n"
            "render(o1)\n"
        )
        read_steps = _steps(_compile(read_src), 0) + _steps(_compile(read_src), 1)
        self.assertEqual(_steps(_compile(read_src), 0)[0]["params"]["scaleX"], 5)
        self.assertEqual(read_steps[2]["kind"], "read")
        self.assertEqual(read_steps[2]["surface"], "o0")
        self.assertEqual(read_steps[3]["effect_id"], "filter/invert")

        write_src = (
            "search synth\n"
            "let write = 7\n"
            "noise(scaleX: write).write(o0)\n"
            "render(o0)\n"
        )
        write_steps = _steps(_compile(write_src))
        self.assertEqual(write_steps[0]["params"]["scaleX"], 7)
        self.assertEqual(write_steps[1]["kind"], "write")

        vol_src = (
            "search synth3d, render\n"
            "let read3d = 4\n"
            "let write3d = 4\n"
            "noise3d(volumeSize: write3d).write3d(vol0, geo0)\n"
            "read3d(vol0, geo0).render3d().write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(_steps(_compile(vol_src), 0)[1]["kind"], "write3d")
        self.assertEqual(_steps(_compile(vol_src), 1)[0]["kind"], "read3d")

    def test_callable_partials_aliases_and_unknown_value_calls(self):
        partial_src = (
            "search synth\n"
            "let base = solid(color: #00ff00)\n"
            "let alias_solid = solid\n"
            "base().write(o0)\n"
            "alias_solid(color: #0000ff).write(o1)\n"
            "render(o1)\n"
        )
        plan = _compile(partial_src)
        self.assertEqual(_steps(plan, 0)[0]["params"]["color"], [0.0, 1.0, 0.0])
        self.assertEqual(_steps(plan, 1)[0]["params"]["color"], [0.0, 0.0, 1.0])

        with self.assertRaisesRegex(DslError, 'Binding "foo" is not callable'):
            _compile("search synth\nlet foo = 5\nfoo().write(o0)\nrender(o0)\n")

        with self.assertRaisesRegex(DslError, 'Binding "f" is not callable'):
            _compile("search synth\nlet noise = 5\nlet f = noise\nf().write(o0)\nrender(o0)\n")

    def test_value_shadowed_effect_and_read_render_identically(self):
        shadowed = (
            "search synth, filter\n"
            "let solid = #3366aa\n"
            "let read = 1\n"
            "solid(color: solid).write(o0)\n"
            "read(o0).invert().write(o1)\n"
            "render(o1)\n"
        )
        direct = (
            "search synth, filter\n"
            "solid(color: #3366aa).write(o0)\n"
            "read(o0).invert().write(o1)\n"
            "render(o1)\n"
        )
        self.assertEqual(
            render_dsl(shadowed, width=4, height=4, time=0.25).to_rgba8(),
            render_dsl(direct, width=4, height=4, time=0.25).to_rgba8(),
        )

    def test_value_shadowing_palette_preserves_member_default_fallback(self):
        for binding_expr in ("5", "true", "#3366aa"):
            with self.subTest(binding=binding_expr):
                shadowed = (
                    "search synth, filter\n"
                    f"let palette = {binding_expr}\n"
                    "solid(color: #3366aa).palette().write(o0)\n"
                    "render(o0)\n"
                )
                explicit_zero = (
                    "search synth, filter\n"
                    "solid(color: #3366aa).palette(index: 0).write(o0)\n"
                    "render(o0)\n"
                )
                unbound = (
                    "search synth, filter\n"
                    "solid(color: #3366aa).palette().write(o0)\n"
                    "render(o0)\n"
                )
                palette_step = _steps(_compile(shadowed))[1]
                self.assertEqual(palette_step["effect_id"], "filter/palette")
                self.assertEqual(palette_step["params"]["index"], 0)

                shadowed_rgba = render_dsl(shadowed, width=4, height=4, time=0.25).to_rgba8()
                self.assertEqual(
                    shadowed_rgba,
                    render_dsl(explicit_zero, width=4, height=4, time=0.25).to_rgba8(),
                )
                self.assertNotEqual(
                    shadowed_rgba,
                    render_dsl(unbound, width=4, height=4, time=0.25).to_rgba8(),
                )

    def test_member_enum_root_shadowing_matches_authority(self):
        num_plan = _compile(
            "search synth, filter\nlet palette = 5\n"
            "solid(color: #3366aa).palette(index: 3).write(o0)\nrender(o0)\n"
        )
        self.assertEqual(_steps(num_plan)[1]["params"]["index"], 3)

        var_plan = _compile(
            "search synth, filter\nlet palette = 5\n"
            "solid(color: #3366aa).palette(index: palette).write(o0)\nrender(o0)\n"
        )
        self.assertEqual(_steps(var_plan)[1]["params"]["index"], 5)

        # Explicit dotted or bare enum names fall back to 0 when the root is shadowed.
        for expr in ("palette.rainbow", "rainbow"):
            with self.subTest(enum=expr):
                plan = _compile(
                    "search synth, filter\n"
                    "let palette = 5\n"
                    f"solid(color: #3366aa).palette(index: {expr}).write(o0)\n"
                    "render(o0)\n"
                )
                self.assertEqual(_steps(plan)[1]["params"]["index"], 0, expr)

        # Other member-default effects follow the same rule.
        p3d_plan = _compile(
            "search synth3d, filter3d, render\n"
            "let palette = 5\n"
            "noise3d().palette3d().write3d(vol0, geo0)\n"
            "read3d(vol0, geo0).render3d().write(o0)\n"
            "render(o0)\n"
        )
        self.assertEqual(_steps(p3d_plan)[1]["params"]["index"], 0)

        for suffix in ("", "channel: channel.g", "channel: g"):
            with self.subTest(channel=suffix):
                plan = _compile(
                    f"search synth, filter\nlet channel = 5\n"
                    f"solid(color: #3366aa).channel({suffix}).write(o0)\nrender(o0)\n"
                )
                self.assertEqual(_steps(plan)[1]["params"]["channel"], 0, suffix)

        for suffix in ("", "oscType: oscType.square", "oscType: square"):
            with self.subTest(osc_type=suffix):
                plan = _compile(
                    f"search synth\nlet oscType = 5\nosc2d({suffix}).write(o0)\nrender(o0)\n"
                )
                self.assertEqual(_steps(plan)[0]["params"]["oscType"], 0, suffix)


if __name__ == "__main__":
    unittest.main()
