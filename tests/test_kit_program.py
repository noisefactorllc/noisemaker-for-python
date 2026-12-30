"""End-to-end test for the export kit entry point (`export-kit/kit/run.py`).

The real `run.py` is executed in a subprocess with `src/` on PYTHONPATH, so the
kit's own vendored `engine/` is not used: the program is rendered by the code
this checkout ships. Outputs go to a TemporaryDirectory outside the checkout.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.iteration import compute_iteration_groups
from noisemaker_cpu.png import decode_png
from noisemaker_cpu.renderer import ParameterRangeError, _coerce, _meta

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "export-kit" / "kit.config.json"
RUN_PY = ROOT / "export-kit" / "kit" / "run.py"

PROGRAM = 'search synth\nmigration 12\nsolid(color: #00ff00, _id: "paint").write(o0)\nrender(o0)\n'
UNSUPPORTED_SHADERS = "search synth\nshaders 99\nsolid().write(o0)\nrender(o0)\n"

FLAGS = ("--width", "2", "--height", "2", "--output", "art.png")


def _program_name():
    """The file name the export kit injects the program into."""
    return json.loads(CONFIG.read_text(encoding="utf-8"))["inject"]["target"]


def _render(directory, name, source, flags=FLAGS):
    (directory / name).write_text(source, encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run(
        [sys.executable, str(RUN_PY), str(directory / name), *flags],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
    )


PERLIN = 'search synth\nperlin(_id: "hero", octaves: %s).write(o0)\nrender(o0)\n'


class _StopBeforeRaster(Exception):
    """Sentinel: the kit reached the render entry point; no pixels were evaluated."""

    def __init__(self, plan):
        super().__init__("stopped before rasterization")
        self.plan = plan


class KitProgramTest(unittest.TestCase):
    def test_labelled_perlin_fractional_octaves_round_to_three(self):
        name = _program_name()
        count = 8
        flags = ("--width", str(count), "--height", str(count), "--output", "art.png")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            result = _render(directory, name, PERLIN % "2.5", flags)
            self.assertEqual(result.returncode, 0, result.stderr)

            plan = compile_dsl(PERLIN % "2.5", _meta()["effects"])
            self.assertEqual(plan["diagnostics"], [])
            steps = [step for step in plan["chains"][0]["steps"] if step["kind"] == "effect"]
            self.assertEqual(len(steps), 1)
            step = steps[0]
            self.assertEqual(step["state_key"], "id_hero@synth.perlin")
            self.assertEqual(plan["elementKeys"]["hero"], {"op": "synth.perlin", "key": "id_hero@synth.perlin"})
            self.assertEqual(_coerce(_meta()["effects"]["synth/perlin"]["params"]["octaves"], step["params"]["octaves"]), 3)

            fractional = (directory / "art.png").read_bytes()
            for label in ("3", "2"):
                written = _render(directory, name, PERLIN % label, flags)
                self.assertEqual(written.returncode, 0, written.stderr)
                (directory / ("art-%s.png" % label)).write_bytes((directory / "art.png").read_bytes())
            three = decode_png((directory / "art-3.png").read_bytes())
            two = decode_png((directory / "art-2.png").read_bytes())
            self.assertEqual(fractional, (directory / "art-3.png").read_bytes())
            self.assertNotEqual(fractional, (directory / "art-2.png").read_bytes())
            two_pixels = np.frombuffer(two.to_rgba8(), dtype=np.uint8).reshape(-1, 4)
            self.assertGreater(len(set(map(tuple, two_pixels.tolist()))), 1, "explicit 2 must not be degenerate")
            self.assertEqual((three.width, three.height), (count, count))

    def test_program_renders_2x2_green_png(self):
        name = _program_name()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            result = _render(directory, name, PROGRAM)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("art.png", result.stdout)
            output = directory / "art.png"
            self.assertTrue(output.is_file())
            surface = decode_png(output.read_bytes())
            self.assertEqual((surface.width, surface.height), (2, 2))
            pixels = np.frombuffer(surface.to_rgba8(), dtype=np.uint8).reshape(-1, 4)
            self.assertEqual(pixels.shape, (4, 4))
            self.assertEqual(pixels.tolist(), [[0, 255, 0, 255]] * 4)

    def test_particle_program_keeps_its_seed(self):
        name = _program_name()

        source = (
            'search synth, points, render\n'
            'seed 7\n'
            'noise().pointsEmit(_id: "emit").life().pointsRender().write(o0)\n'
            'render(o0)\n'
        )
        received = []

        def stop_before_raster(text, **options):
            received.append(text)
            raise _StopBeforeRaster(compile_dsl(text, _meta()["effects"]))

        # Load the real kit entry point and swap only its `render_dsl` entry for
        # a callback that compiles the source it received with the real compiler
        # and stops before rasterization. Loading run.py prepends its vendored
        # `engine/` to `sys.path`; the patch below restores the original list
        # afterwards, so the engine entry is removed again and `compile_dsl`
        # stays this checkout's implementation.
        spec = importlib.util.spec_from_file_location("kit_run_program_test", RUN_PY)
        self.assertIsNotNone(spec, RUN_PY)
        kit_run = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "path", list(sys.path)):
            spec.loader.exec_module(kit_run)
        self.assertTrue(callable(kit_run.main), "the kit module must define main")
        self.assertTrue(callable(kit_run.render_dsl), "the kit must import the render entry point")

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            injected = directory / name
            injected.write_text(source, encoding="utf-8")
            text = injected.read_text(encoding="utf-8")
            with mock.patch.object(kit_run, "render_dsl", stop_before_raster):
                with self.assertRaises(_StopBeforeRaster) as stopped:
                    kit_run.main([str(directory / name), "--output", str(directory / "art.png")])
            self.assertFalse((directory / "art.png").exists())

        # The kit handed the file's own text to the render entry point.
        self.assertEqual(received, [text])
        self.assertEqual(text, source)
        plan = stopped.exception.plan

        self.assertEqual(plan["diagnostics"], [])
        self.assertEqual([step["kind"] for step in plan["chains"][0]["steps"]], ["effect"] * 4 + ["write"])
        steps = plan["chains"][0]["steps"]

        # The `seed 7` program-level seed is derived to 8 for the synth step.
        synth, emitter, life, points_render = steps[:4]
        self.assertEqual(synth["effect_id"], "synth/noise")
        self.assertEqual(synth["params"]["seed"], 8)

        # The labelled emitter keeps its label through to the compiler handoff.
        self.assertEqual(emitter["effect_id"], "render/pointsEmit")
        self.assertEqual(emitter["element_id"], "emit")
        self.assertEqual(emitter["state_key"], "id_emit@render.pointsEmit")
        self.assertEqual(
            plan["elementKeys"],
            {"emit": {"op": "render.pointsEmit", "key": "id_emit@render.pointsEmit"}},
        )

        # The emitter owns the particle group, and the consumers link to it.
        effects = _meta()["effects"]
        groups = compute_iteration_groups(steps, effects)
        group = next(entry for entry in groups if entry["iterated"])
        owner = next(step for step in group["steps"] if effects[step["effect_id"]].get("iterated"))
        self.assertEqual(owner["effect_id"], "render/pointsEmit")
        self.assertEqual(owner["state_key"], "id_emit@render.pointsEmit")
        self.assertEqual(owner["element_id"], "emit")
        self.assertIn(life, group["steps"])
        self.assertIn(points_render, group["steps"])
        self.assertEqual(steps[4]["kind"], "write")
        self.assertEqual(steps[4]["surface"], "o0")

    def test_fractional_octaves_round_half_away_from_zero_at_the_bounds(self):
        name = _program_name()
        count = 8
        flags = ("--width", str(count), "--height", str(count), "--output", "art.png")
        octaves = _meta()["effects"]["synth/perlin"]["params"]["octaves"]
        # 6.49 rounds into range; 6.5 is an exact half tie that JS Math.round
        # takes to 7, one past the declared max, so it must be refused -- not
        # silently clamped to 6 and not rendered. The source spellings pin the
        # text->double step too: "6.4999999999999999" parses to exactly 6.5, so
        # the tie is decided after parsing, not by the digits that were written.
        for label, expected in (("6.49", 6), ("6.499999999999", 6), ("2.5000001", 3), ("0.5", 1)):
            self.assertEqual(_coerce(octaves, float(label), "octaves"), expected, label)
        # "6.4999999999999999" is lexically below 6.5 but rounds to the double
        # 6.5, so the tie (and the refusal) is decided after text->double, not
        # by the digits that were written.
        self.assertEqual(float("6.4999999999999999"), 6.5)
        with self.assertRaises(ParameterRangeError):
            _coerce(octaves, float("6.4999999999999999"), "octaves")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            accepted = _render(directory, name, PERLIN % "6.49", flags)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            self.assertTrue((directory / "art.png").is_file())
            (directory / "art.png").unlink()
            refused = _render(directory, name, PERLIN % "6.5", flags)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn('Parameter "octaves" must be at most 6', refused.stderr)
            self.assertFalse((directory / "art.png").exists())
            # 0.5 rounds *up* to 1 rather than Python's round(0.5) == 0, so the
            # floor is met by rounding, not by clamping; 0.49 rounds to 0 and is
            # below min.
            low = _render(directory, name, PERLIN % "0.49", flags)
            self.assertNotEqual(low.returncode, 0)
            self.assertIn('Parameter "octaves" must be at least 1', low.stderr)
            self.assertFalse((directory / "art.png").exists())

    def test_negative_half_tie_still_fails_the_lower_bound(self):
        # The mirror tie: JS Math.round(-0.5) is -0, so rounding cannot rescue
        # the lower bound from below, unlike the +0.5 tie.
        octaves = _meta()["effects"]["synth/perlin"]["params"]["octaves"]
        self.assertEqual(_coerce(octaves, 0.5, "octaves"), 1)
        for value in (-0.5, 0.0, -0.49):
            with self.assertRaises(ParameterRangeError) as raised:
                _coerce(octaves, value, "octaves")
            self.assertIn('Parameter "octaves" must be at least 1', str(raised.exception))

    def test_unsupported_shaders_edition_fails_without_output(self):
        name = _program_name()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            result = _render(directory, name, UNSUPPORTED_SHADERS)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("shaders version '99'", result.stderr)
            self.assertFalse((directory / "art.png").exists())


if __name__ == "__main__":
    unittest.main()
