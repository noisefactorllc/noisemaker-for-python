"""Header directives (seed / gamut / shaders) and their P011/P012/P014 codes.

Pins the canonical noisemaker 2.x behaviour of the three scalar header
directives, as implemented by shaders/src/lang/parser.js:

* ``seed``    -- whole number 0..4294967295; out-of-range and fractional values,
  a second directive and a directive after any other statement are P011;
* ``gamut``   -- ``p3`` is the only accepted value, so ``srgb`` and any other
  name are P012, as is a second directive;
* ``shaders`` -- a 1.x version written ``1``, ``1.0`` or ``1.0.353``; a version
  with another major and a second directive are P014.

Accepted programs keep the written value in the compiled plan; every rejection
is a located ``DslError`` (a ``SyntaxError`` subclass) carrying the code.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.parser import parse_dsl
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

SEED_RANGE = "The seed must be a whole number from 0 to 4294967295"
ONLY_P3 = "The gamut must be p3"


def _program(header):
    return f"search synth\n{header}\nnoise().write(o0)\nrender(o0)\n"


class _Rejects(unittest.TestCase):
    def assert_rejected(self, source, code, message, line, column):
        with self.assertRaises(DslError) as ctx:
            compile_dsl(source, EFFECTS)
        error = ctx.exception
        self.assertEqual(error.code, code)
        self.assertIsInstance(error, SyntaxError)
        self.assertIn(message, str(error))
        self.assertEqual((error.line, error.column), (line, column))
        return error


class SeedDirectiveTests(_Rejects):
    def test_whole_numbers_from_zero_to_two_to_the_32_minus_one_are_accepted(self):
        values = []
        for seed in (0, 42, 4294967295):
            with self.subTest(seed=seed):
                ast = parse_dsl(_program(f"seed {seed}"))
                self.assertEqual(ast["seed"]["value"], seed)
                params = compile_dsl(_program(f"seed {seed}"), EFFECTS)["chains"][0]["steps"][0]["params"]
                self.assertIn("seed", params)
                values.append(params["seed"])
        self.assertEqual(len(set(values)), 3, values)

    def test_a_negative_seed_is_p011_at_the_value(self):
        self.assert_rejected(_program("seed -1"), "P011", SEED_RANGE, 2, 6)

    def test_a_seed_above_the_32_bit_range_is_p011(self):
        self.assert_rejected(_program("seed 4294967296"), "P011", SEED_RANGE, 2, 6)

    def test_a_fractional_seed_is_p011(self):
        self.assert_rejected(_program("seed 1.5"), "P011", SEED_RANGE, 2, 6)

    def test_a_second_seed_is_a_duplicate_p011_at_its_own_line(self):
        self.assert_rejected(
            "search synth\nseed 1\nseed 2\nnoise().write(o0)\nrender(o0)\n",
            "P011",
            "Only one seed directive is allowed per program",
            3,
            1,
        )

    def test_a_seed_repeated_with_the_same_value_is_still_a_duplicate(self):
        self.assert_rejected(
            "search synth\nseed 5\nseed 5\nnoise().write(o0)\nrender(o0)\n",
            "P011",
            "Only one seed directive is allowed per program",
            3,
            1,
        )

    def test_a_seed_after_a_chain_statement_is_misordered_p011(self):
        self.assert_rejected(
            "search synth\nnoise().write(o0)\nseed 1\nrender(o0)\n",
            "P011",
            "'seed' directive must appear before other statements",
            3,
            1,
        )


class GamutDirectiveTests(_Rejects):
    def test_p3_is_the_only_accepted_gamut(self):
        ast = parse_dsl(_program("gamut p3"))
        self.assertEqual(ast["gamut"]["value"], "p3")
        self.assertEqual(compile_dsl(_program("gamut p3"), EFFECTS)["gamut"], "p3")

    def test_srgb_is_p012(self):
        self.assert_rejected(_program("gamut srgb"), "P012", ONLY_P3, 2, 7)

    def test_an_unknown_gamut_name_is_p012(self):
        self.assert_rejected(_program("gamut bad"), "P012", ONLY_P3, 2, 7)

    def test_a_second_gamut_is_a_duplicate_p012(self):
        self.assert_rejected(
            "search synth\ngamut p3\ngamut p3\nnoise().write(o0)\nrender(o0)\n",
            "P012",
            "Only one gamut directive is allowed per program",
            3,
            1,
        )


class ShadersDirectiveTests(_Rejects):
    def test_each_1_x_precision_is_accepted_and_kept(self):
        for version, precision in (("1", "major"), ("1.0", "minor"), ("1.0.353", "patch")):
            with self.subTest(version=version):
                ast = parse_dsl(_program(f"shaders {version}"))
                self.assertEqual(ast["shaders"]["version"], version)
                self.assertEqual(ast["shaders"]["precision"], precision)
                plan = compile_dsl(_program(f"shaders {version}"), EFFECTS)
                self.assertEqual(plan["shaders"]["version"], version)
                self.assertEqual(plan["shaders"]["precision"], precision)

    def test_major_two_is_p014(self):
        self.assert_rejected(
            _program("shaders 2"),
            "P014",
            "The shaders version '2' must be a 1.x version",
            2,
            9,
        )

    def test_a_second_shaders_directive_is_a_duplicate_p014(self):
        self.assert_rejected(
            "search synth\nshaders 1\nshaders 1.0\nnoise().write(o0)\nrender(o0)\n",
            "P014",
            "Only one shaders directive is allowed per program",
            3,
            1,
        )


class HeaderOrderTests(unittest.TestCase):
    def test_gamut_then_shaders_then_seed_compiles_with_all_values(self):
        source = (
            "search synth\ngamut p3\nshaders 1.0.353\nseed 42\n"
            "noise().write(o0)\nrender(o0)\n"
        )
        ast = parse_dsl(source)
        self.assertEqual(ast["seed"]["value"], 42)
        plan = compile_dsl(source, EFFECTS)
        self.assertEqual(plan["gamut"], "p3")
        self.assertEqual(plan["shaders"]["version"], "1.0.353")
        self.assertEqual(plan["shaders"]["precision"], "patch")
        self.assertEqual(plan["search"], ["synth"])
        self.assertEqual(plan["render_surface"], "o0")

    def test_the_three_directives_are_ordered_independently_of_source_order(self):
        ast = parse_dsl(
            "search synth\nshaders 1\ngamut p3\nseed 5\n"
            "noise().write(o0)\nrender(o0)\n"
        )
        self.assertEqual(ast["seed"]["value"], 5)
        self.assertEqual(ast["gamut"]["value"], "p3")
        self.assertEqual(ast["shaders"]["version"], "1")
        self.assertEqual(
            (ast["shaders"]["loc"]["line"], ast["gamut"]["loc"]["line"], ast["seed"]["loc"]["line"]),
            (2, 3, 4),
        )

    def test_the_same_program_compiles_identically_twice(self):
        source = _program("gamut p3\nshaders 1\nseed 0")
        self.assertEqual(compile_dsl(source, EFFECTS), compile_dsl(source, EFFECTS))


if __name__ == "__main__":
    unittest.main()
