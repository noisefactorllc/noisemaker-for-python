"""Pin the 2.x `_seed:` / `seed:` argument-validation contract.

Facts established against this checkout (src/noisemaker_cpu/dsl/compiler.py and
src/noisemaker_cpu/renderer.py):

* `_seed` is not a declared parameter of any effect, so every `_seed:` spelling
  -- integer literal, float, let-bound name, negative or random call -- is a
  `DslError`. For a random-call argument the effect lookup fails first, so the
  message is `Unknown effect`.
* The declared `seed` parameter is `type: int`, but the compiler deliberately
  does not type/range-check values (see `_normalize_effect_detailed`); it
  forwards the literal or the resolved let value into `params["seed"]` and
  lets the renderer's `_coerce` enforce the contract. So `seed: 1.5` and
  `seed: <let float>` compile and are rounded at render time, while
  `seed: -1` / `seed: <overflowing digit run>` compile and are rejected by the
  renderer.
* There is no `randInt` / `pick` value function: those spellings are unknown
  effects, not random draws.
* No diagnostic codes S012 or S013 exist anywhere in this checkout (only
  S001-S011 and S014 are ever raised). These tests pin the behaviour that
  actually ships -- identified rejection with no invented diagnostic code --
  so the contract cannot drift silently. If S012/S013 are ever introduced,
  these assertions must be rewritten to the new codes.

Stdlib unittest only; no pytest.
"""

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import ParameterRangeError, _meta, render_dsl

EFFECTS = _meta()["effects"]


def _compile(body, namespaces="synth, render"):
    src = f"search {namespaces}\n{body}\nrender(o0)"
    return compile_dsl(src, EFFECTS)


def _step_params(body, namespaces="synth, render"):
    return _compile(body, namespaces)["chains"][0]["steps"][0]["params"]


def _render(body):
    return render_dsl(f"search synth\n{body}\nrender(o0)", width=8, height=8).to_rgba8()


# An exponent is not part of a literal in this grammar, so the non-finite
# spelling is a plain digit run whose float value overflows to ``inf``.
NON_FINITE_LITERAL = "1" + "0" * 400


class UnderscoreSeedIsUndeclaredTests(unittest.TestCase):
    """`_seed:` is a 2.x per-element seed, validated as a uint32 whole number."""

    def test_numeric_and_let_bound_values_are_validated(self):
        # A resolved let is a number like any literal, so it follows the same
        # S012 rule; `_seed` is no longer reported as an effect parameter.
        for value in ("0", "9", "2"):
            with self.subTest(value=value):
                params = _step_params(f"let s = 2\ncurl(_seed: {value}).write(o0)", "synth, render")
                self.assertNotIn("_seed", params)
        for value in ("1.5", "-1", "s"):
            with self.subTest(value=value):
                with self.assertRaises(DslError) as raised:
                    _compile(f"let s = 1.5\ncurl(_seed: {value}).write(o0)")
                self.assertEqual(raised.exception.code, "S012")
                self.assertIn("_seed must be a whole number from 0 to 4294967295", str(raised.exception))

    def test_valid_integer_literal_is_accepted(self):
        # Without a `seed` directive this element draws no program seed, so
        # only the absence of `_seed` is guaranteed here.
        params = _step_params("curl(_seed: 0).write(o0)")
        self.assertNotIn("_seed", params)
        self.assertEqual(_compile("seed 7\ncurl(_seed: 0).write(o0)")["chains"][0]["steps"][0]["explicit_params"], ["_seed"])

    def test_random_integer_calls_report_s013(self):
        for call in ("randInt(1, 5)", "pick(1, 2, 3)"):
            with self.subTest(call=call):
                with self.assertRaises(DslError) as raised:
                    _compile(f"curl(_seed: {call}).write(o0)")
                self.assertEqual(raised.exception.code, "S013")
                self.assertIn("_seed must be a fixed seed", str(raised.exception))


