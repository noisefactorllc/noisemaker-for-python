"""Fractal precision receipts: pinned SHA-256 digests of the rendered fractal.

Written against stdlib `unittest` so the documented
`python3 -m unittest tests/test_fractal_precision.py` command really runs them;
the earlier pytest-parametrize form collected nothing without pytest installed.

Each case renders 64x64 (or 64x48) at seed 1, time 0.25 and hashes the RGBA8
output. Off-by-one drift in iteration counts, palette rotation/repeat/cycle, or
the `mode`/`colorMode` branches changes these digests, so the table doubles as a
regression fence around the fractal kernel's transform and color paths.
"""

import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.renderer import ParameterRangeError, render_dsl

JULIA_CASES = [
    ("mode: 1", "24018d442f1d6b0a85c5be185ab3db36dc03248c34e395e24397fa6ea3fb6e2a"),
    ("rotation: 30, iterations: 10, mode: 1", "8c9c0986069bd7859352ece912640cc9d8ec8292b559ebc3f5adde52281a5bcc"),
    ("rotation: 30, iterations: 10", "8c7c7406e5039802b2266d64ae43f477b128e16bb4d2c95f18e1b7f1b5825f97"),
]

TRANSFORM_AND_COLOR_CASES = [
    (
        "mode: 1, zoomAmt: 37, centerX: 21, centerY: -13, rotation: 30",
        "7f76779a52884cfd3756498f85fee20e5b5e94857b6108490d9ea208c1f66525",
    ),
    (
        "mode: 1, speed: 37, offsetX: 14, offsetY: -18, iterations: 37",
        "8f8747044ec4da6cb9bc6b1acc9c7e0585417e7089b1e3bb92215b0ae2fc80e6",
    ),
    (
        "palette: 0, mode: 1, colorMode: 4, paletteMode: 0, rotatePalette: 17, repeatPalette: 3, cyclePalette: 1",
        "a3e25f1890ba99bf2db689212ca47849bf404a3b68a336b259b181464c207212",
    ),
    (
        "palette: 0, mode: 1, colorMode: 4, paletteMode: 1, rotatePalette: 17, repeatPalette: 3, cyclePalette: -1",
        "9b260681eddc66d11f07d147e0901264d316091c4cb40c36b48d86e9c31ddc3c",
    ),
    (
        "palette: 0, mode: 1, colorMode: 4, paletteMode: 2, rotatePalette: 17, repeatPalette: 3",
        "f7218d4abacc5e3fa686ae9c51a963e22aeb9f4afe29a9fed717a65394785bd8",
    ),
    (
        "mode: 1, colorMode: 6, hueRange: 37, levels: 8",
        "e2dfeb5f154fa4419315e0fde072e2281a80c18601c378344ec19c9919bfe42d",
    ),
    (
        "mode: 1, bgAlpha: 37, cutoff: 10",
        "41814d5b3e4af2843d502c2ec4e55dee8af4db814134871e2dc58e1297220a71",
    ),
    (
        "type: 1, mode: 1, colorMode: 4, levels: 8",
        "67717df7951ff4670ebeb9a95a3b4e664e194a54d508e7d5a10a7cd7d622cbfc",
    ),
    (
        "type: 2, mode: 1, speed: 12, colorMode: 6",
        "5af302190e284252afe453372db1480e09d319e56464d321059fff845aa98336",
    ),
]


def _digest(params, width, height):
    source = f"search classicNoisedeck\nfractal({params}).write(o0)\nrender(o0)"
    result = render_dsl(source, width=width, height=height, seed=1, time=0.25)
    return hashlib.sha256(result.to_rgba8()).hexdigest()


class FractalPrecisionTest(unittest.TestCase):
    def test_fractal_julia_matches_cpu_precision_receipts(self):
        for params, expected in JULIA_CASES:
            with self.subTest(params=params):
                self.assertEqual(_digest(params, 64, 64), expected)

    def test_fractal_transform_and_color_matches_cpu(self):
        for params, expected in TRANSFORM_AND_COLOR_CASES:
            with self.subTest(params=params):
                self.assertEqual(_digest(params, 64, 48), expected)

    def test_omitted_iterations_renders_at_the_documented_default(self):
        # metadata.json pins `iterations` default = max = 50, so the bare
        # `mode: 1` receipt above is the 50-iteration render. Without this the
        # default could drift (e.g. to 0) and the receipt would be read as a
        # different program.
        self.assertEqual(_digest("mode: 1", 64, 64), _digest("iterations: 50, mode: 1", 64, 64))

    def test_iterations_and_levels_bounds_are_enforced_at_the_edges(self):
        # The documented ranges are 1..50 (iterations) and 0..32 (levels): the
        # inclusive upper bound must render and one step past it must reject.
        for params in ("iterations: 1, mode: 1", "iterations: 50, mode: 1", "levels: 32, mode: 1"):
            with self.subTest(accepted=params):
                self.assertRegex(_digest(params, 16, 16), r"^[0-9a-f]{64}$")
        for params, message in (
            ("iterations: 0", 'Parameter "iterations" must be at least 1'),
            ("iterations: 51", 'Parameter "iterations" must be at most 50'),
            ("levels: 33", 'Parameter "levels" must be at most 32'),
        ):
            with self.subTest(rejected=params):
                with self.assertRaisesRegex(ParameterRangeError, message):
                    _digest(params, 16, 16)


if __name__ == "__main__":
    unittest.main()
