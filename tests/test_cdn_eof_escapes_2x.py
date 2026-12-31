"""End-of-input and number-token edges in the CDN bundle scanner.

Pins the parts of ``transpiler/cdn.py``'s text scan that a truncated or
hostile bundle body reaches without any network access:

* ``_skip_string`` never returns an index past ``len(text)``; a literal
  ending in a backslash escape used to advance one character too far, so
  callers slicing ``text[start:end]`` silently dropped the trailing
  backslash. There is no way to tell a closed literal from one that ran to
  the end from that index, so ``_scan_string`` also reports whether a close
  was found;
* an unterminated backtick template therefore keeps every character of its
  source: an unclosed ``glsl:`` body used to lose its last character to the
  unconditional ``end - 1`` slice that strips the closing backtick;
* ``_extract_balanced`` never reaches its "close" when a literal inside the
  scan is unterminated, so the truncated input fails closed with
  ``ValueError`` instead of returning a partial object;
* ``_sanitize_bare_identifiers`` copies number tokens whole, so the
  exponent, hex, binary, octal and ``Infinity``/``NaN`` digits are not
  mistaken for a value-position bare identifier and replaced with ``0``.

Stdlib unittest only; no pytest. ``json5`` is stubbed only when the real
package is absent, mirroring how the build extra supplies it in CI.
"""

from __future__ import annotations

import json
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if "json5" not in sys.modules:
    try:
        import json5  # noqa: F401
    except ModuleNotFoundError:
        stub = types.ModuleType("json5")
        stub.loads = json.loads
        sys.modules["json5"] = stub

from transpiler import cdn


class SkipStringEofTest(unittest.TestCase):
    def test_trailing_backslash_stays_within_the_text(self):
        text = '{"a":"\\'
        self.assertEqual(len(text), 7)
        self.assertEqual(cdn._skip_string(text, 5), 7)
        self.assertEqual(cdn._scan_string(text, 5), (7, False))

    def test_unterminated_literal_returns_end_of_text(self):
        self.assertEqual(cdn._skip_string('"abc', 0), 4)
        self.assertEqual(cdn._skip_string("'abc", 0), 4)

    def test_unterminated_backtick_literal_returns_end_of_text(self):
        text = "`ab\\\\"
        self.assertEqual(len(text), 5)
        self.assertEqual(cdn._skip_string(text, 0), 5)

    def test_terminated_literal_returns_index_past_the_quote(self):
        self.assertEqual(cdn._skip_string('"ab"c', 0), 4)
        self.assertEqual(cdn._skip_string(r'"a\"b"x', 0), 6)
        self.assertEqual(cdn._scan_string('"ab"c', 0), (4, True))

    def test_escaped_trailing_backslash_is_not_one_past_the_text(self):
        text = "`ab\\\\"
        self.assertEqual(len(text), 5)
        self.assertLessEqual(cdn._skip_string(text, 0), len(text))


class ExtractProgramsEofTest(unittest.TestCase):
    def test_unterminated_glsl_template_keeps_its_last_character(self):
        text = "x:{glsl:`abcde\\"
        self.assertEqual(cdn._extract_programs(text), {"x": "abcde\\"})

    def test_unterminated_glsl_template_keeps_every_character(self):
        self.assertEqual(cdn._extract_programs("x:{glsl:`abcde"), {"x": "abcde"})

    def test_terminated_glsl_template_is_unwrapped(self):
        self.assertEqual(cdn._extract_programs("x:{glsl:`void main(){}`}"), {"x": "void main(){}"})

    def test_empty_glsl_template_is_kept(self):
        self.assertEqual(cdn._extract_programs("x:{glsl:``}"), {"x": ""})


class ExtractBalancedEofTest(unittest.TestCase):
    def test_rejects_a_non_opener(self):
        with self.assertRaises(ValueError):
            cdn._extract_balanced("abc", 0)
        with self.assertRaises(ValueError):
            cdn._extract_balanced("", 0)

    def test_returns_object_slice_and_unwraps_nested_delimiters(self):
        self.assertEqual(cdn._extract_balanced("{a:1}", 0), "{a:1}")
        self.assertEqual(cdn._extract_balanced("x[{a:[1]}], y", 1), "[{a:[1]}]")

    def test_brackets_inside_strings_do_not_shift_the_depth(self):
        self.assertEqual(cdn._extract_balanced('{a:"}]",b:1}', 0), '{a:"}]",b:1}')

    def test_unterminated_open_raises(self):
        with self.assertRaises(ValueError):
            cdn._extract_balanced("{a:{b:1}", 0)

    def test_unterminated_literal_inside_the_scan_fails_closed(self):
        # The scan stops at the end of the text without ever seeing the
        # closing brace, so the truncated object is an error, not a partial.
        with self.assertRaises(ValueError):
            cdn._extract_balanced('{a:"abc', 0)
        with self.assertRaises(ValueError):
            cdn._extract_balanced("{a:`abc", 0)
        with self.assertRaises(ValueError):
            cdn._extract_balanced('{a:"abc\\', 0)

    def test_mismatched_closer_is_accepted_by_depth_count(self):
        # Documented tolerance: this is a depth scan, not a JS parser.
        self.assertEqual(cdn._extract_balanced("{a:1]", 0), "{a:1]")


class SanitizerBoundaryTest(unittest.TestCase):
    def test_scientific_notation_survives_bare_identifier_sanitizing(self):
        # Text-level assertion so the case runs without the real json5 parser.
        self.assertEqual(
            cdn._sanitize_bare_identifiers("{small:5e-4, large:1E+3, computed:moduleConstant}"),
            "{small:5e-4, large:1E+3, computed:0}",
        )

    def test_exponent_tail_is_not_treated_as_an_identifier(self):
        for source in ("{a:1e5}", "{a:1.5e-3}", "{a:.5e3}", "{a:-1e3}"):
            self.assertEqual(cdn._sanitize_bare_identifiers(source), source)

    def test_radix_and_non_finite_literals_survive(self):
        for source in ("{min:0x1E}", "{mask:0b1010}", "{mode:0o17}", "{a:Infinity}", "{b:-Infinity}", "{c:NaN}"):
            self.assertEqual(cdn._sanitize_bare_identifiers(source), source)

    def test_identifier_keys_and_valued_barewords_are_separated(self):
        self.assertEqual(cdn._sanitize_bare_identifiers("{e5:1, e:2}"), "{e5:1, e:2}")
        self.assertEqual(cdn._sanitize_bare_identifiers("{a:Infinityx}"), "{a:0}")

    def test_quoted_exponent_text_is_not_rewritten(self):
        self.assertEqual(cdn._sanitize_bare_identifiers("{a:'5e-4'}"), "{a:'5e-4'}")

    def test_boolean_and_null_identifiers_survive(self):
        self.assertEqual(cdn._sanitize_bare_identifiers("{a:true,b:null,c:nope}"), "{a:true,b:null,c:0}")


if __name__ == "__main__":
    unittest.main()
