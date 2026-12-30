"""PNG codec invariants: decode of hand-built (not self-produced) PNG bytes for
every color type and row filter, encode round-trips, and the structural /
decompression guards.

Written against stdlib `unittest` so the documented
`python3 -m unittest tests/test_png.py` command really runs them in a plain
interpreter: a module-level `import pytest` raised ModuleNotFoundError at
import time there, which left the module uncollectable rather than green.
"""

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.png import decode_png, encode_png
from noisemaker_cpu.surface import Surface

try:  # pytest only carries the gate markers; the cases themselves are unittest
    import pytest
except ImportError:  # pragma: no cover - plain interpreter without pytest
    pytest = None


def _gate_mark(name):
    """Attach a pytest gate marker when pytest is importable, else a no-op.

    `pytest -m "not slow and not oracle"` is the push gate's selection, and the
    gate rejects any skipped case, so the oracle case must be deselected there
    rather than degrade into a skip. In a plain interpreter no collector reads
    marks, so the item is returned unchanged and `python3 -m unittest` runs it.
    """
    if pytest is None:
        return lambda item: item
    return getattr(pytest.mark, name)


SIGNATURE = bytes([137, 80, 78, 71, 13, 10, 26, 10])

# The JS PNG-encoder cross-check needs a sibling noisemaker-for-cpu checkout + node.
CPU_DIR = os.environ.get("NOISEMAKER_CPU_DIR") or os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "noisemaker-for-cpu")
)


def _png_chunk(chunk_type: str, data: bytes = b"") -> bytes:
    """Independent PNG chunk builder (length + type + data + CRC32) used only by
    tests that hand-construct PNG bytes, so decode_png is exercised against
    input it did not itself produce."""
    body = chunk_type.encode("ascii") + data
    crc = zlib.crc32(body) & 0xFFFFFFFF
    return len(data).to_bytes(4, "big") + body + crc.to_bytes(4, "big")


def _ihdr(width: int, height: int, color_type: int = 6) -> bytes:
    ihdr = bytearray(13)
    ihdr[0:4] = width.to_bytes(4, "big")
    ihdr[4:8] = height.to_bytes(4, "big")
    ihdr[8] = 8  # bit depth
    ihdr[9] = color_type
    ihdr[10] = 0  # compression method
    ihdr[11] = 0  # filter method
    ihdr[12] = 0  # interlace method
    return bytes(ihdr)


def _paeth_predictor(left: int, up: int, upper_left: int) -> int:
    estimate = left + up - upper_left
    left_distance = abs(estimate - left)
    up_distance = abs(estimate - up)
    upper_left_distance = abs(estimate - upper_left)
    if left_distance <= up_distance and left_distance <= upper_left_distance:
        return left
    if up_distance <= upper_left_distance:
        return up
    return upper_left


def _filter4_encode(pixels: bytes, width: int, height: int, bpp: int) -> bytes:
    """Hand-filter raw top-down RGBA scanlines with PNG filter type 4 (Paeth)."""
    stride = width * bpp
    out = bytearray((stride + 1) * height)
    for y in range(height):
        src_row = y * stride
        dst_row = y * (stride + 1)
        out[dst_row] = 4  # filter type: Paeth
        for x in range(stride):
            raw = pixels[src_row + x]
            left = pixels[src_row + x - bpp] if x >= bpp else 0
            up = pixels[src_row - stride + x] if y > 0 else 0
            upper_left = pixels[src_row - stride + x - bpp] if y > 0 and x >= bpp else 0
            predictor = _paeth_predictor(left, up, upper_left)
            out[dst_row + 1 + x] = (raw - predictor) & 0xFF
    return bytes(out)


