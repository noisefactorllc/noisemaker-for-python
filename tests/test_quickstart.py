"""Regression: the README quick start gives a practical
first result. Every quick-start generate example states its expected one-CPU
render time in its own comment block, the CLI's silent wait is documented,
and a fast seeded alternative renders a nondegenerate PNG in under 60 s on
one CPU. The fast alternative is executed exactly as the README writes it,
pinned to a single core when the platform allows.
"""

import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, SRC_DIR)

from noisemaker_cpu.png import decode_png

try:  # pytest only carries the gate markers; the cases themselves are unittest
    import pytest
except ImportError:  # pragma: no cover - plain interpreter without pytest
    pytest = None


def _gate_mark(name):
    """Attach a pytest gate marker when pytest is importable, else a no-op.

    The timed render is marked `slow`, so `pytest -m "not slow and not oracle"`
    deselects it in the push gate instead of skipping it (that gate rejects any
    skipped case), and the weekly full run still executes it. `python3 -m
    unittest` reads no marks, so a plain interpreter runs every case.
    """
    if pytest is None:
        return lambda item: item
    return getattr(pytest.mark, name)


README = Path(__file__).resolve().parents[1] / "README.md"
FAST_COMMAND_BUDGET_SECONDS = 60


def _render_section() -> str:
    text = README.read_text()
    match = re.search(r"^## Render an effect\n(.*?)(?=^## )", text, re.S | re.M)
    assert match, "README has no '## Render an effect' section"
    return match.group(1)


def _command_blocks(section: str) -> list[tuple[str, list[str]]]:
    """Each `noisemaker-py generate ...` line as (its comment block, argv). The
    comment block directly above a command is the one describing it; comments
    reset on any blank, prose, or non-generate command line, so a time note
    asserted here belongs to that exact example."""
    blocks = []
    comments: list[str] = []
    for raw in section.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            comments.append(line.lstrip("#").strip())
        elif line.startswith("noisemaker-py generate "):
            blocks.append((" ".join(comments), shlex.split(line)))
            comments = []
        else:
            comments = []
    return blocks


def _fast_block(blocks: list[tuple[str, list[str]]]) -> tuple[str, list[str]]:
    seeded = [block for block in blocks if "--seed" in block[1]]
    assert len(seeded) == 1, f"expected exactly one explicitly seeded generate example, got {[b[1] for b in seeded]}"
    return seeded[0]


def _full_size_block(blocks: list[tuple[str, list[str]]]) -> tuple[str, list[str]]:
    full = [block for block in blocks if "--width" in block[1] and "--height" in block[1] and "512" in block[1]]
    assert len(full) == 1, f"expected the 512x512 example, got {[b[1] for b in full]}"
    return full[0]


class QuickstartDocTests(unittest.TestCase):
    def test_each_generate_example_states_its_expected_render_time_and_the_silent_wait(self):
        blocks = _command_blocks(_render_section())
        fast_comments, _ = _fast_block(blocks)
        full_comments, _ = _full_size_block(blocks)

        # Criterion 1: every quick-start generate example states its expected
        # render time on one CPU core, bound to that example's own comment block.
        # The full-size 512x512 example states its time in minutes ...
        self.assertIsNotNone(
            re.search(r"512\s*x\s*512", full_comments), "the 512x512 time note does not name the example's size"
        )
        self.assertIsNotNone(
            re.search(r"\bminutes\b", full_comments, re.I), "the 512x512 example does not state its render time"
        )
        # ... and the fast first example states a sub-minute seconds figure.
        match = re.search(r"~\s*(\d+)\s*s\b", fast_comments)
        self.assertIsNotNone(match, "the fast first example does not state its expected render time in seconds")
        self.assertLess(
            int(match.group(1)), FAST_COMMAND_BUDGET_SECONDS, "the fast example's stated time is not sub-minute"
        )
        self.assertTrue(
            "one CPU core" in fast_comments and "one CPU core" in full_comments,
            "the stated times must be qualified as one-CPU-core times",
        )

        # Criterion 3 alternative: the README documents the CLI's silent wait (the
        # CLI prints nothing between the effect id and the finished file).
        self.assertIsNotNone(
            re.search(r"nothing (?:more )?until", full_comments, re.I), "the silent wait is not documented"
        )

    def test_fast_first_render_alternative_is_seeded_and_small(self):
        _, argv = _fast_block(_command_blocks(_render_section()))
        width = int(argv[argv.index("--width") + 1])
        height = int(argv[argv.index("--height") + 1])
        seed = int(argv[argv.index("--seed") + 1])
        # Boundary: the declared seed range is inclusive at both ends, and 48x48
        # is the largest canvas this example may use.
        self.assertLessEqual(width * height, 48 * 48, f"fast alternative {width}x{height} is not a fast first render")
        self.assertGreaterEqual(seed, 0, "fast alternative's seed must be inside the effect's declared range")
        self.assertLessEqual(seed, 1000, "fast alternative's seed must be inside the effect's declared range")


def _pin_to_one_cpu():
    """preexec callback pinning the child to a single core (Linux); None elsewhere."""
    if not hasattr(os, "sched_setaffinity"):
        return None
    allowed = sorted(os.sched_getaffinity(0))

    def _pin():
        os.sched_setaffinity(0, {allowed[0]})

    return _pin


class QuickstartRenderTests(unittest.TestCase):
    @_gate_mark("slow")
    def test_fast_first_render_produces_nondegenerate_png_under_60s(self):
        _, argv = _fast_block(_command_blocks(_render_section()))
        # Run the README line exactly as written, through the same entry point a
        # plain source checkout can execute (`python -m`). --filename goes into
        # a temporary directory.
        self.assertEqual(argv[0], "noisemaker-py")
        self.assertIn("--filename", argv, "the fast alternative must name its output file")
        out_name = argv[argv.index("--filename") + 1]
        command = [sys.executable, "-m", "noisemaker_cpu.cli", *argv[1:]]
        # The child `python -m` starts from a fresh sys.path (the temp cwd, not
        # this test process's sys.path entry), so the source tree must be handed
        # over explicitly; without it the CLI is unimportable and the test
        # fails on ModuleNotFoundError rather than on the render.
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [SRC_DIR, *([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])]
        )

        with tempfile.TemporaryDirectory() as tmp:
            started = time.monotonic()
            completed = subprocess.run(
                command,
                cwd=tmp,
                env=env,
                preexec_fn=_pin_to_one_cpu(),
                timeout=FAST_COMMAND_BUDGET_SECONDS + 30,
                capture_output=True,
                text=True,
            )
            elapsed = time.monotonic() - started
            self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
            self.assertLess(
                elapsed,
                FAST_COMMAND_BUDGET_SECONDS,
                f"fast first render took {elapsed:.1f}s (budget {FAST_COMMAND_BUDGET_SECONDS}s)",
            )
            out_path = Path(tmp) / out_name
            self.assertTrue(out_path.is_file(), f"no PNG written to {out_path}")
            surface = decode_png(out_path.read_bytes())
        distinct = len(set(bytes(surface.data)))
        # Nondegenerate: the unseeded all-white failure mode rendered
        # exactly one distinct pixel value; a real synth/curl render varies.
        self.assertGreater(distinct, 8, f"fast first render is degenerate: {distinct} distinct pixel values")


if __name__ == "__main__":
    unittest.main()