"""Node-free acceptance: byte-compares the Python port against the
committed oracle fixtures.

tests/data/feedback-oracle/ holds fixtures rendered by the pinned CPU oracle
(noisemaker-for-cpu checkout at HEAD 38b5fe1070c2dac2f33094c434f36f75656838fc,
pinned upstream 74aae7c5dd3a641a74131651a82104897d57e2dc): for every recorded
case the oracle CLI's PNG artifact
(provenance), its decoded RGBA8 bytes, and the raw output-surface float32 bytes
(rgba16f leg, which catches sub-8-bit divergences), plus manifest.json binding
each file's sha256, the exact program/size/seed/time of every case, and the
oracle revision. Coverage: 8 four-component alpha controls x sizes
16x16/24x13/33x17/7x64; the originally reported feedback program
(noise(seed: 1, ridges: true).feedback(iterationCount: 1)); a feedback matrix
with mix 40 over iterationCount 1-5, seeds 1-3, times 0.0-0.75, sizes
8x8-32x16; and two control pairs asserting the oracle output is
harness-seed-sensitive and feedback-stateful (so duplicated evidence cannot
pass).

This test re-renders the Python side and requires byte equality on both legs --
no node, no sibling checkout. An auditor can likewise re-render any case with
the Python CLI and byte-compare against the committed oracle fixtures.

Written against stdlib `unittest`: the documented
`python3 -m unittest tests/test_feedback_oracle_fixtures.py` command runs the
cases without pytest installed (the earlier pytest-parametrize form did not).
"""

import hashlib
import json
import os
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.png import SIGNATURE, decode_png
from noisemaker_cpu.renderer import render_dsl

FIXTURES = Path(__file__).parent / "data" / "feedback-oracle"
MANIFEST = FIXTURES / "manifest.json"
ORACLE_HEAD = "38b5fe1070c2dac2f33094c434f36f75656838fc"
PINNED_UPSTREAM = "74aae7c5dd3a641a74131651a82104897d57e2dc"

CASES = json.loads(MANIFEST.read_text(encoding="utf-8"))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _chunk(chunk_type: str, data: bytes = b"") -> bytes:
    body = chunk_type.encode("ascii") + data
    return len(data).to_bytes(4, "big") + body + (zlib.crc32(body) & 0xFFFFFFFF).to_bytes(4, "big")


def _png(width: int, height: int, scanlines: bytes) -> bytes:
    # Local builder (encode_png only ever emits filter 0) so the decoder legs the
    # oracle PNGs rely on can be exercised directly.
    ihdr = bytearray(13)
    ihdr[0:4] = width.to_bytes(4, "big")
    ihdr[4:8] = height.to_bytes(4, "big")
    ihdr[8] = 8
    ihdr[9] = 6
    return SIGNATURE + _chunk("IHDR", bytes(ihdr)) + _chunk("IDAT", zlib.compress(scanlines)) + _chunk("IEND")


def _filtered(raw: bytes, width: int, height: int, filt: int) -> bytes:
    """Forward-filter ``raw`` RGBA8 rows the way a PNG encoder would for ``filt``."""
    stride = width * 4
    out = bytearray()
    for y in range(height):
        row = raw[y * stride : (y + 1) * stride]
        out.append(filt)
        for x in range(stride):
            a = row[x - 4] if x >= 4 else 0
            b = raw[y * stride - stride + x] if y > 0 else 0
            c = raw[y * stride - stride + x - 4] if (y > 0 and x >= 4) else 0
            if filt == 0:
                predictor = 0
            elif filt == 1:
                predictor = a
            elif filt == 2:
                predictor = b
            elif filt == 3:
                predictor = (a + b) >> 1
            else:
                est = a + b - c
                da, db, dc = abs(est - a), abs(est - b), abs(est - c)
                predictor = a if (da <= db and da <= dc) else (b if db <= dc else c)
            out.append((row[x] - predictor) & 0xFF)
    return bytes(out)


def _case_files(case: str):
    return (
        (FIXTURES / f"{case}.png").read_bytes(),
        (FIXTURES / f"{case}.rgba8").read_bytes(),
        (FIXTURES / f"{case}.f32").read_bytes(),
    )


def _py_render(case: dict):
    surface = render_dsl(
        case["program"], width=case["width"], height=case["height"],
        seed=case["seed"], time=case["time"],
    )
    # The oracle dumps raw little-endian float32 output-surface bytes.
    return surface.to_rgba8(), surface.data.astype("<f4", copy=False).tobytes()