def _filtered_scanlines(pixels: bytes, width: int, height: int, bpp: int, filters) -> bytes:
    """Hand-filter raw top-down scanlines with arbitrary per-row filter types.

    Predictors use the reconstructed (= original, as in any valid PNG encoder)
    previous pixel bytes, matching the spec's encoder side.
    """
    stride = width * bpp
    out = bytearray((stride + 1) * height)
    for y in range(height):
        filt = filters[y]
        out[y * (stride + 1)] = filt
        for x in range(stride):
            pos = y * stride + x
            left = pixels[pos - bpp] if x >= bpp else 0
            up = pixels[pos - stride] if y > 0 else 0
            upper_left = pixels[pos - stride - bpp] if y > 0 and x >= bpp else 0
            if filt == 0:
                predictor = 0
            elif filt == 1:
                predictor = left
            elif filt == 2:
                predictor = up
            elif filt == 3:
                predictor = (left + up) >> 1
            else:
                predictor = _paeth_predictor(left, up, upper_left)
            out[y * (stride + 1) + 1 + x] = (pixels[pos] - predictor) & 0xFF
    return bytes(out)


def _build_png(
    width: int, height: int, filtered_scanlines: bytes, color_type: int = 6, extra_chunks: bytes = b""
) -> bytes:
    idat = zlib.compress(filtered_scanlines, 9)
    return (
        SIGNATURE
        + _png_chunk("IHDR", _ihdr(width, height, color_type))
        + extra_chunks
        + _png_chunk("IDAT", idat)
        + _png_chunk("IEND")
    )


class DecodeFilterTests(unittest.TestCase):
    def test_decode_png_sub_and_up_filter_round_trip(self):
        """Hand-filtered fixtures for the vectorized Sub (1) and Up (2) paths."""
        width, height, bpp = 5, 3, 4
        rng = random.Random(9)
        raw = bytes(rng.randrange(256) for _ in range(width * height * bpp))
        filtered = _filtered_scanlines(raw, width, height, bpp, [1, 2, 1])
        stride = width * bpp
        self.assertEqual(filtered[0], 1)
        self.assertEqual(filtered[stride + 1], 2)
        self.assertEqual(filtered[2 * (stride + 1)], 1)
        surface = decode_png(_build_png(width, height, filtered))
        self.assertEqual((surface.width, surface.height), (width, height))
        self.assertEqual(surface.to_rgba8(), raw)

    def test_decode_png_all_row_filters_round_trip(self):
        """Every row filter, one per row, including the scalar Average/Paeth paths."""
        width, height, bpp = 7, 5, 4
        rng = random.Random(17)
        raw = bytes(rng.randrange(256) for _ in range(width * height * bpp))
        filtered = _filtered_scanlines(raw, width, height, bpp, [0, 1, 2, 3, 4])
        stride = width * bpp
        for y, filt in enumerate([0, 1, 2, 3, 4]):
            self.assertEqual(filtered[y * (stride + 1)], filt)
        surface = decode_png(_build_png(width, height, filtered))
        self.assertEqual(surface.to_rgba8(), raw)

    def test_decode_png_paeth_filter_round_trip(self):
        width, height, bpp = 2, 2, 4
        raw = bytes(
            [
                10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 200, 210, 220, 230,
            ]
        )
        filtered = _filter4_encode(raw, width, height, bpp)
        # Sanity: the hand-filter actually used filter type 4 on every row.
        self.assertEqual(filtered[0], 4)
        self.assertEqual(filtered[(width * bpp + 1)], 4)

        surface = decode_png(_build_png(width, height, filtered))
        self.assertEqual((surface.width, surface.height), (width, height))
        self.assertEqual(surface.to_rgba8(), raw)


