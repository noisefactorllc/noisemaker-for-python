"""Regression: seed-range enforcement mirrors the pinned
oracle. Out-of-range seeds are rejected with a diagnostic naming the parameter
and the bound, unseeded CLI runs draw inside the declared range of the selected
effect, and the DSL's implicit render-seed threading stays unvalidated exactly
like the reference (runtime/renderer.js spreads the render seed into step
params without a range check while explicit assignments are validated).

Stdlib unittest only; no pytest.
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from click.testing import CliRunner

from noisemaker_cpu import cli
from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import (
    DISCRETE_INT_LIMIT,
    ParameterRangeError,
    _coerce,
    _meta,
    render_dsl,
    render_effect,
)

CURL_PROGRAM = "search synth\ncurl().write(o0)\nrender(o0)\n"
CURL_MAX = 1000


def _declared_seed_specs():
    """Every bundled effect whose metadata declares a `seed` parameter with a
    maximum."""
    return {
        effect_id: effect["params"]["seed"]
        for effect_id, effect in _meta()["effects"].items()
        if effect["params"].get("seed") is not None and effect["params"]["seed"].get("max") is not None
    }


def _bound_text(bound) -> str:
    if isinstance(bound, float) and bound.is_integer():
        return str(int(bound))
    return str(bound)


def _declared_draw_bounds(spec):
    declared_min = spec.get("min")
    low = int(declared_min) if declared_min is not None else 1
    return (low, int(spec["max"]))


class SeedRangeTest(unittest.TestCase):
    def test_every_declared_seed_max_rejects_max_plus_one(self):
        # The acceptance command covers EVERY bundled effect with a declared
        # seed maximum: an explicit --seed mirrors the pinned oracle's explicit
        # DSL assignment, which the DSL parser validates before any rendering,
        # so the diagnostic fires even for typed-volume effects whose in-range
        # use is refused by the domain check (matching the reference's exit-1
        # for `generate synth3d/noise3d --seed 101`).
        runner = CliRunner()
        for effect_id, spec in sorted(_declared_seed_specs().items()):
            maximum = spec["max"]
            expected = f'Parameter "seed" must be at most {_bound_text(maximum)}'
            with self.subTest(effect_id=effect_id), runner.isolated_filesystem():
                result = runner.invoke(
                    cli.main,
                    [
                        "generate",
                        effect_id,
                        "--width",
                        "16",
                        "--height",
                        "16",
                        "--seed",
                        str(int(maximum) + 1),
                        "--filename",
                        "out.png",
                    ],
                )
                self.assertNotEqual(
                    result.exit_code, 0, f"{effect_id} accepted a seed above its declared maximum"
                )
                self.assertIn(expected, result.output, f"{effect_id}: got {result.output!r}")

    def test_typed_volume_generate_rejects_out_of_range_seed_through_the_cli(self):
        # The pinned oracle's `generate synth3d/noise3d --seed 101` exits 1
        # with the seed diagnostic (the explicit assignment is validated before
        # any rendering), even though the port refuses in-range volume effects
        # in `generate` with the domain diagnostic.
        with CliRunner().isolated_filesystem():
            result = CliRunner().invoke(
                cli.main,
                ["generate", "synth3d/noise3d", "--width", "16", "--height", "16", "--seed", "101", "--filename", "out.png"],
            )
        self.assertEqual(result.exit_code, 1)
        self.assertIn('Parameter "seed" must be at most 100', result.output)

    def test_typed_volume_generate_in_range_seed_still_gets_the_domain_refusal(self):
        # In-range explicit seeds keep the pre-existing contract: `generate` is
        # an image-domain command and volume effects go through the DSL run
        # command.
        with CliRunner().isolated_filesystem():
            result = CliRunner().invoke(
                cli.main,
                ["generate", "synth3d/noise3d", "--width", "16", "--height", "16", "--seed", "50", "--filename", "out.png"],
            )
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("typed volume chain", result.output)

    def test_typed_volume_render_effect_api_rejects_out_of_range_seed(self):
        # The renderer API enforces every declared seed range the same way for
        # volume-domain effects, where the actual volume rendering happens
        # (through the DSL run command).
        for effect_id, spec in sorted(_declared_seed_specs().items()):
            if _meta()["effects"][effect_id].get("domain", "image") == "image":
                continue
            with self.subTest(effect_id=effect_id):
                with self.assertRaisesRegex(ParameterRangeError, "must be at most"):
                    render_effect(effect_id, width=16, height=16, seed=int(spec["max"]) + 1)

    def test_curl_rejects_1001_and_5000_like_reference(self):
        runner = CliRunner()
        for seed in ("1001", "5000"):
            with self.subTest(seed=seed), runner.isolated_filesystem():
                result = runner.invoke(
                    cli.main,
                    ["generate", "synth/curl", "--width", "16", "--height", "16", "--seed", seed, "--filename", "out.png"],
                )
                self.assertNotEqual(result.exit_code, 0)
                self.assertIn('Parameter "seed" must be at most 1000', result.output)

    def test_curl_rejects_below_min_like_reference(self):
        with CliRunner().isolated_filesystem():
            result = CliRunner().invoke(
                cli.main,
                ["generate", "synth/curl", "--width", "16", "--height", "16", "--seed", "-1", "--filename", "out.png"],
            )
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn('Parameter "seed" must be at least 0', result.output)

    def test_curl_seed_zero_still_renders(self):
        with CliRunner().isolated_filesystem():
            result = CliRunner().invoke(
                cli.main,
                ["generate", "synth/curl", "--width", "16", "--height", "16", "--seed", "0", "--filename", "out.png"],
            )
            self.assertEqual(result.exit_code, 0, result.output)

    def test_in_range_max_seed_still_renders(self):
        with CliRunner().isolated_filesystem():
            result = CliRunner().invoke(
                cli.main,
                ["generate", "synth/curl", "--width", "16", "--height", "16", "--seed", "1000", "--filename", "out.png"],
            )
            self.assertEqual(result.exit_code, 0, result.output)

    def test_apply_and_animate_reject_out_of_range_seed(self):
        runner = CliRunner()
        with runner.isolated_filesystem():
            generate = runner.invoke(
                cli.main,
                ["generate", "synth/curl", "--width", "8", "--height", "8", "--seed", "1", "--filename", "in.png"],
            )
            self.assertEqual(generate.exit_code, 0, generate.output)
            apply_result = runner.invoke(
                cli.main,
                ["apply", "synth/curl", "in.png", "--seed", str(CURL_MAX + 1), "--filename", "out.png"],
            )
            self.assertNotEqual(apply_result.exit_code, 0)
            self.assertIn('Parameter "seed" must be at most 1000', apply_result.output)
            animate_result = runner.invoke(
                cli.main,
                [
                    "animate",
                    "synth/curl",
                    "--width",
                    "8",
                    "--height",
                    "8",
                    "--frame-count",
                    "1",
                    "--seed",
                    str(CURL_MAX + 1),
                    "--save-frames",
                    "frames",
                ],
            )
            self.assertNotEqual(animate_result.exit_code, 0)
            self.assertIn('Parameter "seed" must be at most 1000', animate_result.output)

    def test_unseeded_generate_draws_inside_declared_range(self):
        # CLI-level check on representative effects (the full catalog draw
        # bounds are asserted by
        # test_draw_seed_bounds_cover_every_declared_range; heavy iterated
        # generators would render for minutes here).
        real_randint = cli.random.randint
        draws = []

        def spy(low, high):
            draws.append((low, high))
            return real_randint(low, high)

        runner = CliRunner()
        with mock.patch.object(cli.random, "randint", spy):
            for effect_id in ("synth/curl", "filter/warp", "classicNoisedeck/glitch"):
                spec = _meta()["effects"][effect_id]["params"]["seed"]
                with self.subTest(effect_id=effect_id), runner.isolated_filesystem():
                    result = runner.invoke(
                        cli.main,
                        ["generate", effect_id, "--width", "8", "--height", "8", "--filename", "out.png"],
                    )
                    self.assertEqual(result.exit_code, 0, (effect_id, result.output))
                    self.assertEqual(draws[-1], _declared_draw_bounds(spec), effect_id)

    def test_draw_seed_bounds_cover_every_declared_range(self):
        real_randint = cli.random.randint
        draws = []

        def spy(low, high):
            draws.append((low, high))
            return real_randint(low, high)

        with mock.patch.object(cli.random, "randint", spy):
            for effect_id, spec in sorted(_declared_seed_specs().items()):
                with self.subTest(effect_id=effect_id):
                    cli._draw_seed(effect_id)
                    self.assertEqual(draws[-1], _declared_draw_bounds(spec), effect_id)

    def test_unseeded_apply_and_animate_draw_inside_declared_range(self):
        real_randint = cli.random.randint
        draws = []

        def spy(low, high):
            draws.append((low, high))
            return real_randint(low, high)

        runner = CliRunner()
        with mock.patch.object(cli.random, "randint", spy), runner.isolated_filesystem():
            generate = runner.invoke(
                cli.main,
                ["generate", "synth/curl", "--width", "8", "--height", "8", "--seed", "1", "--filename", "in.png"],
            )
            self.assertEqual(generate.exit_code, 0, generate.output)
            apply_result = runner.invoke(cli.main, ["apply", "synth/curl", "in.png", "--filename", "out.png"])
            self.assertEqual(apply_result.exit_code, 0, apply_result.output)
            self.assertEqual(draws[-1], (0, CURL_MAX))
            animate_result = runner.invoke(
                cli.main,
                ["animate", "synth/curl", "--width", "8", "--height", "8", "--frame-count", "1", "--save-frames", "frames"],
            )
            self.assertEqual(animate_result.exit_code, 0, animate_result.output)
            self.assertEqual(draws[-1], (0, CURL_MAX))

    def test_dsl_implicit_threaded_seed_is_not_range_checked_like_reference(self):
        # The pinned oracle's `run` command threads the render seed into step
        # params without a range check (runtime/renderer.js): `run --seed 5000`
        # exits 0 there, so the port must too.
        surface = render_dsl(CURL_PROGRAM, width=8, height=8, seed=CURL_MAX + 1)
        self.assertEqual((surface.width, surface.height), (8, 8))

    def test_dsl_implicit_threaded_seed_still_hits_the_magnitude_guard(self):
        # Skipping the declared seed range for the implicit threaded seed does
        # not skip the discrete-integer magnitude guard: the raw int coercion
        # still runs, and 2^24 names the magnitude rather than "at most 1000".
        for seed in (DISCRETE_INT_LIMIT, 2**32 - 1):
            with self.subTest(seed=seed):
                with self.assertRaisesRegex(ParameterRangeError, "magnitude below 2\\^24"):
                    render_dsl(CURL_PROGRAM, width=8, height=8, seed=seed)

    def test_dsl_explicit_out_of_range_seed_assignment_is_rejected(self):
        # Explicit assignments go through the range check, exactly like the
        # pinned oracle's DSL parser (`curl(seed: 5000)` exits 1 there).
        with self.assertRaisesRegex(ParameterRangeError, 'Parameter "seed" must be at most 1000'):
            render_dsl("search synth\ncurl(seed: 5000).write(o0)\nrender(o0)\n", width=8, height=8)

    def test_render_effect_api_rejects_out_of_range_seed(self):
        # The library entry point carries the effect-command contract: the CLI
        # threads its --seed into the effect's declared seed param and the
        # pinned oracle rejects values above the declared maximum.
        with self.assertRaisesRegex(ParameterRangeError, 'Parameter "seed" must be at most 1000'):
            render_effect("synth/curl", width=8, height=8, seed=CURL_MAX + 1)

    def test_out_of_range_non_seed_param_is_rejected(self):
        # The range check is generic over numeric parameters, mirroring the
        # pinned oracle's per-parameter min/max enforcement.
        spec = None
        for effect_id, effect in _meta()["effects"].items():
            for pname, pspec in effect["params"].items():
                if pspec.get("max") is not None and pspec["type"] in ("int", "float", "enum", "member"):
                    spec = (effect_id, pname, pspec)
                    break
            if spec:
                break
        effect_id, pname, pspec = spec
        with self.assertRaisesRegex(ParameterRangeError, f'Parameter "{pname}" must be at most'):
            render_effect(effect_id, {pname: int(pspec["max"]) + 1}, width=8, height=8)

    def test_clean_range_error_is_a_click_exception(self):
        # The CLI converts the renderer error into the reference's exit-1
        # diagnostic, not a traceback and not a usage exit code.
        self.assertTrue(issubclass(ParameterRangeError, ValueError))
        with CliRunner().isolated_filesystem():
            result = CliRunner().invoke(
                cli.main, ["generate", "synth/curl", "--width", "8", "--height", "8", "--seed", "5000"]
            )
        self.assertEqual(result.exit_code, 1)
        self.assertTrue(not isinstance(result.exception, SystemExit) or result.exception.code == 1)


class SeedBoundaryTest(unittest.TestCase):
    """Boundary cases on the declared seed range itself."""

    def test_rounding_happens_before_the_bound_check(self):
        # `_coerce` applies JS Math.round to an int param first, then compares
        # with the declared bounds: 1000.4 rounds down into range, while
        # 1000.5 rounds up to 1001 (ties toward +infinity) and is rejected.
        spec = _meta()["effects"]["synth/curl"]["params"]["seed"]
        self.assertEqual(_coerce(spec, 1000.4, "seed"), 1000)
        for value in (1000.5, 1000.6):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ParameterRangeError, 'Parameter "seed" must be at most 1000'):
                    _coerce(spec, value, "seed")

    def test_discrete_int_limit_precedes_the_declared_bound(self):
        # A seed the JS engine cannot hold in a float32 integer is rejected by
        # the 2^24 discrete-integer check before the per-effect bound is read,
        # so the diagnostic names the magnitude, not "at most 1000".
        spec = _meta()["effects"]["synth/curl"]["params"]["seed"]
        for value in (DISCRETE_INT_LIMIT, 2**32 - 1):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ParameterRangeError, "magnitude below 2\\^24"):
                    _coerce(spec, value, "seed")

    def test_dsl_seed_directive_accepts_the_full_uint32_top_and_does_not_wrap(self):
        # The header `seed` directive is a uint32 literal: 4294967295 is
        # accepted and drawn from unchanged (no signed/32-bit wrapping), and
        # one past the top is rejected rather than wrapping to 0.
        effects = _meta()["effects"]
        program = compile_dsl("search synth\nseed 4294967295\nnoise().write(o0)\nrender(o0)\n", effects)
        drawn = [step["params"]["seed"] for chain in program["chains"] for step in chain["steps"] if step["kind"] == "effect"]
        self.assertEqual(drawn, [67])
        for literal in ("4294967296", "-1", "1.5"):
            with self.subTest(literal=literal):
                with self.assertRaisesRegex(DslError, "The seed must be a whole number from 0 to 4294967295"):
                    compile_dsl(
                        f"search synth\nseed {literal}\nnoise().write(o0)\nrender(o0)\n", effects
                    )

    def test_dsl_seed_directive_ignores_leading_zeros_but_still_caps_the_value(self):
        # The directive strips leading zeros before the 10-digit / 0xFFFFFFFF
        # check, so a long zero-padded literal is the same seed, while the same
        # number of digits spelling a value past the top is rejected.
        effects = _meta()["effects"]
        drawn = {}
        for literal in ("42", "0000000000000000000000042", "0000000004294967295"):
            program = compile_dsl(
                f"search synth\nseed {literal}\nnoise().write(o0)\nrender(o0)\n", effects
            )
            drawn[literal] = [
                step["params"]["seed"]
                for chain in program["chains"]
                for step in chain["steps"]
                if step["kind"] == "effect"
            ]
        self.assertEqual(drawn["42"], drawn["0000000000000000000000042"])
        self.assertEqual(drawn["0000000004294967295"], [67])
        for literal in ("00000000004294967296", "12345678901"):
            with self.subTest(literal=literal):
                with self.assertRaisesRegex(DslError, "The seed must be a whole number from 0 to 4294967295"):
                    compile_dsl(
                        f"search synth\nseed {literal}\nnoise().write(o0)\nrender(o0)\n",
                        effects,
                    )

    def test_effects_without_a_declared_seed_param_draw_the_full_uint32_range(self):
        # Effects with no declared `seed` spec keep the historical unbounded
        # draw (1 .. 2**32 - 1); those draws are threaded, not coerced, so the
        # 2^24 discrete-int guard never fires for them and the top value still
        # renders.
        undeclared = [
            effect_id
            for effect_id, effect in sorted(_meta()["effects"].items())
            if "seed" not in effect.get("params", {})
        ]
        self.assertTrue(undeclared)
        real_randint = cli.random.randint
        draws = []

        def spy(low, high):
            draws.append((low, high))
            return real_randint(low, high)

        runner = CliRunner()
        with mock.patch.object(cli.random, "randint", spy):
            for effect_id in undeclared:
                with self.subTest(effect_id=effect_id):
                    cli._draw_seed(effect_id)
                    self.assertEqual(draws[-1], (1, cli.MAX_SEED_VALUE))
            # The draw only stays reachable because nothing coerces it at the
            # render boundary: an explicit seed threaded the same way renders at
            # both ends of the uint32 range instead of hitting the 2^24 guard.
            top = undeclared[0]
            for seed in ("0", str(cli.MAX_SEED_VALUE)):
                with self.subTest(seed=seed), runner.isolated_filesystem():
                    result = runner.invoke(
                        cli.main,
                        ["generate", top, "--width", "8", "--height", "8", "--seed", seed, "--filename", "out.png"],
                    )
                    self.assertEqual(result.exit_code, 0, (top, seed, result.output))

    def test_param_seed_shares_the_rounding_and_bound_contract_of_the_seed_flag(self):
        # `--param seed=VALUE` reaches the same `_coerce` as `--seed`, so a
        # rounding-up tie is rejected there too and string forms resolve the
        # same way.
        runner = CliRunner()
        for param, exit_code in (("seed=1000.5", 1), ("seed=1_000", 0), ("seed=+5", 0), ("seed= 1000 ", 0)):
            with self.subTest(param=param), runner.isolated_filesystem():
                result = runner.invoke(
                    cli.main,
                    ["generate", "synth/curl", "--width", "8", "--height", "8", "--param", param, "--filename", "out.png"],
                )
                self.assertEqual(result.exit_code, exit_code, (param, result.output))
                if exit_code:
                    self.assertIn('Parameter "seed" must be at most 1000', result.output)

    def test_every_declared_seed_draw_bound_is_a_closed_interval(self):
        # `_draw_seed` draws an inclusive `randint(low, high)`; every declared
        # spec therefore has low <= high, including the specs whose max is a
        # whole-valued float (0.0..1000.0).
        for effect_id, spec in sorted(_declared_seed_specs().items()):
            low, high = _declared_draw_bounds(spec)
            with self.subTest(effect_id=effect_id):
                self.assertLessEqual(low, high)
                self.assertGreaterEqual(low, int(spec.get("min") if spec.get("min") is not None else 1))


if __name__ == "__main__":
    unittest.main()