class FeedbackOracleFixturesTest(unittest.TestCase):
    def test_manifest_binds_the_pinned_oracle_revision_and_is_internally_consistent(self):
        self.assertEqual(CASES["oracle"]["cpuHead"], ORACLE_HEAD)
        self.assertEqual(CASES["oracle"]["pinnedUpstreamRevision"], PINNED_UPSTREAM)
        cases = CASES["cases"]
        self.assertEqual(len(cases), 46)
        self.assertEqual(sum(key.startswith("solid-") for key in cases), 32)
        self.assertIn("fbrec-16x16-s1-t0.25-it1", cases)
        self.assertEqual(sum(key.startswith("fbmix-") for key in cases), 9)
        # every committed artifact matches its manifest hash, and each oracle
        # PNG decodes to exactly the committed RGBA8 bytes (provenance is
        # load-bearing)
        for name, digest in CASES["files"].items():
            blob = (FIXTURES / name).read_bytes()
            self.assertEqual(_sha256(blob), digest, name)
            if name.endswith(".png"):
                oracle_png = decode_png(blob)
                rgba8 = (FIXTURES / (name[: -len(".png")] + ".rgba8")).read_bytes()
                self.assertEqual(oracle_png.to_rgba8(), rgba8, name)

    def test_manifest_binds_every_committed_artifact(self):
        # No fixture may sit outside the manifest: an unbound (or renamed)
        # artifact would otherwise be hashed by nothing and compared by nothing.
        on_disk = {path.name for path in FIXTURES.iterdir() if path.name != MANIFEST.name}
        self.assertEqual(on_disk, set(CASES["files"]))
        expected = {f"{case}{suffix}" for case in CASES["cases"] for suffix in (".png", ".rgba8", ".f32")}
        self.assertEqual(set(CASES["files"]), expected)

    def test_declared_control_pairs_really_diverge(self):
        # Enforce the manifest's own control declarations: the oracle must be
        # seed-sensitive and feedback-stateful, so duplicated evidence fails.
        for kind, (first, second, verdict) in CASES["controls"].items():
            with self.subTest(control=kind):
                self.assertEqual(verdict, "differ")
                a = (FIXTURES / first).read_bytes()
                b = (FIXTURES / second).read_bytes()
                self.assertNotEqual(a, b, f"oracle output must differ across the {kind} control pair")

    def test_oracle_png_decode_covers_every_row_filter(self):
        # The provenance leg trusts decode_png over the committed PNGs; pin the
        # decoder on the shapes those artifacts use, including the 1-pixel wide
        # case where Sub/Average/Paeth have no left neighbour (a = c = 0) and
        # the first row has no row above (b = c = 0).
        for width, height in ((1, 1), (1, 3), (3, 2)):
            raw = bytes((pixel * 37 + channel * 11) & 0xFF for pixel in range(width * height) for channel in range(4))
            for filt in range(5):
                with self.subTest(width=width, height=height, filter=filt):
                    decoded = decode_png(_png(width, height, _filtered(raw, width, height, filt)))
                    self.assertEqual(decoded.width, width)
                    self.assertEqual(decoded.height, height)
                    self.assertEqual(decoded.to_rgba8(), raw)

    def test_decode_png_rejects_corrupt_and_unsupported_pngs(self):
        good = _png(2, 1, bytes([0, 1, 2, 3, 4, 5, 6, 7, 8]))
        self.assertEqual(decode_png(good).to_rgba8(), bytes([1, 2, 3, 4, 5, 6, 7, 8]))
        with self.assertRaisesRegex(ValueError, "CRC mismatch"):
            decode_png(good[: len(good) - 5] + bytes([good[-5] ^ 0xFF]) + good[-4:])
        with self.assertRaisesRegex(ValueError, "trailing data after IEND"):
            decode_png(good + b"\x00")
        with self.assertRaisesRegex(ValueError, "Unsupported PNG row filter 9"):
            decode_png(_png(1, 1, bytes([9, 0, 0, 0, 0])))
        with self.assertRaisesRegex(ValueError, "not a PNG image"):
            decode_png(b"")

    def test_python_output_matches_the_committed_oracle_bytes(self):
        for case in sorted(CASES["cases"]):
            with self.subTest(case=case):
                _png, rgba8_fixture, f32_fixture = _case_files(case)
                rgba8_py, f32_py = _py_render(CASES["cases"][case])
                self.assertEqual(rgba8_py, rgba8_fixture, f"8-bit RGBA mismatch for {case}")
                self.assertEqual(f32_py, f32_fixture, f"rgba16f surface mismatch for {case}")


if __name__ == "__main__":
    unittest.main()