class ColorTypeTests(unittest.TestCase):
    def test_decode_png_grayscale(self):
        width, height = 2, 1
        raw = bytes([0x40, 0x80])
        fl = _filtered_scanlines(raw, width, height, 1, [0] * height)
        surface = decode_png(_build_png(width, height, fl, color_type=0))
        self.assertEqual(surface.to_rgba8(), bytes([0x40, 0x40, 0x40, 255, 0x80, 0x80, 0x80, 255]))

    def test_decode_png_grayscale_with_transparent_key(self):
        width, height = 2, 1
        raw = bytes([0x40, 0x80])
        trns = bytes([0x00, 0x80])  # gray sample 0x0080 is transparent
        extra = _png_chunk("tRNS", trns)
        fl = _filtered_scanlines(raw, width, height, 1, [0] * height)
        surface = decode_png(_build_png(width, height, fl, color_type=0, extra_chunks=extra))
        self.assertEqual(surface.to_rgba8(), bytes([0x40, 0x40, 0x40, 255, 0x80, 0x80, 0x80, 0]))

    def test_decode_png_truecolor(self):
        width, height = 2, 1
        raw = bytes([255, 0, 0, 0, 255, 0])
        fl = _filtered_scanlines(raw, width, height, 3, [0] * height)
        surface = decode_png(_build_png(width, height, fl, color_type=2))
        self.assertEqual(surface.to_rgba8(), bytes([255, 0, 0, 255, 0, 255, 0, 255]))

    def test_decode_png_truecolor_with_transparent_key(self):
        width, height = 2, 1
        raw = bytes([255, 0, 0, 0, 255, 0])
        trns = bytes([0x00, 0x00, 0x00, 0xFF, 0x00, 0x00])  # 16-bit key: red 0, green 255, blue 0
        extra = _png_chunk("tRNS", trns)
        fl = _filtered_scanlines(raw, width, height, 3, [0] * height)
        surface = decode_png(_build_png(width, height, fl, color_type=2, extra_chunks=extra))
        self.assertEqual(surface.to_rgba8(), bytes([255, 0, 0, 255, 0, 255, 0, 0]))

    def test_decode_png_palette(self):
        width, height = 3, 1
        palette = bytes([10, 20, 30, 40, 50, 60, 70, 80, 90])
        raw = bytes([2, 0, 1])
        extra = _png_chunk("PLTE", palette)
        fl = _filtered_scanlines(raw, width, height, 1, [0] * height)
        surface = decode_png(_build_png(width, height, fl, color_type=3, extra_chunks=extra))
        self.assertEqual(surface.to_rgba8(), bytes([70, 80, 90, 255, 10, 20, 30, 255, 40, 50, 60, 255]))

    def test_decode_png_palette_with_partial_transparency(self):
        width, height = 4, 1
        palette = bytes([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120])
        raw = bytes([0, 1, 2, 3])
        # tRNS alpha for indices 0 and 1 only; later indices stay opaque.
        extra = _png_chunk("PLTE", palette) + _png_chunk("tRNS", bytes([128, 0]))
        fl = _filtered_scanlines(raw, width, height, 1, [0] * height)
        surface = decode_png(_build_png(width, height, fl, color_type=3, extra_chunks=extra))
        self.assertEqual(
            surface.to_rgba8(),
            bytes([10, 20, 30, 128, 40, 50, 60, 0, 70, 80, 90, 255, 100, 110, 120, 255]),
        )

    def test_decode_png_palette_last_index_and_one_past_the_end(self):
        """Boundary: the last palette entry decodes, the next index is rejected."""
        palette = bytes([10, 20, 30, 40, 50, 60])  # exactly 2 entries
        width, height = 2, 1
        ok = _filtered_scanlines(bytes([1, 0]), width, height, 1, [0] * height)
        surface = decode_png(_build_png(width, height, ok, color_type=3, extra_chunks=_png_chunk("PLTE", palette)))
        self.assertEqual(surface.to_rgba8(), bytes([40, 50, 60, 255, 10, 20, 30, 255]))

        over = _filtered_scanlines(bytes([2, 0]), width, height, 1, [0] * height)
        with self.assertRaisesRegex(ValueError, "PNG palette index 2 is out of range"):
            decode_png(_build_png(width, height, over, color_type=3, extra_chunks=_png_chunk("PLTE", palette)))

    def test_decode_png_grayscale_with_alpha(self):
        width, height = 2, 1
        raw = bytes([0x11, 255, 0x22, 64])
        fl = _filtered_scanlines(raw, width, height, 2, [0] * height)
        surface = decode_png(_build_png(width, height, fl, color_type=4))
        self.assertEqual(surface.to_rgba8(), bytes([0x11, 0x11, 0x11, 255, 0x22, 0x22, 0x22, 64]))