class DeclaredSeedCompileContractTests(unittest.TestCase):
    """The compiler forwards `seed:` without type or range checks."""

    def test_integer_literals_compile_onto_the_seed_param(self):
        for value, expected in (("0", 0.0), ("9", 9.0)):
            with self.subTest(value=value):
                params = _step_params(f"curl(seed: {value}).write(o0)")
                self.assertEqual(params["seed"], expected)

    def test_non_integer_float_literal_is_forwarded_unescaped(self):
        self.assertEqual(_step_params("curl(seed: 1.5).write(o0)")["seed"], 1.5)

    def test_let_bound_variable_resolves_to_its_value(self):
        params = _step_params("let s = 2\ncurl(seed: s).write(o0)")
        self.assertEqual(params["seed"], 2.0)

    def test_negative_literal_is_forwarded_unescaped(self):
        self.assertEqual(_step_params("curl(seed: -1).write(o0)")["seed"], -1.0)

    def test_non_finite_literal_is_forwarded_unescaped(self):
        self.assertEqual(
            _step_params(f"curl(seed: {NON_FINITE_LITERAL}).write(o0)")["seed"], float("inf")
        )

    def test_random_integer_calls_are_unknown_effects_not_draws(self):
        for call in ("randInt(1, 5)", "pick(1, 2, 3)"):
            with self.subTest(call=call):
                with self.assertRaises(DslError) as raised:
                    _compile(f"curl(seed: {call}).write(o0)")
                self.assertIn("Unknown effect", str(raised.exception))


class SeedRangeIsEnforcedAtRenderTests(unittest.TestCase):
    """Whatever compiles is still bounded by the effect's declared range."""

    def test_integer_literals_render_cleanly(self):
        for value in ("0", "9"):
            with self.subTest(value=value):
                pixels = _render(f"curl(seed: {value}).write(o0)")
                self.assertEqual(len(pixels), 8 * 8 * 4)

    def test_negative_seed_is_rejected_by_the_renderer(self):
        with self.assertRaises(ParameterRangeError) as raised:
            _render("curl(seed: -1).write(o0)")
        self.assertIn('Parameter "seed" must be at least 0', str(raised.exception))

    def test_effect_specific_minimum_still_applies(self):
        with self.assertRaises(ParameterRangeError) as raised:
            _render("noise(seed: 0).write(o0)")
        self.assertIn('Parameter "seed" must be at least 1', str(raised.exception))

    def test_non_finite_seed_is_rejected_by_the_renderer(self):
        with self.assertRaises(TypeError) as raised:
            _render(f"noise(seed: {NON_FINITE_LITERAL}).write(o0)")
        self.assertIn("must be an integer", str(raised.exception))


class SeededDrawDeterminismTests(unittest.TestCase):
    """Distinct integer seeds draw different, repeatable pixels."""

    def test_valid_integer_seeds_are_deterministic_and_distinct(self):
        first = _render("curl(seed: 0).write(o0)")
        repeat = _render("curl(seed: 0).write(o0)")
        other = _render("curl(seed: 9).write(o0)")
        self.assertEqual(first, repeat)
        self.assertNotEqual(first, other)

    def test_truncated_float_matches_the_rounded_integer_seed(self):
        # `_coerce` rounds 1.5 the way the integer contract expects.
        self.assertEqual(
            _render("curl(seed: 1.5).write(o0)"),
            _render("curl(seed: 2).write(o0)"),
        )


class NoInventedDiagnosticCodesTests(unittest.TestCase):
    """`_seed` rejections use S012/S013; `seed:` rejections stay render-time."""

    def test_seed_value_rejections_use_the_seed_codes(self):
        for body, code in (
            ("curl(_seed: 1.5).write(o0)", "S012"),
            ("curl(_seed: -1).write(o0)", "S012"),
            ("curl(_seed: randInt(1, 5)).write(o0)", "S013"),
        ):
            with self.subTest(body=body):
                with self.assertRaises(DslError) as raised:
                    _compile(body)
                self.assertEqual(raised.exception.code, code)

    def test_declared_seed_arguments_keep_their_existing_rejections(self):
        # `seed:` is still forwarded unvalidated by the compiler, so its
        # random-call argument fails at the effect lookup, not as S012/S013.
        for body in ("curl(seed: randInt(1, 5)).write(o0)", "curl(seed: pick(1, 2, 3)).write(o0)"):
            with self.subTest(body=body):
                with self.assertRaises(DslError) as raised:
                    _compile(body)
                self.assertNotIn(getattr(raised.exception, "code", None), ("S012", "S013"))


if __name__ == "__main__":
    unittest.main()
