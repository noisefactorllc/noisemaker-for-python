"""Lone-CR (\\r) line endings must not smuggle the shader into a comment.

The glsl preprocessor and the glsl lexer both end a `//` comment at a LF only.
A file saved with bare-CR breaks would then lose every token after the first
comment, and — worse — `normalize` would emit an empty body with the default
`fragColor` output, silently dropping `layout(location = ...)` MRT declarations.
These tests pin CR-only input to the LF result byte for byte.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from transpiler import preprocess
from transpiler.lexer import tokenize

SHADER = """#version 300 es
// header note
precision highp float;
#define MAX_PAIRS 32  // trailing note
#include "shared/helper.glsl"
layout(location = 0) out vec4 outXYZ;
layout(location = 1) out vec4 outVel;
layout(location = 2) out vec4 outRGBA;
uniform float time;
#if MAX_PAIRS > 16
float big() { return 1.0; }
#else
float big() { return 0.0; }
#endif
/* block
   comment */
void main() {
    outXYZ = vec4(big());
    outVel = vec4(time);
    outRGBA = vec4(1.0);
}
"""

INCLUDES = {"shared/helper.glsl": "float helper() { return 2.0; }\n"}


def variants(text):
    return {
        "lf": text,
        "cr": text.replace("\n", "\r"),
        "crlf": text.replace("\n", "\r\n"),
    }


class StripCommentsTest(unittest.TestCase):
    def test_line_comment_stops_at_lone_cr(self):
        stripped = preprocess._strip_comments("float a; // note\rfloat b;")
        self.assertEqual(stripped, "float a; \rfloat b;")

    def test_line_comment_stops_at_crlf(self):
        stripped = preprocess._strip_comments("float a; // note\r\nfloat b;")
        self.assertEqual(stripped, "float a; \r\nfloat b;")

    def test_block_comment_removed_with_cr_body(self):
        stripped = preprocess._strip_comments("/* a\rb */float c;")
        self.assertEqual(stripped.strip(), "float c;")


class NormalizeCrTest(unittest.TestCase):
    def setUp(self):
        self.lf = preprocess.normalize(SHADER, includes=INCLUDES)

    def test_cr_and_crlf_match_lf_source(self):
        for name, text in variants(SHADER).items():
            with self.subTest(name=name):
                self.assertEqual(preprocess.normalize(text, includes=INCLUDES)["source"], self.lf["source"])

    def test_layout_outputs_preserved_in_order(self):
        self.assertEqual(self.lf["outputs"], ["outXYZ", "outVel", "outRGBA"])
        for name, text in variants(SHADER).items():
            with self.subTest(name=name):
                self.assertEqual(preprocess.normalize(text, includes=INCLUDES)["outputs"], self.lf["outputs"])

    def test_directives_and_macro_branch_survive(self):
        for name, text in variants(SHADER).items():
            with self.subTest(name=name):
                body = preprocess.normalize(text, includes=INCLUDES)["source"]
                self.assertIn("float helper() { return 2.0; }", body)
                self.assertIn("float big() { return 1.0; }", body)
                self.assertNotIn("return 0.0;", body)
                self.assertNotIn("note", body)
                self.assertNotIn("MAX_PAIRS", body)

    def test_include_directive_recognized_after_cr(self):
        # An #include that follows a CR break must still be expanded, not left
        # as literal text inside a comment.
        deps = {}
        expanded, deps = preprocess.expand_includes_with_deps(
            "uniform float a;\r#include \"shared/helper.glsl\"\r", includes=INCLUDES, deps=deps
        )
        self.assertIn("float helper()", expanded)
        self.assertEqual(list(deps), ["shared/helper.glsl"])


class LexerCrCommentTest(unittest.TestCase):
    def test_line_comment_ends_at_cr(self):
        for name, text in variants("float a; // c\nfloat b;").items():
            with self.subTest(name=name):
                values = [t.value for t in tokenize(text)]
                self.assertEqual(values[:5], ["float", "a", ";", "float", "b"])

    def test_cr_and_crlf_token_streams_match_lf(self):
        body = preprocess.normalize(SHADER, includes=INCLUDES)["source"]
        lf = [t.value for t in tokenize(body)]
        self.assertIn("outXYZ", lf)
        for name, text in variants(body).items():
            with self.subTest(name=name):
                self.assertEqual([t.value for t in tokenize(text)], lf)

    def test_block_comment_with_cr_keeps_following_token(self):
        values = [t.value for t in tokenize("/* a\rb */float c;")]
        self.assertEqual(values[:4], ["float", "c", ";", "<eof>"])


if __name__ == "__main__":
    unittest.main()
