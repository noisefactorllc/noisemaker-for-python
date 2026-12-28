"""CR-only line endings in shader/program text (LF-only DSL lexer stays as-is).

Three separate text handlers live in the 2.x CPU port:

* ``transpiler.preprocess._strip_comments`` / ``normalize`` + ``transpiler.lexer``
  operate on GLSL/WGSL *shader* sources. A ``//`` comment there ends at CR, LF or
  CRLF, so a file saved with bare-CR breaks keeps its uniforms, ``layout``
  outputs and ``main`` body instead of swallowing them into one comment.
* ``noisemaker_cpu.tiling._extract_shaders_pragma`` scans *program* text for the
  ``shaders <version>`` pragma. It must see a line start after a lone CR too.
* ``noisemaker_cpu.dsl.tokenizer.tokenize_dsl`` is the DSL lexer. It is LF-only
  by design (matching the JS port); these tests pin that so a '' fix here never
  changes DSL line-break semantics.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from noisemaker_cpu.dsl.tokenizer import tokenize_dsl
from noisemaker_cpu.tiling import _extract_shaders_pragma, compute_program_overlap
from transpiler import preprocess
from transpiler.lexer import tokenize

GLSL = """#version 300 es
precision highp float;
uniform float time;       // seconds
uniform vec2 resolution;  // viewport
layout(location = 0) out vec4 outXYZ;  // position
layout(location = 1) out vec4 outVel;
float ramp(float t) {
    // scale
    return t * 0.5;  // half
}
void main() {
    outXYZ = vec4(ramp(time), 0.0, 0.0, 1.0);
    outVel = vec4(resolution, 0.0, 0.0);
}
"""

WGSL = """// wgsl header
@group(0) @binding(0) var<uniform> time: f32;  // clock
@fragment fn main() -> @location(0) vec4<f32> {
    return vec4<f32>(time);  // passthrough
}
"""


def variants(text):
    return {
        "lf": text,
        "cr": text.replace("\n", "\r"),
        "crlf": text.replace("\n", "\r\n"),
    }


class StripCommentsCrTest(unittest.TestCase):
    def test_line_comment_stops_at_lone_cr(self):
        self.assertEqual(preprocess._strip_comments("float a; // n\rfloat b;"), "float a; \rfloat b;")

    def test_line_comment_stops_at_lf_and_crlf(self):
        self.assertEqual(preprocess._strip_comments("float a; // n\nfloat b;"), "float a; \nfloat b;")
        self.assertEqual(preprocess._strip_comments("float a; // n\r\nfloat b;"), "float a; \r\nfloat b;")

    def test_every_cr_line_comment_is_dropped(self):
        stripped = preprocess._strip_comments("a;//x\rb;//y\r")
        self.assertEqual(stripped.count("\r"), 2)
        self.assertNotIn("x", stripped)
        self.assertNotIn("y", stripped)

    def test_define_value_not_swallowed_by_cr_comment(self):
        self.assertEqual(preprocess._strip_comments("#define N 32 // c\rfloat a;"), "#define N 32 \rfloat a;")

    def test_block_comment_with_cr_body_removed(self):
        self.assertEqual(preprocess._strip_comments("/* a\rb */float c;").strip(), "float c;")

    def test_wgsl_cr_comments_stripped(self):
        for name, text in variants(WGSL).items():
            with self.subTest(name=name):
                stripped = preprocess._strip_comments(text)
                self.assertIn("var<uniform> time: f32;", stripped)
                self.assertIn("@fragment fn main()", stripped)
                self.assertNotIn("clock", stripped)
                self.assertNotIn("passthrough", stripped)


class NormalizeCrTest(unittest.TestCase):
    def setUp(self):
        self.lf = preprocess.normalize(GLSL, includes={})

    def test_cr_and_crlf_sources_match_lf_byte_for_byte(self):
        for name, text in variants(GLSL).items():
            with self.subTest(name=name):
                self.assertEqual(preprocess.normalize(text, includes={})["source"], self.lf["source"])

    def test_uniforms_and_entry_point_survive_cr(self):
        for name, text in variants(GLSL).items():
            with self.subTest(name=name):
                body = preprocess.normalize(text, includes={})["source"]
                self.assertIn("uniform float time;", body)
                self.assertIn("uniform vec2 resolution;", body)
                self.assertIn("void main()", body)
                self.assertNotIn("seconds", body)
                self.assertNotIn("viewport", body)

    def test_layout_outputs_kept_in_order_under_cr(self):
        self.assertEqual(self.lf["outputs"], ["outXYZ", "outVel"])
        for name, text in variants(GLSL).items():
            with self.subTest(name=name):
                self.assertEqual(preprocess.normalize(text, includes={})["outputs"], ["outXYZ", "outVel"])

    def test_include_after_cr_directive_expands(self):
        includes = {"shared/h.glsl": "float h() { return 1.0; }\n"}
        deps = {}
        expanded, deps = preprocess.expand_includes_with_deps(
            '// lead\r#include "shared/h.glsl"\runiform float a;\r', includes=includes, deps=deps
        )
        self.assertIn("float h()", expanded)
        self.assertEqual(list(deps), ["shared/h.glsl"])


class ShaderLexerCrTest(unittest.TestCase):
    def test_line_comment_ends_at_cr(self):
        for name, text in variants("float a; // c\nfloat b;").items():
            with self.subTest(name=name):
                values = [t.value for t in tokenize(text)]
                self.assertEqual(values[:5], ["float", "a", ";", "float", "b"])

    def test_cr_token_stream_matches_lf(self):
        lf = [t.value for t in tokenize(self.normalized())]
        for name, text in variants(self.normalized()).items():
            with self.subTest(name=name):
                self.assertEqual([t.value for t in tokenize(text)], lf)

    def test_block_comment_with_cr_keeps_following_token(self):
        values = [t.value for t in tokenize("/* a\rb */float c;")]
        self.assertEqual(values[:4], ["float", "c", ";", "<eof>"])

    @staticmethod
    def normalized():
        return preprocess.normalize(GLSL, includes={})["source"]


class ProgramPragmaCrTest(unittest.TestCase):
    def test_pragma_found_under_cr_and_crlf(self):
        for name, text in variants("search o0\nshaders 1.4.0\nrender o0\n").items():
            with self.subTest(name=name):
                self.assertEqual(_extract_shaders_pragma(text), "1.4.0")

    def test_indented_pragma_after_cr_break_found(self):
        self.assertEqual(_extract_shaders_pragma("search o0\r  shaders 2.1\r"), "2.1")

    def test_pragma_after_cr_comment_line_found(self):
        self.assertEqual(_extract_shaders_pragma("search o0\r// note\r\tshaders 2.0"), "2.0")

    def test_identifier_tail_is_not_a_pragma(self):
        self.assertIsNone(_extract_shaders_pragma("axshaders 3\r"))

    def test_legacy_pragma_blocks_tiling_under_cr(self):
        result = compute_program_overlap("search o0\rshaders 1.4.0\rrender o0", {})
        self.assertIs(result["canTile"], False)
        self.assertIn("legacy pragma", result["blockers"][0]["reason"])


class DslLexerStaysLfOnlyTest(unittest.TestCase):
    """The DSL lexer is LF-only by design; CR safety lives in the shader paths."""

    def test_line_comment_runs_to_end_of_input_on_lone_cr(self):
        values = [t["value"] for t in tokenize_dsl("let a=1; // c\rlet b=2;") if t["value"] is not None]
        self.assertEqual(values, [1.0])

    def test_same_program_with_lf_keeps_both_lets(self):
        values = [t["value"] for t in tokenize_dsl("let a=1; // c\nlet b=2;") if t["value"] is not None]
        self.assertEqual(values, [1.0, 2.0])

    def test_bare_cr_without_comment_is_plain_whitespace(self):
        values = [t["value"] for t in tokenize_dsl("let a=1;\rlet b=2;") if t["value"] is not None]
        self.assertEqual(values, [1.0, 2.0])


if __name__ == "__main__":
    unittest.main()
