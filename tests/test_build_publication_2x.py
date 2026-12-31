"""`transpiler.build.build` publication contract on a synthetic, offline catalog.

`tests/test_build.py` drives the same helper with a stubbed ``fetch_effect``, but
every case there needs pytest fixtures and the shipped bundle. These cases cover
the boundaries that file leaves open, with stdlib unittest only:

* an unchanged program keeps its lock hash, so a re-run is a no-op;
* a changed program trips the drift guard (``SystemExit(1)``) and leaves the
  published bundle untouched, while ``update_lock=True`` accepts it;
* a pass with no GLSL and no ``drawMode`` is a build failure, a pass with a
  ``drawMode`` is kept with ``key`` None and contributes no lock hash or kernel;
* a ``drawBuffers >= 2`` pass renames the first ``color`` output to
  ``fragColor`` while keeping the rest;
* the staged directory never survives next to the published bundle.

The JSON view of the built bundle is checked directly; nothing here needs the
network, node, or the CDN cache.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

if "json5" not in sys.modules:
    try:
        import json5  # noqa: F401
    except ModuleNotFoundError:
        stub = types.ModuleType("json5")
        stub.loads = json.loads
        sys.modules["json5"] = stub

from transpiler import build as build_module

BODY = "fragColor = vec4(1.0);"


def simple_effect(effect_id="synth/test", body=BODY):
    namespace, func = effect_id.split("/", 1)
    return {
        "id": effect_id,
        "namespace": namespace,
        "func": func,
        "params": {},
        "textures": {},
        "passes": [{"name": "main", "program": "main", "inputs": {}, "outputs": {"fragColor": "outputTex"}}],
        "programs": {"main": f"out vec4 fragColor; void main() {{ {body} }}"},
    }


class BuildPublicationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._real_fetch = build_module.fetch_effect
        self.addCleanup(self._restore)
        self.out = os.path.join(self._tmp, "bundle")

    def _restore(self):
        build_module.fetch_effect = self._real_fetch
        import shutil

        shutil.rmtree(self._tmp, ignore_errors=True)

    def serve(self, body=BODY):
        build_module.fetch_effect = lambda effect_id: simple_effect(effect_id, body)

    def metadata(self):
        with open(os.path.join(self.out, "metadata.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def lock(self):
        with open(os.path.join(self.out, "bundle-lock.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def kernels(self):
        return sorted(os.listdir(os.path.join(self.out, "kernels", "python")))

    def entries(self):
        return sorted(os.listdir(self._tmp))

    def test_published_bundle_carries_effect_pass_lock_and_kernel(self):
        self.serve()
        build_module.build(["synth/test"], out_dir=self.out)

        effect = self.metadata()["effects"]["synth/test"]
        self.assertEqual(effect["kind"], "generator")
        self.assertEqual(effect["domain"], "image")
        self.assertEqual(effect["passes"][0]["key"], "synth/test:main")
        self.assertEqual(set(self.lock()["hashes"]), {"synth/test:main"})
        self.assertEqual(self.kernels(), ["synth__test__main.py"])
        # No staged build directory is left beside the published bundle.
        self.assertEqual(self.entries(), ["bundle"])

    def test_unchanged_program_keeps_its_lock_hash(self):
        self.serve()
        build_module.build(["synth/test"], out_dir=self.out)
        first = self.lock()["hashes"]["synth/test:main"]

        build_module.build(["synth/test"], out_dir=self.out)

        self.assertEqual(self.lock()["hashes"]["synth/test:main"], first)

    def test_changed_program_trips_drift_without_touching_the_bundle(self):
        self.serve()
        build_module.build(["synth/test"], out_dir=self.out)
        before = self.lock()["hashes"]["synth/test:main"]

        self.serve("fragColor = vec4(0.5);")
        with self.assertRaises(SystemExit) as caught:
            build_module.build(["synth/test"], out_dir=self.out)

        self.assertEqual(caught.exception.code, 1)
        self.assertEqual(self.lock()["hashes"]["synth/test:main"], before)
        self.assertEqual(self.entries(), ["bundle"])

    def test_update_lock_accepts_a_changed_program(self):
        self.serve()
        build_module.build(["synth/test"], out_dir=self.out)
        before = self.lock()["hashes"]["synth/test:main"]

        self.serve("fragColor = vec4(0.5);")
        build_module.build(["synth/test"], out_dir=self.out, update_lock=True)

        self.assertNotEqual(self.lock()["hashes"]["synth/test:main"], before)

    def test_pass_without_glsl_and_without_draw_mode_fails_the_build(self):
        self.serve()
        build_module.fetch_effect = lambda effect_id: {**simple_effect(effect_id), "programs": {}}

        with self.assertRaises(RuntimeError) as caught:
            build_module.build(["synth/test"], out_dir=self.out)

        self.assertIn("synth/test:main: missing GLSL program", str(caught.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_draw_mode_pass_is_kept_without_a_key_or_kernel(self):
        self.serve()
        effect = simple_effect()
        effect["programs"] = {}
        effect["passes"][0]["drawMode"] = "points"
        build_module.fetch_effect = lambda _effect_id: effect

        build_module.build(["synth/test"], out_dir=self.out)

        render_pass = self.metadata()["effects"]["synth/test"]["passes"][0]
        self.assertIsNone(render_pass["key"])
        self.assertEqual(render_pass["drawMode"], "points")
        self.assertEqual(self.lock()["hashes"], {})
        self.assertEqual(self.kernels(), [])

    def test_multi_output_pass_renames_color_to_frag_color(self):
        self.serve()
        effect = simple_effect()
        effect["passes"][0]["drawBuffers"] = 2
        effect["passes"][0]["outputs"] = {"color": "outputTex", "geoOut": "geoBuf"}
        build_module.fetch_effect = lambda _effect_id: effect

        build_module.build(["synth/test"], out_dir=self.out)

        outputs = self.metadata()["effects"]["synth/test"]["passes"][0]["outputs"]
        self.assertEqual(outputs, {"fragColor": "outputTex", "geoOut": "geoBuf"})


if __name__ == "__main__":
    unittest.main()
