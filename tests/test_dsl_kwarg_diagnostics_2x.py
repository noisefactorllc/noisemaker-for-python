"""Named/keyword argument diagnostics in the 2.x DSL.

Pins the argument-list contract this port ships:

* a positional argument after a named one is a parse error, reported at the
  offending value token with an accurate line/column;
* a repeated named argument in one call binds last-wins, leaving a single
  parameter entry with no diagnostic;
* a named argument outside the effect's parameter list is a validator error
  that names the bad key and lists the accepted ones;
* calls that do mix forms where the grammar permits it (``use`` with a
  positional target followed by keyword overrides) and calls that stay in one
  form bind parameters by name and by position exactly.

The canonical JS engine (``shaders/src/lang/parser.js`` / ``validator.js``) is
not vendored in this checkout, so parity with that source is not checked here;
the assertions pin the behaviour this port ships.

Stdlib unittest only; no pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl  # noqa: E402
from noisemaker_cpu.renderer import _meta  # noqa: E402


def _effects():
    return _meta()["effects"]


def _first_step(source):
    plan = compile_dsl(source, _effects())
    return plan["chains"][0]["steps"][0]


class PositionalAfterNamedTest(unittest.TestCase):
    """A positional argument following a keyword argument is rejected."""

    def test_single_line_reports_the_offending_value(self):
        source = "search synth\nnoise(scaleX: 2, 4).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            parse_dsl(source)
        error = caught.exception
        self.assertEqual(str(error), "<dsl>:2:18: Cannot mix positional and named arguments")
        self.assertEqual((error.line, error.column), (2, 18))

    def test_multiline_reports_the_continuation_row(self):
        source = "search synth\nnoise(scaleX: 2,\n      4).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            parse_dsl(source)
        error = caught.exception
        self.assertEqual(str(error), "<dsl>:3:7: Cannot mix positional and named arguments")
        self.assertEqual((error.line, error.column), (3, 7))

    def test_a_negative_positional_is_still_positional(self):
        source = "search synth\nnoise(scaleX: 2, -4).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            parse_dsl(source)
        error = caught.exception
        self.assertEqual(str(error), "<dsl>:2:18: Cannot mix positional and named arguments")
        self.assertEqual((error.line, error.column), (2, 18))


class DuplicateNamedArgumentTest(unittest.TestCase):
    """A repeated keyword binds last-wins with one entry and no diagnostic."""

    def test_effect_call_keeps_only_the_last_value(self):
        source = "search synth\nnoise(scaleX: 2, scaleX: 3).write(o0)\nrender(o0)"
        plan = compile_dsl(source, _effects())
        step = plan["chains"][0]["steps"][0]
        self.assertEqual(step["params"], {"scaleX": 3.0})
        self.assertEqual([d for d in plan["diagnostics"] if d["code"] == "S010"], [])

    def test_last_duplicate_may_be_an_automation_value(self):
        source = "search synth\nnoise(scaleX: 1, scaleX: osc(min: 2)).write(o0)\nrender(o0)"
        step = _first_step(source)
        self.assertEqual(list(step["params"]), ["scaleX"])
        self.assertEqual(step["params"]["scaleX"]["type"], "Oscillator")
        # The surviving entry is the second argument's oscillator verbatim.
        control = _first_step("search synth\nnoise(scaleX: osc(min: 2)).write(o0)\nrender(o0)")
        self.assertEqual(step["params"]["scaleX"], control["params"]["scaleX"])

    def test_use_override_keeps_only_the_last_binding(self):
        source = (
            "search synth\n"
            "part p {\n"
            "  let x = 1\n"
            "  noise(scaleX: x).write(o0)\n"
            "}\n"
            "use(p, x: 8, x: 9)\n"
            "render(o0)"
        )
        step = _first_step(source)
        self.assertEqual(step["params"], {"scaleX": 9.0})


class UnknownNamedParameterTest(unittest.TestCase):
    """A keyword outside the effect's parameter list names the accepted keys."""

    def test_message_lists_the_accepted_parameters(self):
        source = "search synth\nnoise(bogus: 1).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            compile_dsl(source, _effects())
        error = caught.exception
        self.assertEqual((error.line, error.column), (2, 14))
        message = str(error)
        self.assertTrue(message.startswith('<dsl>:2:14: Unknown parameter "bogus" for synth/noise; accepted: '))
        accepted = message.split("accepted: ", 1)[1].split(", ")
        self.assertEqual(
            accepted,
            list(_effects()["synth/noise"]["params"]),
        )
        self.assertIn("scaleX", accepted)
        self.assertNotIn("bogus", accepted)

    def test_first_unknown_key_is_reported_when_several_are_given(self):
        source = "search synth\nnoise(bogus: 1, scaleX: 2).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            compile_dsl(source, _effects())
        self.assertIn('Unknown parameter "bogus" for synth/noise', str(caught.exception))
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 14))

    def test_unknown_key_before_a_duplicate_key_still_fails(self):
        source = "search synth\nnoise(bogus: 1, bogus: 2).write(o0)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            compile_dsl(source, _effects())
        self.assertIn('Unknown parameter "bogus" for synth/noise', str(caught.exception))


class AcceptedArgumentFormsTest(unittest.TestCase):
    """Forms the grammar accepts bind parameters exactly."""

    def test_positional_then_keyword_use_override(self):
        source = (
            "search synth\n"
            "part p {\n"
            "  let x = 1\n"
            "  noise(scaleX: x).write(o0)\n"
            "}\n"
            "use(p, x: 8)\n"
            "render(o0)"
        )
        plan = compile_dsl(source, _effects())
        self.assertEqual(plan["chains"][0]["steps"][0]["params"], {"scaleX": 8.0})

    def test_positional_arguments_fill_parameters_in_order(self):
        source = "search synth\nnoise(1, 3, 2, 5).write(o0)\nrender(o0)"
        self.assertEqual(
            _first_step(source)["params"],
            {"type": 1.0, "octaves": 3.0, "scaleX": 2.0, "scaleY": 5.0},
        )

    def test_keyword_arguments_bind_by_name_not_position(self):
        source = "search synth\nnoise(scaleY: 4).write(o0)\nrender(o0)"
        self.assertEqual(_first_step(source)["params"], {"scaleY": 4.0})

    def test_all_keyword_arguments_bind_every_named_parameter(self):
        source = "search synth\nnoise(octaves: 2, scaleY: 4, seed: 7).write(o0)\nrender(o0)"
        self.assertEqual(
            _first_step(source)["params"],
            {"octaves": 2.0, "scaleY": 4.0, "seed": 7.0},
        )


if __name__ == "__main__":
    unittest.main()
