"""A leading UTF-8 BOM must not break DSL or preset/manifest loading.

An editor that saves a DSL program or a JSON manifest as "UTF-8 with BOM"
writes 0xEF 0xBB 0xBF first, which decodes to U+FEFF in front of the source.
The BOM is an encoding signature, not program text: the first token of a
BOM-prefixed program must keep its reported line/column, and every JSON
loader must parse such a file exactly as it parses the BOM-free form.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))

from noisemaker_cpu import legacy_1x, renderer
from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl, tokenize_dsl
from noisemaker_cpu.dsl.error import format_diagnostic, format_source_line
from noisemaker_cpu.kernel_loader import load_kernel

BOM = "\ufeff"
PROGRAM = "search synth\nsolid(color: #336699).write(o0)\nrender(o0)"


def located(source):
    return [(t["type"], t["lexeme"], t["line"], t["column"]) for t in tokenize_dsl(source)]


def error_at(source):
    try:
        tokenize_dsl(source)
    except DslError as exc:
        return (exc.line, exc.column)
    raise AssertionError(f"expected DslError for {source!r}")


class DslBomTest(unittest.TestCase):
    def test_bom_prefixed_program_keeps_first_token_at_line_one_column_one(self):
        bare = located(PROGRAM)
        with_bom = located(BOM + PROGRAM)
        self.assertEqual(bare[0], ("keyword", "search", 1, 1))
        self.assertEqual(with_bom, bare)

    def test_bom_prefixed_program_lexes_to_the_same_lexemes(self):
        self.assertEqual(
            [t["lexeme"] for t in tokenize_dsl(BOM + "search synth")],
            [t["lexeme"] for t in tokenize_dsl("search synth")],
        )

    def test_bom_does_not_shift_a_diagnostic_column(self):
        self.assertEqual(error_at("search @"), (1, 8))
        self.assertEqual(error_at(BOM + "search @"), (1, 8))

    def test_bom_only_program_reports_the_diagnostic_at_the_programs_first_character(self):
        self.assertEqual(error_at(BOM + "@"), (1, 1))
        self.assertEqual(error_at(BOM + "// c\n@"), (2, 1))

    def test_bom_prefixed_program_parses_identically(self):
        self.assertEqual(parse_dsl(BOM + PROGRAM), parse_dsl(PROGRAM))

    def test_bom_prefixed_program_compiles_identically(self):
        effects = renderer._meta()["effects"]
        self.assertEqual(compile_dsl(BOM + PROGRAM, effects), compile_dsl(PROGRAM, effects))

    def test_bom_prefixed_program_renders_identical_pixels(self):
        bare = renderer.render_dsl(PROGRAM, width=4, height=4)
        with_bom = renderer.render_dsl(BOM + PROGRAM, width=4, height=4)
        self.assertEqual(with_bom.to_rgba8(), bare.to_rgba8())

    def test_only_the_leading_bom_is_an_encoding_signature(self):
        # A second U+FEFF is content, not a signature: it stays a located error.
        self.assertEqual(error_at(BOM + BOM + PROGRAM), (1, 1))

    def test_bom_after_leading_whitespace_is_not_a_signature(self):
        self.assertEqual(error_at(" \n" + BOM + "search"), (2, 1))

    def test_bom_is_absent_from_the_rendered_diagnostic_row(self):
        source = BOM + "search @"
        try:
            tokenize_dsl(source)
        except DslError as exc:
            rendered = format_diagnostic(source, exc).splitlines()
        else:
            raise AssertionError("expected DslError")
        self.assertNotIn(BOM, rendered[1])
        self.assertEqual(rendered[1:], list(format_source_line("search @", 1, 8)))


class KernelSourceBomTest(unittest.TestCase):
    KERNEL = "def run_pixel(ctx, out):\n    return 7\n"

    def test_bom_prefixed_kernel_source_compiles(self):
        self.assertTrue(callable(load_kernel(self.KERNEL)))
        self.assertTrue(callable(load_kernel(BOM + self.KERNEL)))

    def test_only_the_leading_bom_is_an_encoding_signature(self):
        with self.assertRaises(SyntaxError):
            load_kernel(BOM + BOM + self.KERNEL)


class BundleManifestBomTest(unittest.TestCase):
    def setUp(self):
        self._saved_bundle = os.environ.get("NOISEMAKER_BUNDLE")
        self._saved_meta = renderer._META
        self._dir = tempfile.mkdtemp()
        with open(os.path.join(renderer.bundle_dir(), "metadata.json"), encoding="utf-8") as f:
            self._text = f.read()

    def tearDown(self):
        if self._saved_bundle is None:
            os.environ.pop("NOISEMAKER_BUNDLE", None)
        else:
            os.environ["NOISEMAKER_BUNDLE"] = self._saved_bundle
        renderer._META = self._saved_meta
        for name in os.listdir(self._dir):
            os.remove(os.path.join(self._dir, name))
        os.rmdir(self._dir)

    def test_bundle_metadata_with_a_bom_loads_like_the_bom_free_file(self):
        os.environ["NOISEMAKER_BUNDLE"] = self._dir
        with open(os.path.join(self._dir, "metadata.json"), "w", encoding="utf-8-sig") as f:
            f.write(self._text)
        renderer._META = None
        loaded = renderer._meta()
        self.assertEqual(list(loaded), list(json.loads(self._text)))
        self.assertIn("synth/solid", loaded["effects"])


class LegacyArchiveBomTest(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get("NOISEMAKER_LEGACY_1X_DIR")
        self._dir = tempfile.mkdtemp()
        source = legacy_1x.archive_dir()
        for name in ("editions.json", "catalog.json"):
            with open(os.path.join(source, name), encoding="utf-8") as f:
                text = f.read()
            with open(os.path.join(self._dir, name), "w", encoding="utf-8-sig") as f:
                f.write(text)
        os.environ["NOISEMAKER_LEGACY_1X_DIR"] = self._dir

    def tearDown(self):
        legacy_1x._ARCHIVES.pop(self._dir, None)
        if self._saved is None:
            os.environ.pop("NOISEMAKER_LEGACY_1X_DIR", None)
        else:
            os.environ["NOISEMAKER_LEGACY_1X_DIR"] = self._saved
        for name in os.listdir(self._dir):
            os.remove(os.path.join(self._dir, name))
        os.rmdir(self._dir)

    def test_editions_and_catalog_with_a_bom_load(self):
        self.assertIn("1.0.353", legacy_1x.bundled_releases())
        catalog = legacy_1x._load_archive()["catalog"]
        self.assertGreater(len(catalog), 100)
        self.assertEqual(catalog["0231bf87a20fb895"]["func"], "gradient")


def _load_cdn_module():
    """Import `transpiler.cdn` without requiring its optional build dependency."""
    import importlib
    import types

    if "json5" not in sys.modules:
        stub = types.ModuleType("json5")
        stub.loads = json.loads
        sys.modules["json5"] = stub
    sys.path.insert(0, _ROOT)
    try:
        return importlib.import_module("transpiler.cdn")
    finally:
        sys.path.remove(_ROOT)


class CdnCacheBomTest(unittest.TestCase):
    """A cached copy saved as "UTF-8 with BOM" must load like the live one."""

    VERSION = "0.0.0-bom"

    def setUp(self):
        import pathlib

        self._cdn = _load_cdn_module()
        self._root = self._cdn._CACHE_ROOT
        self._dir = tempfile.mkdtemp()
        self._cdn._CACHE_ROOT = pathlib.Path(self._dir)

    def tearDown(self):
        self._cdn._CACHE_ROOT = self._root
        import shutil

        shutil.rmtree(self._dir, ignore_errors=True)

    def _write(self, rel_path, doc):
        path = self._cdn._CACHE_ROOT / self.VERSION / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8-sig")
        self.assertEqual(path.read_bytes()[:3], b"\xef\xbb\xbf")
        return path

    def test_cached_manifest_with_a_bom_parses(self):
        self._write("effects/manifest.json", {"synth/solid": {"description": "x"}})
        self.assertEqual(self._cdn.fetch_manifest(self.VERSION), {"synth/solid": {"description": "x"}})

    def test_cached_effect_with_a_bom_parses(self):
        self._write(
            "effects/synth/solid.json",
            {"_cdnSchema": 2, "domain": "image", "id": "synth/solid", "outputTex3d": True},
        )
        effect = self._cdn.fetch_effect("synth/solid", self.VERSION)
        self.assertEqual(effect["namespace"], "synth")
        self.assertEqual(effect["func"], "solid")


class CdnFetchBomTest(unittest.TestCase):
    def test_freshly_fetched_text_drops_the_bom_like_the_cached_copy(self):
        cdn = _load_cdn_module()
        body = b'\xef\xbb\xbf{"synth/solid": {}}'

        class Headers:
            def get_content_charset(self):
                return None

        class Response:
            headers = Headers()

            def read(self):
                return body

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with unittest.mock.patch.object(cdn.urllib.request, "urlopen", return_value=Response()):
            text = cdn._fetch_text("https://example.invalid/effects/manifest.json")
        self.assertEqual(json.loads(text), {"synth/solid": {}})


class BuildLockBomTest(unittest.TestCase):
    """A previous build's lock file may have been saved as UTF-8 with BOM."""

    EFFECT = {
        "id": "synth/bomtest",
        "namespace": "synth",
        "func": "bomtest",
        "params": {},
        "textures": {},
        "passes": [{"name": "main", "program": "main", "inputs": {}, "outputs": {"fragColor": "outputTex"}}],
        "programs": {"main": "out vec4 fragColor; void main() { fragColor = vec4(1.0); }"},
    }

    def test_existing_bundle_lock_with_a_bom_is_reused(self):
        _load_cdn_module()
        from transpiler import build as build_module

        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        out = os.path.join(directory, "out")
        os.makedirs(out)
        with open(os.path.join(out, "bundle-lock.json"), "w", encoding="utf-8-sig") as f:
            json.dump({"hashes": {}}, f)

        effect = dict(self.EFFECT)
        with unittest.mock.patch.object(build_module, "fetch_effect", lambda eid, version=None: dict(effect)):
            build_module.build([self.EFFECT["id"]], out_dir=out)

        with open(os.path.join(out, "bundle-lock.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["version"], build_module.CDN_VERSION)


if __name__ == "__main__":
    unittest.main()
