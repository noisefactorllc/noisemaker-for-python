"""The `generate`/`apply`/`animate`/`run` commands and their shared prologue.

Written against stdlib `unittest` so the documented
`python3 -m unittest tests/test_cli.py` command really runs them; the earlier
pytest-function form (module-level `import pytest`, `monkeypatch` fixtures)
raised ModuleNotFoundError at import time in a plain interpreter, which made
the suite uncollectable rather than green.
"""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import click
from click.testing import CliRunner

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu import cli
from noisemaker_cpu.png import decode_png
from noisemaker_cpu.renderer import _meta

FIXTURES = Path(__file__).parent / "data" / "reactive-mesh-oracle"


def run(*args):
    return CliRunner().invoke(cli.main, list(args))


def _png(path):
    with open(path, "rb") as handle:
        return decode_png(handle.read())


class CliTest(unittest.TestCase):
    def test_help_and_version(self):
        self.assertEqual(run("--help").exit_code, 0)
        version = run("--version")
        self.assertEqual(version.exit_code, 0)
        self.assertIn("noisemaker-py", version.output)
        for cmd in ("generate", "apply", "animate"):
            self.assertEqual(run(cmd, "--help").exit_code, 0)

    def test_parse_params_ok_and_error(self):
        # value keeps trailing '='
        self.assertEqual(cli._parse_params(("a=1", "b=x=y")), {"a": "1", "b": "x=y"})
        with self.assertRaises(click.BadParameter):
            cli._parse_params(("nokey",))

    def test_resolve_effect_unknown(self):
        with self.assertRaises(click.BadParameter):
            cli._resolve_effect("no/such/effect")

    def test_resolve_single_effect_command_rejects_typed_volume_effect(self):
        with self.assertRaisesRegex(click.BadParameter, "DSL run command"):
            cli._resolve_effect("synth3d/noise3d", "generator")

    def test_resolve_random_is_partitioned_by_kind(self):
        effects = _meta()["effects"]
        for _ in range(25):
            self.assertEqual(effects[cli._resolve_effect("random", "generator")]["kind"], "generator")
            self.assertEqual(effects[cli._resolve_effect("random", "filter")]["kind"], "filter")

    def test_resolve_random_excludes_non_image_iterated_and_external_texture_effects(self):
        effects = _meta()["effects"]
        captured = []

        def choose(pool):
            captured.extend(pool)
            return pool[0]

        with mock.patch.object(cli.random, "choice", choose):
            cli._resolve_effect("random", "generator")
            cli._resolve_effect("random", "filter")

        self.assertTrue(captured)
        self.assertTrue(all(effects[i].get("domain", "image") == "image" for i in captured))
        self.assertTrue(all(not effects[i].get("iterated") for i in captured))
        self.assertTrue(all(not effects[i].get("externalTexture") for i in captured))
        # External-input effects (reactive synth/roll|scope|spectrum, mesh
        # render/meshLoader|meshRender) are excluded too: the CLI binds no
        # MIDI, audio or mesh input, so a random pick would show silent-input
        # or empty-mesh output.
        self.assertFalse(set(captured) & set(cli.EXTERNAL_INPUT_EFFECT_IDS))
        # Catalog drift guard: the reactive/mesh effects are catalog members
        # now, so the exclusion is live.
        self.assertTrue(set(cli.EXTERNAL_INPUT_EFFECT_IDS) <= set(effects))

    def test_run_renders_every_external_input_effect(self):
        """The pipeline binds zero MIDI/audio state and creates mesh0 as
        zero-filled textures, so `run` renders every external-input effect
        with no fixture bound."""
        with CliRunner().isolated_filesystem():
            for name in (
                "synth__roll",
                "synth__scope",
                "synth__spectrum",
                "render__meshLoader",
                "render__meshRender",
            ):
                result = CliRunner().invoke(
                    cli.main,
                    ["run", "--width", "8", "--height", "8", "--filename", "out.png"],
                    input=(FIXTURES / f"{name}.dsl").read_text(),
                )
                self.assertEqual(result.exit_code, 0, f"{name}: {result.output}")
                self.assertEqual(_png("out.png").width, 8)

    def test_generate_writes_a_png(self):
        with CliRunner().isolated_filesystem():
            result = run(
                "generate", "synth/curl", "--width", "8", "--height", "8", "--seed", "1", "--filename", "out.png"
            )
            self.assertEqual(result.exit_code, 0, result.output)
            surface = _png("out.png")
            self.assertEqual((surface.width, surface.height), (8, 8))

    def test_generate_creates_missing_output_dirs(self):
        with CliRunner().isolated_filesystem():
            result = run("generate", "synth/solid", "--width", "4", "--height", "4", "--filename", "a/b/out.png")
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue(os.path.exists("a/b/out.png"))

    def test_generate_random_picks_a_generator(self):
        with CliRunner().isolated_filesystem():
            result = run(
                "generate", "random", "--width", "8", "--height", "8", "--seed", "1", "--filename", "r.png"
            )
            self.assertEqual(result.exit_code, 0, result.output)
            chosen = result.output.splitlines()[0]  # first echo line is the effect id
            self.assertEqual(_meta()["effects"][chosen]["kind"], "generator")

    def test_generate_param_vec_and_color(self):
        with CliRunner().isolated_filesystem():
            result = run(
                "generate", "synth/solid", "--param", "color=#f30", "--width", "4", "--height", "4",
                "--filename", "c.png",
            )
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(list(_png("c.png").to_rgba8()[:3]), [0xFF, 0x33, 0x00])

    def test_apply_renders_at_input_dimensions(self):
        with CliRunner().isolated_filesystem():
            run(
                "generate", "synth/curl", "--width", "12", "--height", "10", "--seed", "1",
                "--filename", "in.png",
            )
            result = run("apply", "filter/invert", "in.png", "--filename", "out.png")
            self.assertEqual(result.exit_code, 0, result.output)
            surface = _png("out.png")
            self.assertEqual((surface.width, surface.height), (12, 10))

    def test_animate_writes_frames(self):
        with CliRunner().isolated_filesystem():
            result = run(
                "animate", "synth/curl", "--width", "8", "--height", "8", "--frame-count", "3",
                "--seed", "1", "--save-frames", "frames", "--filename", "a.mp4",
            )
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue(os.path.exists("frames/frame_0000.png"))
            self.assertTrue(os.path.exists("frames/frame_0002.png"))

    def test_animate_without_ffmpeg_gives_clean_error(self):
        with mock.patch.object(cli.shutil, "which", lambda _name: None):
            with CliRunner().isolated_filesystem():
                result = run(
                    "animate", "synth/curl", "--width", "8", "--height", "8", "--frame-count", "2",
                    "--seed", "1",
                )
                self.assertNotEqual(result.exit_code, 0)
                self.assertIn("ffmpeg not found", result.output)

    def test_error_paths(self):
        self.assertIn("Unknown effect", run("generate", "no/such").output)
        self.assertNotEqual(run("generate", "synth/curl", "--param", "nokey").exit_code, 0)
        self.assertNotEqual(run("apply", "filter/invert", "does-not-exist.png").exit_code, 0)
        # POSITIVE IntRange
        self.assertNotEqual(run("generate", "synth/curl", "--width", "0").exit_code, 0)

    def test_generate_explicit_seed_boundary_matches_declared_range(self):
        """`--seed` is validated against the effect's declared seed range before
        rendering: the declared maximum is accepted and the next value is
        refused with the parameter-named diagnostic, not a render failure."""
        spec = _meta()["effects"]["synth/curl"]["params"]["seed"]
        top = int(spec["max"])
        with CliRunner().isolated_filesystem():
            at_max = run(
                "generate", "synth/curl", "--width", "4", "--height", "4", "--seed", str(top),
                "--filename", "ok.png",
            )
            self.assertEqual(at_max.exit_code, 0, at_max.output)
            self.assertTrue(os.path.exists("ok.png"))

            over = run(
                "generate", "synth/curl", "--width", "4", "--height", "4", "--seed", str(top + 1),
                "--filename", "over.png",
            )
            self.assertNotEqual(over.exit_code, 0)
            self.assertIn(f'Parameter "seed" must be at most {top}', over.output)
            self.assertFalse(os.path.exists("over.png"))

            below = run(
                "generate", "synth/curl", "--width", "4", "--height", "4", "--seed", str(int(spec["min"]) - 1),
                "--filename", "below.png",
            )
            self.assertNotEqual(below.exit_code, 0)
            self.assertIn(f'Parameter "seed" must be at least {int(spec["min"])}', below.output)

    def test_unseeded_draw_stays_inside_the_declared_seed_range(self):
        """A seedless run draws a seed inside the declared range, so the draw's
        own upper bound must be renderable rather than refused post-hoc."""
        spec = _meta()["effects"]["synth/curl"]["params"]["seed"]
        draws = []

        def draw(low, high):
            draws.append((low, high))
            return high

        with mock.patch.object(cli.random, "randint", draw):
            with CliRunner().isolated_filesystem():
                result = run("generate", "synth/curl", "--width", "4", "--height", "4", "--filename", "d.png")
                self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(draws, [(int(spec["min"]), int(spec["max"]))])

    def test_run_reads_dsl_from_stdin(self):
        program = "search synth\nsolid(color: #336699).write(o0)\nrender(o0)\n"
        with CliRunner().isolated_filesystem():
            result = CliRunner().invoke(
                cli.main, ["run", "--width", "8", "--height", "8", "--filename", "out.png"], input=program
            )
            self.assertEqual(result.exit_code, 0, result.output)
            surface = _png("out.png")
            self.assertEqual((surface.width, surface.height), (8, 8))
            self.assertEqual(list(surface.to_rgba8()[:4]), [0x33, 0x66, 0x99, 0xFF])

    def test_run_chain_and_dsl_errors(self):
        with CliRunner().isolated_filesystem():
            chain = "search synth, filter\nnoise(seed: 3).vignette().write(o0)\nrender(o0)\n"
            self.assertEqual(
                CliRunner().invoke(cli.main, ["run", "--width", "8", "--height", "8"], input=chain).exit_code, 0
            )
            # A program with no `search` directive is a DSL error and exits non-zero.
            bad = CliRunner().invoke(cli.main, ["run"], input="solid().write(o0)\nrender(o0)\n")
            self.assertNotEqual(bad.exit_code, 0)


if __name__ == "__main__":
    unittest.main()