class EncodeTests(unittest.TestCase):
    def test_encode_png_has_signature_and_chunk_markers(self):
        surface = Surface.from_rgba8(
            2, 2, bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 255])
        )
        output = encode_png(surface)
        self.assertEqual(output[:8], SIGNATURE)
        self.assertIn(b"IHDR", output)
        self.assertIn(b"IDAT", output)
        self.assertIn(b"IEND", output)

    def test_round_trip_3x2_surface(self):
        raw = bytes(
            [
                10, 20, 30, 255, 40, 50, 60, 200, 70, 80, 90, 128,
                100, 110, 120, 64, 130, 140, 150, 32, 160, 170, 180, 0,
            ]
        )
        surface = Surface.from_rgba8(3, 2, raw)
        decoded = decode_png(encode_png(surface))
        self.assertEqual((decoded.width, decoded.height), (3, 2))
        self.assertEqual(decoded.to_rgba8(), surface.to_rgba8())


class GuardTests(unittest.TestCase):
    def test_decode_png_rejects_oversized_pixel_count(self):
        bogus_ihdr = _ihdr(16_777_217, 1)
        bogus = (
            SIGNATURE
            + _png_chunk("IHDR", bogus_ihdr)
            + _png_chunk("IDAT", zlib.compress(bytes(5)))
            + _png_chunk("IEND")
        )
        with self.assertRaisesRegex(ValueError, "16,777,216 pixel limit"):
            decode_png(bogus)

    def test_decode_png_rejects_decompression_bomb(self):
        bomb_idat = zlib.compress(bytes(1024 * 1024))
        bomb = SIGNATURE + _png_chunk("IHDR", _ihdr(1, 1)) + _png_chunk("IDAT", bomb_idat) + _png_chunk("IEND")
        with self.assertRaisesRegex(ValueError, "exceeds the expected scanline length"):
            decode_png(bomb)

    def test_decode_png_rejects_truncated_zlib_stream(self):
        """A stream cut before its Adler-32 trailer must not decode.

        The scanlines decompress exactly to the expected length, so only the
        missing end-of-stream marker distinguishes it from a complete stream;
        previously this decoded silently, truncation-corrupted IDAT included.
        """
        scanlines = _filtered_scanlines(bytes([10, 20, 30, 255]), 1, 1, 4, [0])
        complete = zlib.compress(scanlines, 9)
        self.assertTrue(complete.endswith(zlib.adler32(scanlines).to_bytes(4, "big")))

        # Complete stream: decodes (the fixture the truncation check must not reject).
        self.assertEqual(decode_png(_build_png(1, 1, scanlines)).to_rgba8(), bytes([10, 20, 30, 255]))

        # Every proper prefix is truncated, not just a chosen two: a stream cut
        # before its Adler-32 trailer can still inflate to exactly the expected
        # scanline length, which is the case a length-only check misses.
        for cut in range(len(complete)):
            truncated = (
                SIGNATURE
                + _png_chunk("IHDR", _ihdr(1, 1))
                + _png_chunk("IDAT", complete[:cut])
                + _png_chunk("IEND")
            )
            with self.assertRaisesRegex(ValueError, "end-of-stream marker"):
                decode_png(truncated)


