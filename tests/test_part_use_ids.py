"""Part/use scoped element keys and reused-let _id rejection (oracle parity).

Written against stdlib `unittest` so `python3 -m unittest tests/test_part_use_ids.py`
really runs them; the earlier pytest-function form raised ModuleNotFoundError
at import time in a plain interpreter.
"""

from __future__ import annotations

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.dsl.compiler import ELEMENT_IDENTITY, element_identity, element_state_key
from noisemaker_cpu.renderer import _meta, render_dsl
from noisemaker_cpu.surface import Surface


def _effects():
    return _meta()["effects"]


class ElementIdentityTest(unittest.TestCase):
    def test_element_identity_and_state_key_match_oracle_format(self):
        self.assertEqual(element_state_key("pond", "synth.reactionDiffusion"), "id_pond@synth.reactionDiffusion")
        self.assertEqual(element_identity({"element_id": "pond"}), "pond")
        self.assertEqual(element_identity({"element_id": "pond", "idScope": "left/inner"}), "left/inner/pond")
        pattern = re.compile(f"^{ELEMENT_IDENTITY}$")
        self.assertIsNotNone(pattern.match("pond"))
        self.assertIsNotNone(pattern.match("left'/inner/pond_2"))
        self.assertIsNone(pattern.match("9bad"))
        self.assertIsNone(pattern.match(""))
        # A trailing slash or an empty scope segment is not a valid identity.
        self.assertIsNone(pattern.match("left/"))
        self.assertIsNone(pattern.match("/pond"))


class PartScopeTest(unittest.TestCase):
    def test_part_use_scopes_element_keys_by_enclosing_use_path(self):
        source = (
            "search synth, filter\n"
            "part layer {\n"
            '  noise(_id: "rd").write(o0)\n'
            "}\n"
            'use(layer, _id: "left")\n'
            'use(layer, _id: "right")\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(
            plan["elementKeys"],
            {
                "left/rd": {"op": "synth.noise", "key": "id_left/rd@synth.noise"},
                "right/rd": {"op": "synth.noise", "key": "id_right/rd@synth.noise"},
            },
        )

        left_step = plan["chains"][0]["steps"][0]
        right_step = plan["chains"][1]["steps"][0]
        self.assertEqual(left_step["idScope"], "left")
        self.assertEqual(left_step["state_key"], "id_left/rd@synth.noise")
        self.assertEqual(right_step["idScope"], "right")
        self.assertEqual(right_step["state_key"], "id_right/rd@synth.noise")
        self.assertFalse([d for d in plan["diagnostics"] if d["code"] == "S010"])

    def test_nested_part_use_and_in_chain_use_scope_element_keys(self):
        # A use nested inside another part's body, and a use reached through a
        # chain, both compose the whole use path into the identity.
        source = (
            "search synth, filter\n"
            "part inner {\n"
            '  noise(_id: "rd")\n'
            "}\n"
            "part outer {\n"
            '  use(inner, _id: "mid").write(o1)\n'
            "}\n"
            "part post {\n"
            '  .invert(_id: "flip")\n'
            "}\n"
            "part post_wrap {\n"
            '  .use(post, _id: "fx")\n'
            "}\n"
            'use(outer, _id: "top")\n'
            'read(o1).use(post_wrap, _id: "wrap").write(o0)\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(
            plan["elementKeys"],
            {
                "top/mid/rd": {"op": "synth.noise", "key": "id_top/mid/rd@synth.noise"},
                "wrap/fx/flip": {"op": "filter.invert", "key": "id_wrap/fx/flip@filter.invert"},
            },
        )
        self.assertEqual(plan["chains"][0]["steps"][0]["idScope"], "top/mid")
        self.assertEqual(plan["chains"][1]["steps"][1]["idScope"], "wrap/fx")

    def test_element_id_with_slash_is_rejected_so_scope_paths_stay_unambiguous(self):
        # _id: is a single segment; only use() may contribute '/'-joined scope.
        # Accepting a slash here would let a hand-written identity collide with
        # a composed use path.
        for bad in ("left/rd", "pond/"):
            with self.subTest(element_id=bad):
                source = f'search synth\nnoise(_id: "{bad}").write(o0)\nrender(o0)\n'
                with self.assertRaisesRegex(DslError, "S001"):
                    compile_dsl(source, _effects())

    def test_part_use_rejects_mismatched_statement_and_chain_forms(self):
        bare_nested = (
            "search synth\n"
            "part inner {\n"
            '  noise(_id: "rd").write(o1)\n'
            "}\n"
            "part outer {\n"
            '  use(inner, _id: "mid")\n'
            "}\n"
            'use(outer, _id: "top")\n'
            "render(o1)\n"
        )
        with self.assertRaisesRegex(DslError, "part 'outer' continues a chain; use it in a chain"):
            compile_dsl(bare_nested, _effects())

        in_chain_after_read = (
            "search synth\n"
            "part p {\n"
            '  noise(_id: "n").write(o0)\n'
            "}\n"
            'read(o1).use(p, _id: "a").write(o2)\n'
            "render(o2)\n"
        )
        with self.assertRaisesRegex(DslError, "part 'p' holds statements; use it on its own, as use\\(p\\)"):
            compile_dsl(in_chain_after_read, _effects())

        in_chain_starter = (
            "search synth, filter\n"
            "part p {\n"
            '  noise(_id: "n").write(o0)\n'
            "}\n"
            'use(p, _id: "a").invert().write(o1)\n'
            "render(o1)\n"
        )
        with self.assertRaisesRegex(DslError, "part 'p' holds statements; use it on its own, as use\\(p\\)"):
            compile_dsl(in_chain_starter, _effects())

    def test_part_inner_id_requires_id_on_enclosing_use(self):
        source = (
            "search synth\n"
            "part layer {\n"
            '  noise(_id: "rd").write(o0)\n'
            "}\n"
            "use(layer)\n"
            "render(o0)\n"
        )
        with self.assertRaisesRegex(DslError, "an _id: inside a part needs an _id: on every use of that part"):
            compile_dsl(source, _effects())


