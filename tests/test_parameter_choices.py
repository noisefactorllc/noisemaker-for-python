"""Regression: numeric/member/enum choice validation and normalization.

Stdlib unittest only (no pytest), so
``python3 -m unittest tests.test_parameter_choices`` runs standalone and the
whole file is actually exercised. Contract read off ``_coerce`` in
``src/noisemaker_cpu/renderer.py`` (numeric branch lines 337-371, string branch
376-391):

* a numeric (int/enum/member) value resolves through an *exact* choice key, then
  through its last dotted segment, then through numeric parsing;
* a ``None`` choice value is a dropdown group heading and is never selectable,
  but is also omitted from the "must be one of" message;
* a string value with a non-empty ``choices`` dict resolves through its last
  dotted segment as a key, then only through an *exact* match of a declared
  string value -- headers, other choice values and free text raise``TypeError``.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError
from noisemaker_cpu.renderer import ParameterRangeError, _coerce, _meta, render_dsl, render_effect


def _error_message(exc_type, call):
    try:
        call()
    except exc_type as exc:  # noqa: PERF203 - explicit message assertions
        return str(exc)
    raise AssertionError("expected " + exc_type.__name__)


class IntegerChoiceTest(unittest.TestCase):
    def test_render_effect_rejects_unknown_integer_choice(self):
        choices = _meta()["effects"]["synth/noise"]["params"]["type"]["choices"]
        message = f'Parameter "type" must be one of {", ".join(choices)}'
        for value in ("not_a_noise_type", "noise.not_a_noise_type"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, f"^{re.escape(message)}$"):
                    render_effect("synth/noise", {"type": value}, width=2, height=2)

    def test_render_dsl_rejects_unknown_integer_choice(self):
        cases = [
            ("not_a_noise_type", ValueError, 'Parameter "type" must be one of'),
            ("noise.not_a_noise_type", DslError, "Cannot resolve enum value for 'type': 'noise.not_a_noise_type'"),
            ('"not_a_noise_type"', DslError, "String literal not allowed for numeric parameter 'type'"),
        ]
        for value, exc_type, pattern in cases:
            program = f"search synth\nnoise(type: {value}).write(o0)\nrender(o0)"
            with self.subTest(value=value):
                with self.assertRaisesRegex(exc_type, re.escape(pattern)):
                    render_dsl(program, width=2, height=2)

    def test_render_rejects_unknown_member_choice(self):
        message = 'Parameter "index" must be one of none, seventiesShirt'
        for entrypoint in ("effect", "dsl"):
            with self.subTest(entrypoint=entrypoint):
                with self.assertRaisesRegex(ValueError, message):
                    if entrypoint == "effect":
                        render_effect("filter/palette", {"index": "palette.not_a_palette"}, width=2, height=2)
                    else:
                        render_dsl(
                            "search synth, filter\nsolid().palette(index: palette.not_a_palette).write(o0)\n"
                            "render(o0)",
                            width=2,
                            height=2,
                        )

    def test_render_rejects_choice_group_heading_with_valid_choice_names(self):
        spec = _meta()["effects"]["classicNoisedeck/effects"]["params"]["flip"]
        choices = ", ".join(key for key, value in spec["choices"].items() if value is not None)
        message = f'Parameter "flip" must be one of {choices}'
        with self.assertRaisesRegex(ValueError, f"^{re.escape(message)}$"):
            render_effect("classicNoisedeck/effects", {"flip": "Flip:"}, width=2, height=2)
        with self.assertRaisesRegex(DslError, "String literal not allowed for numeric parameter 'flip'"):
            render_dsl(
                'search synth, classicNoisedeck\nsolid().effects(flip: "Flip:").write(o0)\nrender(o0)',
                width=2,
                height=2,
            )


class NumericChoiceContractTest(unittest.TestCase):
    def test_rejects_unknown_names_and_group_headings(self):
        for kind in ("int", "enum", "member"):
            for value in ("missing", "group", "mode.group"):
                spec = {"type": kind, "choices": {"group": None, "first": 0, "second": 2}}
                with self.subTest(kind=kind, value=value):
                    with self.assertRaisesRegex(ValueError, r'^Parameter "mode" must be one of first, second$'):
                        _coerce(spec, value, "mode")

    def test_preserves_valid_names_and_numeric_values(self):
        for kind in ("int", "enum", "member"):
            for value, expected in (("first", 0), ("mode.second", 2), ("2", 2), (2, 2)):
                spec = {"type": kind, "choices": {"group": None, "first": 0, "second": 2}}
                with self.subTest(kind=kind, value=value):
                    self.assertEqual(_coerce(spec, value, "mode"), expected)

    def test_int_choice_numeric_string_preserves_discrete_int_coercion(self):
        spec = {"type": "int", "choices": {"group": None, "first": 0, "second": 3}}
        self.assertEqual(_coerce(spec, "2.5", "mode"), 3)
        self.assertEqual(_coerce(spec, "-2.5", "mode"), -2)
        with self.assertRaisesRegex(ParameterRangeError, r"2\^24"):
            _coerce(spec, "16777216", "mode")

    def test_choice_value_still_passes_through_the_declared_range(self):
        spec = {"type": "int", "choices": {"big": 99}, "min": 0, "max": 10}
        with self.assertRaisesRegex(ParameterRangeError, r'must be at most 10'):
            _coerce(spec, "big", "mode")

    def test_exact_dotted_choice_key_wins_over_last_segment(self):
        spec = {"type": "int", "choices": {"group.first": 4, "first": 9}}
        self.assertEqual(_coerce(spec, "group.first", "mode"), 4)
        self.assertEqual(_coerce(spec, "mode.first", "mode"), 9)
        self.assertEqual(_coerce(spec, "first", "mode"), 9)

    def test_member_without_inline_choices_preserves_bundle_default_fallback(self):
        for choices in (None, {}):
            spec = {"type": "member", "default": "palette.brushedMetal"}
            if choices is not None:
                spec["choices"] = choices
            with self.subTest(choices=choices):
                self.assertEqual(_coerce(spec, None, "index"), 0)
                self.assertEqual(_coerce(spec, "palette.brushedMetal", "index"), 0)

    def test_shared_enum_member_default_when_enum_is_declared(self):
        spec = {"type": "member", "enum": "palette", "default": "palette.brushedMetal"}
        self.assertEqual(_coerce(spec, None, "index"), 7)
        self.assertEqual(_coerce(spec, "heatmap", "index"), 19)
        self.assertEqual(_coerce(spec, "palette.heatmap", "index"), 19)


class FloatChoiceTest(unittest.TestCase):
    """Float params that declare choices resolve names like the int branch."""

    choices = {"none": 0, "fwd": 1, "back": -1}

    def test_named_choices_and_numeric_strings_still_resolve(self):
        spec = {"type": "float", "default": 0, "choices": dict(self.choices)}
        for raw, expected in (("fwd", 1.0), ("back", -1.0), ("none", 0.0),
                              ("rotation.fwd", 1.0), (1, 1.0), ("-1", -1.0), (None, 0.0)):
            with self.subTest(raw=raw):
                self.assertEqual(_coerce(spec, raw, "rotation"), expected)

    def test_unknown_name_reports_the_selectable_names(self):
        spec = {"type": "float", "default": 0, "choices": dict(self.choices)}
        for raw in ("bogus", "rotation.bogus", "", "1x"):
            with self.subTest(raw=raw):
                self.assertEqual(
                    _error_message(ValueError, lambda: _coerce(spec, raw, "rotation")),
                    'Parameter "rotation" must be one of none, fwd, back',
                )

    def test_group_heading_is_rejected_with_the_same_message(self):
        spec = {"type": "float", "choices": {"Dir:": None, "fwd": 1}}
        with self.assertRaisesRegex(ValueError, r'^Parameter "rotation" must be one of fwd$'):
            _coerce(spec, "Dir:", "rotation")
        self.assertEqual(_coerce(spec, "fwd", "rotation"), 1.0)

    def test_no_choices_keeps_the_plain_parse_error(self):
        with self.assertRaisesRegex(ValueError, r"could not convert string to float"):
            _coerce({"type": "float"}, "bogus", "amount")

    def test_non_string_with_choices_stays_a_type_error(self):
        # Only text can spell a choice name: a dict/list/None must not be
        # reported as an unknown choice (regression: the choice-list ValueError
        # supplanted float()'s TypeError and disagreed with int/enum).
        spec = {"type": "float", "default": 0, "choices": dict(self.choices)}
        spec_no_default = {"type": "float", "choices": dict(self.choices)}
        for bad_value in (["1"], {"fwd": 1}, object()):
            with self.subTest(bad_value=type(bad_value).__name__):
                with self.assertRaises(TypeError) as ctx:
                    _coerce(spec, bad_value, "rotation")
                self.assertNotIn("must be one of", str(ctx.exception))
        # None falls back to the default first, so a defaultless spec keeps
        # float()'s TypeError rather than claiming a bad choice name.
        with self.assertRaises(TypeError) as ctx:
            _coerce(spec_no_default, None, "rotation")
        self.assertNotIn("must be one of", str(ctx.exception))

    def test_non_string_with_choices_matches_the_int_branch_error_type(self):
        for kind in ("int", "enum", "member", "float"):
            spec = {"type": kind, "choices": {"fwd": 1}}
            with self.subTest(kind=kind):
                with self.assertRaises(TypeError):
                    _coerce(spec, {"fwd": 1}, "rotation")

    def test_render_effect_rejects_non_string_rotation_as_a_type_error(self):
        for bad_value in (["1"], {"fwd": 1}):
            with self.subTest(bad_value=type(bad_value).__name__):
                with self.assertRaises(TypeError) as ctx:
                    render_effect("filter/palette", {"rotation": bad_value}, width=2, height=2)
                self.assertNotIn("must be one of", str(ctx.exception))

    def test_render_effect_and_dsl_reject_unknown_rotation(self):
        with self.assertRaisesRegex(ValueError, r'Parameter "rotation" must be one of'):
            render_effect("filter/palette", {"rotation": "bogus"}, width=2, height=2)
        with self.assertRaisesRegex(ValueError, r'Parameter "rotation" must be one of'):
            render_dsl(
                "search synth, filter\nsolid().palette(rotation: bogus).write(o0)\nrender(o0)",
                width=2,
                height=2,
            )


class ChoiceRenderParityTest(unittest.TestCase):
    def test_valid_choice_renders_match_numeric_value(self):
        expected = render_effect("synth/noise", {"type": 10}, width=2, height=2).to_rgba8()
        for value in ("simplex", "noise.simplex"):
            with self.subTest(value=value):
                self.assertEqual(
                    render_effect("synth/noise", {"type": value}, width=2, height=2).to_rgba8(), expected
                )

    def test_valid_dsl_choice_renders_match_numeric_value(self):
        expected = render_effect("synth/noise", {"type": 10}, width=2, height=2).to_rgba8()
        for value in ("simplex", "synth.noise.type.simplex"):
            with self.subTest(value=value):
                self.assertEqual(
                    render_dsl(f"search synth\nnoise(type: {value}).write(o0)\nrender(o0)", width=2, height=2)
                    .to_rgba8(),
                    expected,
                )

    def test_coerce_resolves_osc2d_member_enum_without_inline_choices(self):
        spec = _meta()["effects"]["synth/osc2d"]["params"]["oscType"]
        expected = {
            "sine": 0,
            "linear": 1,
            "sawtooth": 2,
            "sawtoothInv": 3,
            "square": 4,
            "noise1d": 5,
            "noise2d": 6,
        }
        for name, number in expected.items():
            with self.subTest(name=name):
                self.assertEqual(_coerce(spec, name, "oscType"), number)
                self.assertEqual(_coerce(spec, "oscType." + name, "oscType"), number)

    def test_coerce_resolves_channel_member_enum_without_inline_choices(self):
        spec = _meta()["effects"]["filter/channel"]["params"]["channel"]
        for name, number in (("r", 0), ("g", 1), ("b", 2), ("a", 3)):
            with self.subTest(name=name):
                self.assertEqual(_coerce(spec, name, "channel"), number)
                self.assertEqual(_coerce(spec, "channel." + name, "channel"), number)

    def test_osc2d_member_enum_renders_sawtooth_distinct_from_sine(self):
        sine_px = render_dsl("search synth\nosc2d(oscType: sine).write(o0)\nrender(o0)", width=8, height=8).to_rgba8()
        saw_numeric = render_dsl("search synth\nosc2d(oscType: 2).write(o0)\nrender(o0)", width=8, height=8).to_rgba8()
        for osc_arg in ("sawtooth", "oscType.sawtooth"):
            with self.subTest(osc_arg=osc_arg):
                saw_dsl = render_dsl(
                    f"search synth\nosc2d(oscType: {osc_arg}).write(o0)\nrender(o0)", width=8, height=8
                ).to_rgba8()
                self.assertNotEqual(saw_numeric, sine_px)
                self.assertEqual(saw_dsl, saw_numeric)
                self.assertEqual(
                    render_effect("synth/osc2d", {"oscType": osc_arg}, width=8, height=8).to_rgba8(), saw_numeric
                )

    def test_channel_member_enum_renders_blue_channel(self):
        # Input #1040c0 has R=16, G=64, B=192; channel b renders [192, 192, 192, 255].
        expected = render_dsl(
            "search synth, filter\nsolid(color: #1040c0).channel(channel: 2).write(o0)\nrender(o0)",
            width=4,
            height=4,
        ).to_rgba8()
        for chan_arg in ("b", "channel.b"):
            with self.subTest(chan_arg=chan_arg):
                actual = render_dsl(
                    f"search synth, filter\nsolid(color: #1040c0).channel(channel: {chan_arg}).write(o0)\n"
                    "render(o0)",
                    width=4,
                    height=4,
                ).to_rgba8()
                self.assertEqual(list(actual[:4]), [192, 192, 192, 255])
                self.assertEqual(actual, expected)

    def test_member_enum_without_inline_choices_rejects_unknown_names(self):
        cases = [
            ("synth/osc2d", "oscType", "search synth\nosc2d(oscType: {v}).write(o0)\nrender(o0)", "sine, linear"),
            (
                "filter/channel",
                "channel",
                "search synth, filter\nsolid().channel(channel: {v}).write(o0)\nrender(o0)",
                "r, g, b, a",
            ),
        ]
        for effect_id, param_name, dsl_call, valid_prefix in cases:
            for bad_value in ("not_a_choice", param_name + ".not_a_choice"):
                for entrypoint in ("effect", "dsl"):
                    pattern = f'Parameter "{param_name}" must be one of {re.escape(valid_prefix)}'
                    with self.subTest(effect_id=effect_id, bad_value=bad_value, entrypoint=entrypoint):
                        with self.assertRaisesRegex(ValueError, pattern):
                            if entrypoint == "effect":
                                render_effect(effect_id, {param_name: bad_value}, width=2, height=2)
                            else:
                                render_dsl(dsl_call.format(v=bad_value), width=2, height=2)


class StringChoiceTest(unittest.TestCase):
    choices = {"Group:": None, "alpha": "a", "beta": "b"}

    def test_empty_choices_dict_leaves_strings_freeform(self):
        spec = {"type": "string", "default": "d", "choices": {}}
        self.assertEqual(_coerce(spec, "anything", "s"), "anything")
        self.assertEqual(_coerce(spec, None, "s"), "d")

    def test_group_heading_is_not_selectable_and_is_omitted_from_the_message(self):
        spec = {"type": "string", "default": "a", "choices": dict(self.choices)}
        self.assertEqual(_coerce(spec, "alpha", "mode"), "a")
        self.assertEqual(_coerce(spec, "mode.alpha", "mode"), "a")
        self.assertEqual(_coerce(spec, "b", "mode"), "b")
        self.assertEqual(
            _error_message(TypeError, lambda: _coerce(spec, "Group:", "mode")),
            'Parameter "mode" must be one of alpha, beta',
        )

    def test_all_headings_leaves_an_empty_valid_list(self):
        spec = {"type": "string", "choices": {"Group:": None}}
        self.assertEqual(
            _error_message(TypeError, lambda: _coerce(spec, "x", "s")), 'Parameter "s" must be one of '
        )

    def test_non_string_choice_values_are_never_selectable(self):
        spec = {"type": "string", "choices": {"numeric": 1, "ok": "v"}}
        self.assertEqual(_coerce(spec, "v", "s"), "v")
        self.assertEqual(_error_message(TypeError, lambda: _coerce(spec, "numeric", "s")),
                         'Parameter "s" must be one of ok')
        self.assertEqual(_error_message(TypeError, lambda: _coerce(spec, "1", "s")),
                         'Parameter "s" must be one of ok')

    def test_string_choice_key_uses_only_the_last_dotted_segment(self):
        # Documented asymmetry with the numeric branch, which tries the exact
        # dotted key first: string choices resolve the last segment only.
        spec = {"type": "string", "choices": {"serif": "sf"}}
        self.assertEqual(_coerce(spec, "x.group.serif", "s"), "sf")
        dotted = {"type": "string", "choices": {"group.serif": "sf"}}
        for raw in ("group.serif", "x.group.serif"):
            with self.subTest(raw=raw):
                self.assertEqual(
                    _error_message(TypeError, lambda: _coerce(dotted, raw, "s")),
                    'Parameter "s" must be one of group.serif',
                )


if __name__ == "__main__":
    unittest.main()