class StructuralGuardTests(unittest.TestCase):
    def test_decode_png_rejects_unknown_row_filter_byte(self):
        """Filter type 5 is outside 0..4; the per-row dispatch must reject it
        rather than fall through to the Paeth branch."""
        scanlines = bytearray(_filtered_scanlines(bytes([1, 2, 3, 4]), 1, 1, 4, [0]))
        scanlines[0] = 5
        with self.assertRaisesRegex(ValueError, "Unsupported PNG row filter 5"):
            decode_png(_build_png(1, 1, bytes(scanlines)))

    def test_decode_png_rejects_crc_mismatch_in_idat(self):
        good = bytearray(_build_png(1, 1, _filtered_scanlines(bytes([9, 9, 9, 9]), 1, 1, 4, [0])))
        idat_at = good.index(b"IDAT")
        good[idat_at + 8] ^= 0xFF  # corrupt a compressed byte, leave the CRC alone
        with self.assertRaisesRegex(ValueError, "PNG CRC mismatch in IDAT"):
            decode_png(bytes(good))

    def test_decode_png_pixel_limit_is_inclusive(self):
        """16,777,216 pixels is the largest accepted canvas; 16,777,217 is not.
        The over-limit case must fail on the limit, not on a later step."""
        at_limit = (
            SIGNATURE
            + _png_chunk("IHDR", _ihdr(4096, 4096))
            + _png_chunk("IDAT", zlib.compress(bytes(5)))
            + _png_chunk("IEND")
        )
        with self.assertRaises(ValueError) as caught:
            decode_png(at_limit)
        self.assertNotIn("pixel limit", str(caught.exception))

        over_limit = (
            SIGNATURE
            + _png_chunk("IHDR", _ihdr(4096, 4097))
            + _png_chunk("IDAT", zlib.compress(bytes(5)))
            + _png_chunk("IEND")
        )
        with self.assertRaisesRegex(ValueError, "16,777,216 pixel limit"):
            decode_png(over_limit)

    def test_decode_png_rejects_malformed_transparency_chunks(self):
        """tRNS is only defined for color types 0/2/3, and its length is fixed
        per type; the alpha-carrying types and short samples are rejected."""
        gray = _filtered_scanlines(bytes([0x40]), 1, 1, 1, [0])
        with self.assertRaisesRegex(ValueError, "one 16-bit sample"):
            decode_png(_build_png(1, 1, gray, color_type=0, extra_chunks=_png_chunk("tRNS", b"\x40")))

        rgba = _filtered_scanlines(bytes([1, 2, 3, 4]), 1, 1, 4, [0])
        with self.assertRaisesRegex(ValueError, "color type 6 cannot contain tRNS"):
            decode_png(_build_png(1, 1, rgba, color_type=6, extra_chunks=_png_chunk("tRNS", b"\x00\x01")))

        palette = bytes([10, 20, 30, 40, 50, 60])  # 2 entries
        indexed = _filtered_scanlines(bytes([0, 1]), 2, 1, 1, [0])
        extra = _png_chunk("PLTE", palette) + _png_chunk("tRNS", bytes([9, 8, 7]))
        with self.assertRaisesRegex(ValueError, "tRNS exceeds its palette length"):
            decode_png(_build_png(2, 1, indexed, color_type=3, extra_chunks=extra))


class OracleTests(unittest.TestCase):
    @_gate_mark("oracle")
    def test_cross_check_against_js_encoder(self):
        if shutil.which("node") is None or not os.path.isdir(CPU_DIR):
            self.skipTest("needs node + a sibling noisemaker-for-cpu checkout")
        with tempfile.TemporaryDirectory() as tmp:
            output_path = os.path.join(tmp, "nmpng_fix.png")
            subprocess.run(
                [
                    "node",
                    "bin/noisemaker-cpu.js",
                    "effect",
                    "synth/solid",
                    "--width",
                    "4",
                    "--height",
                    "4",
                    "--param",
                    "color=#4080c0",
                    "--output",
                    output_path,
                ],
                cwd=CPU_DIR,
                check=True,
                capture_output=True,
            )
            with open(output_path, "rb") as handle:
                data = handle.read()

        surface = decode_png(data)
        self.assertEqual((surface.width, surface.height), (4, 4))
        rgba = surface.to_rgba8()
        expected_pixel = bytes([0x40, 0x80, 0xC0, 0xFF])
        for i in range(0, len(rgba), 4):
            self.assertEqual(rgba[i : i + 4], expected_pixel)


if __name__ == "__main__":
    unittest.main()
