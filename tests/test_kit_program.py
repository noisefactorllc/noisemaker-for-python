"""End-to-end test for the export kit entry point (`export-kit/kit/run.py`).

The real `run.py` is executed in a subprocess with `src/` on PYTHONPATH, so the
kit's own vendored `engine/` is not used: the program is rendered by the code
this checkout ships. Outputs go to a TemporaryDirectory outside the checkout.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from noisemaker_cpu.png import decode_png

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "export-kit" / "kit.config.json"
RUN_PY = ROOT / "export-kit" / "kit" / "run.py"

PROGRAM = 'search synth\nmigration 12\nsolid(color: #00ff00, _id: "paint").write(o0)\nrender(o0)\n'
UNSUPPORTED_SHADERS = "search synth\nshaders 99\nsolid().write(o0)\nrender(o0)\n"

FLAGS = ("--width", "2", "--height", "2", "--output", "art.png")


def _program_name():
    """The file name the export kit injects the program into."""
    return json.loads(CONFIG.read_text(encoding="utf-8"))["inject"]["target"]


def _render(directory, name, source):
    (directory / name).write_text(source, encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run(
        [sys.executable, str(RUN_PY), str(directory / name), *FLAGS],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
    )


class KitProgramTest(unittest.TestCase):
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