class ReusedLetIdTest(unittest.TestCase):
    def test_reused_let_partial_with_id_raises_dsl_error(self):
        source = (
            "search synth\n"
            'let base = noise(_id: "base")\n'
            "base().write(o1)\n"
            "base().write(o0)\n"
            "render(o0)\n"
        )
        with self.assertRaisesRegex(DslError, r'_id: "base" is in a .let. value used more than once'):
            compile_dsl(source, _effects())

        aliased = (
            "search synth\n"
            'let base = noise(_id: "photo")\n'
            "let alias = base\n"
            "base().write(o1)\n"
            "alias().write(o0)\n"
            "render(o0)\n"
        )
        with self.assertRaisesRegex(DslError, r'_id: "photo" is in a .let. value used more than once'):
            compile_dsl(aliased, _effects())

        single_use = (
            "search synth\n"
            'let base = noise(_id: "base")\n'
            "base().write(o0)\n"
            "render(o0)\n"
        )
        plan = compile_dsl(single_use, _effects())
        self.assertEqual(plan["elementKeys"], {"base": {"op": "synth.noise", "key": "id_base@synth.noise"}})

    def test_reused_let_partial_succeeds_when_call_site_overrides_id(self):
        source = (
            "search synth\n"
            'let base = noise(_id: "first")\n'
            "base().write(o1)\n"
            'base(_id: "second").write(o0)\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(
            plan["elementKeys"],
            {
                "first": {"op": "synth.noise", "key": "id_first@synth.noise"},
                "second": {"op": "synth.noise", "key": "id_second@synth.noise"},
            },
        )


