"""Regression: string parameters enforce string type, declared choices, and
choice-key normalization.

Stdlib unittest only (no pytest), so ``python3 -m unittest tests.test_string_params``
actually exercises every case below. The ``src`` tree is put on ``sys.path``
here because the suite is also run standalone (no installed package, no
pytest conftest to do it).

Contract read off ``_coerce`` in ``src/noisemaker_cpu/renderer.py`` (string
branch, lines 376-390): a value that is not ``str`` raises
``TypeError('Parameter "<name>" must be a string')``; with a non-empty
``choices`` dict a value resolves through its last dotted segment as a choice
key (only when that key maps to a ``str``), then through an exact match against
a declared string value, and anything else raises ``TypeError`` listing the
string-valued keys. Strings are returned verbatim -- no escape decoding, no
trimming, no newline folding. At the DSL layer the tokenizer likewise keeps a
backslash plus the following character verbatim, so literal text and escapes
reach this branch unchanged.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError
from noisemaker_cpu.renderer import _coerce, _meta, render_dsl, render_effect

BS = "\\"  # one literal backslash


def _text_params():
    return _meta()["effects"]["filter/text"]["params"]


def _bg():
    return render_effect("synth/solid", {"color": [0, 0, 0]}, width=4, height=4)


FONT_MESSAGE = r'Parameter "font" must be one of nunito, sansSerif, serif, monospace, cursive, fantasy'
JUSTIFY_MESSAGE = r'Parameter "justify" must be one of left, center, right'


class StringTypeTest(unittest.TestCase):
    def test_coerce_rejects_non_string_values(self):
        params = _text_params()
        for param_name in ("font", "justify", "text", "style"):
            for bad_value in (123, True, False, 3.14, ["sans-serif"], {"font": "Nunito"}):
                with self.subTest(param_name=param_name, bad_value=bad_value):
                    with self.assertRaisesRegex(TypeError, rf'Parameter "{param_name}" must be a string'):
                        _coerce(params[param_name], bad_value, param_name)

    def test_coerce_rejects_non_string_without_name(self):
        with self.assertRaisesRegex(TypeError, r"^String parameter must be a string$"):
            _coerce({"type": "string"}, 5, None)

    def test_coerce_requires_a_string_even_for_a_defaultless_spec(self):
        with self.assertRaisesRegex(TypeError, r'Parameter "s" must be a string'):
            _coerce({"type": "string"}, None, "s")

    def test_coerce_keeps_rejecting_osc_automation_for_strings(self):
        with self.assertRaisesRegex(TypeError, r'Parameter "text" does not accept an osc\(\) automation value'):
            _coerce(_text_params()["text"], {"type": "Oscillator"}, "text")


class StringChoiceTest(unittest.TestCase):
    def test_coerce_rejects_invalid_font_choices(self):
        spec = _text_params()["font"]
        for bad_font in ("bogus", "", "font.Nunito", "sansSerif.", "font.bogus", "NUNITO"):
            with self.subTest(bad_font=bad_font):
                with self.assertRaisesRegex(TypeError, FONT_MESSAGE):
                    _coerce(spec, bad_font, "font")

    def test_coerce_rejects_invalid_justify_choices(self):
        spec = _text_params()["justify"]
        for bad_justify in ("bogus", "", "Center", "justify.bogus", "center."):
            with self.subTest(bad_justify=bad_justify):
                with self.assertRaisesRegex(TypeError, JUSTIFY_MESSAGE):
                    _coerce(spec, bad_justify, "justify")

    def test_coerce_normalizes_string_choices_and_preserves_freeform(self):
        params = _text_params()
        cases = [
            ("font", "sansSerif", "sans-serif"),
            ("font", "font.sansSerif", "sans-serif"),
            ("font", "a.b.sansSerif", "sans-serif"),
            ("font", "nunito", "Nunito"),
            ("font", "font.nunito", "Nunito"),
            ("font", "Nunito", "Nunito"),
            ("font", "sans-serif", "sans-serif"),
            ("font", None, "Nunito"),
            ("justify", "left", "left"),
            ("justify", "justify.left", "left"),
            ("justify", "justify.center", "center"),
            ("justify", "center", "center"),
            ("justify", None, "center"),
            ("text", "anything goes", "anything goes"),
            ("style", "italic bold", "italic bold"),
        ]
        for param_name, raw, expected in cases:
            with self.subTest(param_name=param_name, raw=raw):
                self.assertEqual(_coerce(params[param_name], raw, param_name), expected)

    def test_choice_key_wins_before_the_value_alias(self):
        # "center" is both a justify key and its value; the key path returns the
        # declared value, so a mapping whose value differs must win.
        spec = {"type": "string", "default": "a", "choices": {"center": "middle"}}
        self.assertEqual(_coerce(spec, "center", "mode"), "middle")
        self.assertEqual(_coerce(spec, "mode.center", "mode"), "middle")
        self.assertEqual(_coerce(spec, "middle", "mode"), "middle")

    def test_coerce_rejects_none_dropdown_group_heading_in_string_choices(self):
        spec = {"type": "string", "default": "a", "choices": {"Group:": None, "alpha": "a"}}
        self.assertEqual(_coerce(spec, "alpha", "mode"), "a")
        self.assertEqual(_coerce(spec, "mode.alpha", "mode"), "a")
        self.assertEqual(_coerce(spec, "a", "mode"), "a")
        with self.assertRaisesRegex(TypeError, r'Parameter "mode" must be one of alpha'):
            _coerce(spec, "Group:", "mode")


    def test_choice_keys_may_hold_unicode_quotes_and_line_breaks(self):
        cases = [
            ({"ünï": "Ünï"}, "ünï", "Ünï"),
            ({"ünï": "Ünï"}, "x.ünï", "Ünï"),
            ({'say "hi"': "greet"}, 'say "hi"', "greet"),
            ({"a\nb": "joined"}, "a\nb", "joined"),
            ({"a\r\nb": "joined"}, "a\r\nb", "joined"),
        ]
        for choices, raw, expected in cases:
            with self.subTest(choices=choices, raw=raw):
                spec = {"type": "string", "choices": choices}
                self.assertEqual(_coerce(spec, raw, "s"), expected)

    def test_declared_blank_choice_value_is_a_valid_target(self):
        spec = {"type": "string", "choices": {"blank": ""}}
        self.assertEqual(_coerce(spec, "blank", "s"), "")
        self.assertEqual(_coerce(spec, "s.blank", "s"), "")
        self.assertEqual(_coerce(spec, "", "s"), "")

    def test_non_dict_choices_are_treated_as_freeform(self):
        # Only a dict carries key/value aliases; anything else must not raise.
        for choices in (["a", "b"], ("a",), "ab", 0, True):
            with self.subTest(choices=choices):
                spec = {"type": "string", "choices": choices}
                self.assertEqual(_coerce(spec, "anything", "s"), "anything")

    def test_strings_with_choices_still_reject_a_missing_value(self):
        spec = {"type": "string", "choices": {"alpha": "a"}}
        with self.assertRaisesRegex(TypeError, r'Parameter "s" must be a string'):
            _coerce(spec, None, "s")


class StringLiteralEdgeCaseTest(unittest.TestCase):
    """Strings reach the parameter layer verbatim: no escape decoding, no
    trimming, LFs and CRLFs preserved, empty allowed where freeform."""

    def test_freeform_strings_are_preserved_verbatim(self):
        spec = _text_params()["text"]
        for raw in ("", "a\nb", "a\r\nb", "\t", "  pad  ", '"quoted"', BS + "n", "back" + BS + "slash", "ünïcode"):
            with self.subTest(raw=raw):
                self.assertEqual(_coerce(spec, raw, "text"), raw)

    def test_empty_string_is_a_valid_freeform_value(self):
        params = _text_params()
        self.assertEqual(_coerce(params["text"], "", "text"), "")
        self.assertEqual(_coerce(params["style"], "", "style"), "")
        self.assertEqual(self.style_default(params), "")

    def style_default(self, params):
        return _coerce(params["style"], None, "style")

    def test_render_effect_accepts_empty_and_multiline_text(self):
        bg = _bg()
        for text in ("", "line1\nline2", "line1\r\nline2", "say " + BS + '"hi"' + BS + '"', "  spaced  "):
            with self.subTest(text=text):
                out = render_effect(
                    "filter/text", {"text": text}, inputs={"inputTex": bg, "textTex": bg}, width=4, height=4
                )
                self.assertEqual((out.width, out.height), (4, 4))

    def test_render_dsl_preserves_string_literal_text_and_escapes(self):
        bg = _bg()
        prefix = "search synth, filter\n"
        # The tokenizer keeps a backslash plus the next character verbatim, so
        # the DSL text parameter sees two characters for "#BS#n".
        lines = [
            ('solid().text(text: "").write(o0)', ""),
            ('solid().text(text: "a' + BS + 'nb").write(o0)', "a" + BS + "nb"),
            ('solid().text(text: "say ' + BS + '"hi' + BS + '"").write(o0)', "say " + BS + '"hi' + BS + '"'),
            ('solid().text(text: """line1\nline2""").write(o0)', "line1\nline2"),
            ('solid().text(text: "' + BS + 't").write(o0)', BS + "t"),
        ]
        for line, expected in lines:
            with self.subTest(line=line):
                out = render_dsl(prefix + line + "\nrender(o0)\n", width=4, height=4, external_textures={"textTex": bg})
                self.assertEqual((out.width, out.height), (4, 4))
                self.assertEqual(self._compiled_text(prefix + line + "\nrender(o0)\n"), expected)

    def test_render_dsl_preserves_lone_cr_and_empty_triple_quoted_text(self):
        bg = _bg()
        prefix = "search synth, filter\n"
        cases = [
            ('solid().text(text: """""").write(o0)', ""),
            ('solid().text(text: """a' + "\r" + 'b""").write(o0)', "a\rb"),
            ('solid().text(text: """a' + "\r\n" + 'b""").write(o0)', "a\r\nb"),
            ('solid().text(text: "  ").write(o0)', "  "),
        ]
        for line, expected in cases:
            with self.subTest(line=line):
                out = render_dsl(prefix + line + "\nrender(o0)\n", width=4, height=4, external_textures={"textTex": bg})
                self.assertEqual((out.width, out.height), (4, 4))
                self.assertEqual(self._compiled_text(prefix + line + "\nrender(o0)\n"), expected)

    def test_render_dsl_rejects_an_unterminated_string_literal(self):
        bg = _bg()
        # A trailing lone backslash is kept verbatim by the tokenizer, so the
        # quote after it never closes the literal.
        source = "search synth, filter\nsolid().text(text: \"a" + BS + "\").write(o0)\nrender(o0)\n"
        with self.assertRaisesRegex(DslError, r"Unterminated string"):
            render_dsl(source, width=4, height=4, external_textures={"textTex": bg})

    @staticmethod
    def _compiled_text(source):
        from noisemaker_cpu.dsl.compiler import compile_dsl

        program = compile_dsl(source, _meta()["effects"])
        for chain in program["chains"]:
            for step in chain["steps"]:
                params = step.get("params") or {}
                if "text" in params:
                    return params["text"]
        raise AssertionError("no text parameter compiled from " + source)

    def test_render_effect_rejects_invalid_string_parameters(self):
        bg = _bg()
        cases = [
            ({"text": "hi", "font": "bogus"}, r'Parameter "font" must be one of'),
            ({"text": "hi", "font": "font.Nunito"}, r'Parameter "font" must be one of'),
            ({"text": "hi", "font": 123}, r'Parameter "font" must be a string'),
            ({"text": 123}, r'Parameter "text" must be a string'),
            ({"text": "hi", "justify": "bogus"}, r'Parameter "justify" must be one of'),
            ({"text": "hi", "justify": "Center"}, r'Parameter "justify" must be one of'),
            ({"text": "hi", "justify": ""}, r'Parameter "justify" must be one of'),
            ({"text": "hi", "font": "NUNITO "}, r'Parameter "font" must be one of'),
        ]
        for params, pattern in cases:
            with self.subTest(params=params):
                with self.assertRaisesRegex(TypeError, pattern):
                    render_effect(
                        "filter/text", params, inputs={"inputTex": bg, "textTex": bg}, width=4, height=4
                    )

    def test_render_effect_accepts_valid_string_parameters(self):
        bg = _bg()
        for params in (
            {"text": "hi", "font": "sansSerif", "justify": "justify.left"},
            {"text": "hi", "font": "font.nunito", "justify": "center"},
            {"text": "free-form text", "style": "italic bold", "font": "sans-serif", "justify": "right"},
        ):
            with self.subTest(params=params):
                out = render_effect(
                    "filter/text", params, inputs={"inputTex": bg, "textTex": bg}, width=4, height=4
                )
                self.assertEqual((out.width, out.height), (4, 4))

    def test_render_dsl_rejects_invalid_string_parameters(self):
        bg = _bg()
        cases = [
            ('solid().text(text: "hi", justify: "bogus").write(o0)', r'Parameter "justify" must be one of'),
            ('solid().text(text: "hi", font: "bogus").write(o0)', r'Parameter "font" must be one of'),
            ('solid().text(text: "hi", font: font.bogus).write(o0)', r'Parameter "font" must be one of'),
            ('solid().text(text: "hi", font: 123).write(o0)', r'Parameter "font" must be a string'),
            ('solid().text(text: "hi", justify: justify).write(o0)', r'Parameter "justify" must be one of'),
            ('solid().text(text: 1 + 2).write(o0)', r'Parameter "text" must be a string'),
        ]
        for dsl_line, pattern in cases:
            with self.subTest(dsl_line=dsl_line):
                source = f"search synth, filter\n{dsl_line}\nrender(o0)\n"
                with self.assertRaisesRegex(TypeError, pattern):
                    render_dsl(source, width=4, height=4, external_textures={"textTex": bg})

    def test_render_dsl_accepts_valid_string_choices(self):
        bg = _bg()
        for dsl_line in (
            'solid().text(text: "hi", font: "sansSerif", justify: "center").write(o0)',
            'solid().text(text: "hi", font: font.sansSerif, justify: justify.left).write(o0)',
            'solid().text(text: "hi", font: "Nunito", justify: "right").write(o0)',
        ):
            with self.subTest(dsl_line=dsl_line):
                source = f"search synth, filter\n{dsl_line}\nrender(o0)\n"
                out = render_dsl(source, width=4, height=4, external_textures={"textTex": bg})
                self.assertEqual((out.width, out.height), (4, 4))


if __name__ == "__main__":
    unittest.main()
