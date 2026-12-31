"""Program seed agreement with the 2.x compiler.

Stdlib unittest only (pytest is not installed in this sandbox), so the file
runs under `python3 -m unittest tests.test_dsl_seed`.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl  # noqa: E402
from noisemaker_cpu.dsl.error import DslError  # noqa: E402
from noisemaker_cpu.dsl.parser import parse_dsl  # noqa: E402
from noisemaker_cpu.renderer import _meta, render_dsl  # noqa: E402


def _steps(body, seed=7):
    directive = "" if seed is None else f"seed {seed}\n"
    source = f"search synth, render, points, mixer\n{directive}{body}\nrender(o0)"
    return compile_dsl(source, _meta()["effects"])["chains"][0]["steps"]


class SeedDirectiveTest(unittest.TestCase):
    def test_seed_directive_order(self):
        for prefix in ("", ";", "gamut p3\n", "migration 1\n"):
            with self.subTest(prefix=prefix):
                ast = parse_dsl(f"search synth\n{prefix}seed\n007 noise().write(o0)")
                self.assertEqual(ast["seed"]["value"], 7)
                self.assertEqual(ast["seed"]["loc"]["column"], (2 if prefix == ";" else 1))

    def test_bad_seed_reports_p011(self):
        for value in ("", "4294967296", "1.0", "-1", '"7"', "abc", "7\nseed 8"):
            with self.subTest(value=value):
                with self.assertRaises(DslError) as caught:
                    parse_dsl(f"search synth\nseed {value}")
                self.assertEqual(caught.exception.code, "P011")

    def test_seed_placement_and_calls(self):
        for source in (
            "seed 7\nsearch synth",
            "search synth\nnoise().write(o0)\nseed 7",
            "search synth\npart p { noise().write(o0) }\nseed 7",
            "search synth\ncamera(zoom: 1)\nseed 7",
            "search synth\nnoise().write(o0)\nrender(o0)\nseed 7",
        ):
            with self.subTest(source=source):
                with self.assertRaises(DslError) as caught:
                    parse_dsl(source)
                self.assertEqual(caught.exception.code, "P011")
        self.assertIsNone(parse_dsl("search synth\nseed(7).write(o0)").get("seed"))
        with self.assertRaises(DslError) as caught:
            parse_dsl("search synth\nseed.noise().write(o0)")
        self.assertNotEqual(caught.exception.code, "P011")
        self.assertEqual(caught.exception.column, 5)

    def test_seed_range_and_omission(self):
        self.assertNotIn("seed", _steps("noise().write(o0)", None)[0]["params"])
        self.assertEqual(_steps("noise().write(o0)", 0)[0]["params"]["seed"], 88)
        self.assertEqual(_steps("noise().write(o0)", 4294967295)[0]["params"]["seed"], 67)

    def test_boundary_seeds_derive_the_same_effect_seed_as_an_explicit_one(self):
        # Both ends of the accepted range must fold into the draw, so the
        # directive is interchangeable with the derived effect seed it names.
        for seed, derived in ((0, 88), (4294967295, 67)):
            with self.subTest(seed=seed):
                self.assertEqual(
                    _steps("noise().write(o0)", seed)[0]["params"]["seed"],
                    _steps(f"noise(seed: {derived}).write(o0)", None)[0]["params"]["seed"],
                )

    def test_directive_changes_pixels_like_the_derived_effect_seed(self):
        def render(body):
            source = f"search synth\n{body}.write(o0)\nrender(o0)"
            return bytes(render_dsl(source, width=8, height=8).to_rgba8())

        pixels = render("seed 7\nnoise()")
        self.assertEqual(pixels, render("noise(seed: 8)"))
        self.assertNotEqual(pixels, render("noise()"))


class DrawOccurrenceTest(unittest.TestCase):
    def test_draw_occurrences(self):
        for body, expected in [
            ("noise().noise()", [8, 22]),
            ("noise(seed: 42).noise()", [42, 22]),
            ("noise().noise(seed: 1).noise()", [8, 1, 61]),
            ('noise(_id: "noise_2").noise()', [22, 99]),
            ("let a = noise()\na().noise()", [96, 22]),
            ("let a = noise()\nnoise()", [22]),
        ]:
            with self.subTest(body=body):
                steps = _steps(body + ".write(o0)")
                self.assertEqual([step["params"]["seed"] for step in steps[:-1]], expected)

    def test_particle_seed_parameters(self):
        for label, expected in [("", 93), ('_id: "emit"', 39)]:
            with self.subTest(label=label):
                steps = _steps(f"noise().pointsEmit({label}).life().pointsRender().write(o0)")
                self.assertEqual(steps[0]["params"]["seed"], 8)
                self.assertEqual(steps[1]["params"]["seed"], expected)
                self.assertEqual(steps[2]["params"]["matrixSeed"], 210)
                self.assertNotIn("seed", steps[1].get("explicit_params", []))

    def test_migrated_surface_parameter_uses_original_draw_key(self):
        steps = _steps("noise().blendMode(blendTex: noise()).noise().write(o0)")
        self.assertEqual(steps[1]["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"], 93)
        self.assertEqual(steps[2]["params"]["seed"], 61)

    def test_part_use_scopes_its_draws(self):
        steps = _steps("part p { noise().write(o0) }\nuse(p)")
        self.assertEqual(steps[0]["params"]["seed"], 24)

    def test_explicit_seed_does_not_shift_next_modifier(self):
        steps = _steps("noise().pointsEmit().life(matrixSeed: 5).life().pointsRender().write(o0)")
        self.assertEqual([step["params"]["matrixSeed"] for step in steps[2:4]], [5, 926])

    def test_held_draws_use_the_declaration_and_site_labels(self):
        steps = _steps('let a = noise()\na(_id: "q").write(o0)')
        self.assertEqual(steps[0]["params"]["seed"], 22)
        steps = _steps("let a = noise()\nnoise().blendMode(blendTex: a).write(o0)")
        self.assertEqual(steps[0]["params"]["seed"], 22)
        self.assertEqual(steps[1]["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"], 96)

    def test_labelled_part_scopes_both_invocation_and_effect(self):
        steps = _steps('part p { noise(_id: "k").write(o0) }\nuse(p, _id: "u")')
        self.assertEqual(steps[0]["params"]["seed"], 26)

    def test_let_draw_names_are_local(self):
        for body, expected in [
            ('let a = noise(_id: "k")\na().noise(_id: "k")', [28, 77]),
            ('let c = noise()\nc().write(o1)\nlet a = noise(_id: "noise_1")\na()', [83]),
            ('let a = noise(_id: "k")\na(_id: "k")', [87]),
            ("let c = noise().blendMode(blendTex: noise())\nnoise()", [61]),
        ]:
            with self.subTest(body=body):
                steps = _steps(body + ".write(o0)")
                self.assertEqual([step["params"]["seed"] for step in steps[:-1]], expected)

    def test_inline_argument_counts_once_at_partial_declaration(self):
        steps = _steps("let c = blendMode(blendTex: noise())\nnoise().c().c().noise().write(o0)")
        self.assertEqual([steps[i]["params"]["seed"] for i in (0, 3)], [22, 61])
        self.assertEqual(
            [step["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"] for step in steps[1:3]],
            [60, 60],
        )

    def test_second_partial_draw_order(self):
        steps = _steps("let a = noise()\nlet b = a()\nb().noise().write(o0)")
        self.assertEqual([step["params"]["seed"] for step in steps[:2]], [22, 22])

    def test_second_partial_output_order(self):
        source = (
            "search synth\nseed 7\n"
            "noise().write(o1)\nlet a = noise()\nnoise().write(o2)\n"
            "let b = a()\nnoise().write(o3)\nb().write(o0)\nrender(o0)"
        )
        chains = compile_dsl(source, _meta()["effects"])["chains"]
        self.assertEqual([chain["steps"][0]["params"]["seed"] for chain in chains], [8, 61, 33, 85])
        labelled = 'search synth\nseed 7\nlet a = noise()\nlet b = a(_id: "q")\nb().write(o0)\nrender(o0)'
        self.assertEqual(
            compile_dsl(labelled, _meta()["effects"])["chains"][0]["steps"][0]["params"]["seed"], 88
        )
        unseeded = "search synth\nlet a = noise()\nlet b = a()\nb().write(o0)\nrender(o0)"
        self.assertEqual(compile_dsl(unseeded, _meta()["effects"])["chains"][0]["steps"][0]["params"], {})

    def test_chain_let_reserves_its_labels_before_naming_elements(self):
        for body, expected in [
            ('noise(_id: "k").noise()', [1, 85]),
            ('noise().noise(_id: "noise_1")', [47, 22]),
        ]:
            with self.subTest(body=body):
                steps = _steps(f"let b = {body}\nnoise().blendMode(blendTex: b).write(o0)")
                inner = steps[1]["inlineChains"][0]["chain"]["steps"]
                self.assertEqual([step["params"]["seed"] for step in inner], expected)

    def test_direct_inline_effect_claims_its_label(self):
        source = ('search synth, mixer\nseed 7\nnoise().blendMode(blendTex: noise(_id: "z")).write(o0)\n'
                  'noise(_id: "z").write(o1)\nrender(o0)')
        first, second = compile_dsl(source, _meta()["effects"])["chains"]
        self.assertEqual(first["steps"][0]["params"]["seed"], 8)
        self.assertEqual(first["steps"][1]["inlineChains"][0]["chain"]["steps"][0]["params"]["seed"], 93)
        self.assertEqual(second["steps"][0]["params"]["seed"], 61)

    def test_unknown_partial_with_inline_argument_reports_the_call_location(self):
        with self.assertRaisesRegex(DslError, 'Unknown effect "nope"') as caught:
            _steps("let c = nope(noise())\nc().write(o0)")
        self.assertEqual((caught.exception.line, caught.exception.column), (4, 1))


if __name__ == "__main__":
    unittest.main()