class ScopedMediaTest(unittest.TestCase):
    def test_scoped_element_keys_propagate_to_media_steps_and_rendering(self):
        source = (
            "search synth, mixer\n"
            "part card {\n"
            "  let out = o1\n"
            '  media(_id: "photo", imageSize: vec2(1, 1)).write(out)\n'
            "}\n"
            'use(card, _id: "left", out: o1)\n'
            'use(card, _id: "right", out: o2)\n'
            "read(o1).blendMode(blendTex: read(o2), mode: mix, mix: 0.5).write(o0)\n"
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(
            plan["elementKeys"],
            {
                "left/photo": {
                    "op": "synth.media",
                    "key": "id_left/photo@synth.media",
                    "mediaTextureId": "id_left/photo@synth.media_imageTex",
                },
                "right/photo": {
                    "op": "synth.media",
                    "key": "id_right/photo@synth.media",
                    "mediaTextureId": "id_right/photo@synth.media_imageTex",
                },
            },
        )
        self.assertEqual(
            plan["mediaSteps"],
            [
                {
                    "stepIndex": 0,
                    "op": "synth.media",
                    "textureId": "id_left/photo@synth.media_imageTex",
                    "externalTexture": "imageTex",
                    "stateKey": "id_left/photo@synth.media",
                    "id": "left/photo",
                },
                {
                    "stepIndex": 2,
                    "op": "synth.media",
                    "textureId": "id_right/photo@synth.media_imageTex",
                    "externalTexture": "imageTex",
                    "stateKey": "id_right/photo@synth.media",
                    "id": "right/photo",
                },
            ],
        )

        red = Surface.from_rgba8(1, 1, bytes([255, 0, 0, 255]))
        blue = Surface.from_rgba8(1, 1, bytes([0, 0, 255, 255]))
        out = render_dsl(
            source,
            width=1,
            height=1,
            external_textures={
                "id_left/photo@synth.media_imageTex": red,
                "id_right/photo@synth.media_imageTex": blue,
            },
        ).to_rgba8()
        self.assertEqual(list(out), [127, 0, 128, 255])

    def test_duplicate_id_within_same_part_scope_emits_s010_and_falls_back(self):
        source = (
            "search synth, filter\n"
            "part dup_part {\n"
            '  noise(_id: "same").invert(_id: "same").write(o0)\n'
            "}\n"
            'use(dup_part, _id: "slot")\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        s010 = [d for d in plan["diagnostics"] if d["code"] == "S010" and d["severity"] == "warning"]
        self.assertEqual(len(s010), 1)
        self.assertEqual(plan["elementKeys"], {"slot/same": {"op": "synth.noise", "key": "id_slot/same@synth.noise"}})
        self.assertEqual(plan["chains"][0]["steps"][0]["state_key"], "id_slot/same@synth.noise")
        self.assertNotIn("state_key", plan["chains"][0]["steps"][1])

    def test_duplicate_media_id_drops_the_second_state_key_but_keeps_both_steps(self):
        # Two media calls share one _id: the first keeps the keyed identity, the
        # second falls back to a positional texture so the two draws cannot share
        # a media state key.
        source = (
            "search synth\n"
            "part card {\n"
            '  media(_id: "same", imageSize: vec2(1, 1)).write(o1)\n'
            '  media(_id: "same", imageSize: vec2(1, 1)).write(o0)\n'
            "}\n"
            'use(card, _id: "slot")\n'
            "render(o0)\n"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(len([d for d in plan["diagnostics"] if d["code"] == "S010"]), 1)
        self.assertEqual(list(plan["elementKeys"]), ["slot/same"])
        first, second = plan["mediaSteps"]
        self.assertEqual(first["textureId"], "id_slot/same@synth.media_imageTex")
        self.assertEqual(second.get("stateKey"), None)
        self.assertNotEqual(first["textureId"], second["textureId"])


if __name__ == "__main__":
    unittest.main()
