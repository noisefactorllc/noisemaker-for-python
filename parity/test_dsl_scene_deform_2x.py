"""``.deform()`` on ``scene()`` mesh chains in the 2.x DSL parser.

Pins the canonical noisemaker 2.x (a2bf4ff566db) geometry-deform call shapes:

* all six deform modes -- ``twist``, ``bend``, ``taper``, ``wave``, ``noise``
  and ``heightMap`` -- parse as a named-argument tail call on a ``mesh(...)``
  chain, keeping the mode string and every parameter name verbatim;
* ``heightMap: oN`` binds a surface reference (``{"kind": "surface"}``) rather
  than a string or an identifier, so an image written to ``o1`` can feed it;
* numeric parameters keep their sign and arrive as floats, argument lists may
  span lines, carry comments and end in a trailing comma;
* an ``iterate(...)`` binder (``iterate(deform: 3, ...)``) keeps its position
  in the chain ahead of a following ``.deform()`` -- the binder is not consumed,
  reordered or folded into the deform call.

Diagnostics pinned here are the ones this port ships: a namespace tail such as
``meshes.deform(...)`` is not a call (``Expected "("``), and mixing a positional
argument into a named deform argument list reports
``Cannot mix positional and named arguments``.

The canonical JS parser/validator is not vendored in this checkout; these
assertions pin parser output, not rendered geometry. Stdlib unittest only; no
pytest, no reference checkout.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.error import DslError  # noqa: E402
from noisemaker_cpu.dsl.parser import parse_dsl  # noqa: E402

MODES = ("twist", "bend", "taper", "wave", "noise", "heightMap")

# The six canonical call shapes, one per mode.
TWIST = 'mesh("box").deform(mode: "twist", strength: 0.5)'
BEND = 'mesh("box").deform(mode: "bend", strength: 0.5)'
TAPER = 'mesh("box").deform(mode: "taper", strength: 0.5)'
WAVE = 'mesh("plane").deform(mode: "wave", strength: 0.2, frequency: 3, phase: 1.5)'
NOISE = 'mesh("sphere").deform(mode: "noise", strength: 0.15, frequency: 2, seed: 42)'
HEIGHT = 'mesh("plane").deform(mode: "heightMap", strength: 0.5, frequency: 1, heightMap: o1)'


def _program(body, header="search synth\n"):
    return parse_dsl(header + body + "\n")


def _value(value):
    """Scalar passthrough; a structured value (surface ref) reduces to its kind."""
    return value.get("kind", value) if isinstance(value, dict) else value


def _chains(body):
    """Rendered calls of every chain, as (name, argMode, [(key, value), ...])."""
    out = []
    for chain in _program(body)["chains"]:
        out.append(
            [
                (
                    call["name"],
                    call["argMode"],
                    [(arg["name"], _value(arg["value"])) for arg in call["args"]],
                )
                for call in chain["calls"]
            ]
        )
    return out


def _deform_args(source):
    calls = _program(source)["chains"][0]["calls"]
    deform = [call for call in calls if call["name"] == "deform"]
    assert len(deform) == 1, calls
    return [(arg["name"], arg["value"]) for arg in deform[0]["args"]]


class AllModesParseTests(unittest.TestCase):
    def test_each_mode_parses_as_a_named_tail_call(self):
        for source, mode in ((TWIST, "twist"), (BEND, "bend"), (TAPER, "taper"),
                             (WAVE, "wave"), (NOISE, "noise"), (HEIGHT, "heightMap")):
            with self.subTest(mode=mode):
                args = _deform_args(source)
                self.assertEqual(args[0], ("mode", mode))

    def test_all_six_modes_in_one_program_keep_chain_order(self):
        body = "\n".join([TWIST, BEND, TAPER, WAVE, NOISE, "noise().write(o1)", HEIGHT])
        chains = _chains(body)
        self.assertEqual([chain[0][0] for chain in chains], ["mesh"] * 5 + ["noise", "mesh"])
        self.assertEqual([chain[1][0] for chain in chains], ["deform"] * 5 + ["write", "deform"])
        deform_chains = [chain for chain in chains if chain[0][0] == "mesh"]
        self.assertEqual([chain[1][2][0][1] for chain in deform_chains], list(MODES))
        self.assertEqual(
            [chain[0][2][0][1] for chain in deform_chains],
            ["box", "box", "box", "plane", "sphere", "plane"],
        )
        self.assertEqual(_program(body)["search"], ["synth"])

    def test_mode_strings_are_case_sensitive_passthrough(self):
        self.assertEqual(_deform_args('mesh("box").deform(mode: "Twist")')[0], ("mode", "Twist"))

    def test_deform_with_no_arguments_still_parses(self):
        calls = _chains('mesh("box").deform()')[0]
        self.assertEqual(calls[1][:2], ("deform", None))
        self.assertEqual(calls[1][2], [])

    def test_two_deforms_on_one_chain_both_parse(self):
        calls = _chains('mesh("box").deform(mode: "twist", strength: 0.5).deform(mode: "bend", strength: 0.1)')[0]
        self.assertEqual([call[0] for call in calls], ["mesh", "deform", "deform"])
        self.assertEqual(calls[1][2], [("mode", "twist"), ("strength", 0.5)])
        self.assertEqual(calls[2][2], [("mode", "bend"), ("strength", 0.1)])


class ParameterBindingTests(unittest.TestCase):
    def test_wave_keeps_every_parameter_in_source_order(self):
        self.assertEqual(
            _deform_args(WAVE),
            [("mode", "wave"), ("strength", 0.2), ("frequency", 3.0), ("phase", 1.5)],
        )

    def test_noise_keeps_the_seed_parameter(self):
        self.assertEqual(
            _deform_args(NOISE),
            [("mode", "noise"), ("strength", 0.15), ("frequency", 2.0), ("seed", 42.0)],
        )

    def test_numeric_parameters_are_floats_and_keep_their_sign(self):
        args = dict(_deform_args('mesh("box").deform(mode: "twist", strength: -0.5, frequency: 0)'))
        self.assertEqual(args["strength"], -0.5)
        self.assertEqual(args["frequency"], 0.0)
        self.assertIsInstance(args["strength"], float)
        self.assertIsInstance(args["frequency"], float)

    def test_camel_case_parameter_names_are_preserved_verbatim(self):
        names = [key for key, _ in _deform_args(HEIGHT)]
        self.assertIn("heightMap", names)
        self.assertNotIn("heightmap", names)

    def test_multiline_comment_and_trailing_comma_lists_bind_fully(self):
        source = (
            'mesh("plate").deform(\n'
            '  mode: "wave", /* shape */\n'
            "  strength: 0.2,\n"
            "  frequency: 3, phase: 1.5,\n"
            ")"
        )
        self.assertEqual(
            _deform_args(source),
            [("mode", "wave"), ("strength", 0.2), ("frequency", 3.0), ("phase", 1.5)],
        )


class HeightMapSurfaceTests(unittest.TestCase):
    def test_heightmap_surface_token_binds_a_surface_reference(self):
        ast = _program("noise().write(o1)\n" + HEIGHT)
        deform = ast["chains"][1]["calls"][1]
        arg = [a for a in deform["args"] if a["name"] == "heightMap"][0]
        self.assertEqual(arg["value"]["kind"], "surface")
        self.assertEqual(arg["value"]["name"], "o1")

    def test_heightmap_reference_is_not_a_string(self):
        for source in ('mesh("plane").deform(mode: "heightMap", heightMap: o1)',
                       'mesh("plane").deform(mode: "heightMap", heightMap: o7)'):
            with self.subTest(source=source):
                value = [v for k, v in _deform_args(source) if k == "heightMap"][0]
                self.assertIsInstance(value, dict)
                self.assertEqual(value["kind"], "surface")

    def test_heightmap_argument_records_the_surface_token_location(self):
        ast = _program("noise().write(o1)\n" + HEIGHT)
        arg = [a for a in ast["chains"][1]["calls"][1]["args"] if a["name"] == "heightMap"][0]
        self.assertEqual((arg["value"]["loc"]["line"], arg["value"]["loc"]["column"]), (3, 81))


class DeformDiagnosticTests(unittest.TestCase):
    def test_namespace_tail_is_not_a_call(self):
        with self.assertRaises(DslError) as caught:
            _program('meshes.deform(mode: "twist")')
        error = caught.exception
        self.assertEqual(str(error), '<dsl>:2:7: Expected "("')
        self.assertEqual((error.line, error.column), (2, 7))

    def test_positional_after_named_reports_the_value_token(self):
        with self.assertRaises(DslError) as caught:
            _program('mesh("box").deform(mode: "twist", 0.5)')
        error = caught.exception
        self.assertEqual(str(error), "<dsl>:2:35: Cannot mix positional and named arguments")
        self.assertEqual((error.line, error.column), (2, 35))

    def test_deform_after_a_write_is_still_a_call(self):
        calls = _chains('noise().write(o0)\nmesh("box").deform(mode: "taper")')
        self.assertEqual([chain[0][0] for chain in calls], ["noise", "mesh"])


class IterateBinderTests(unittest.TestCase):
    def test_iterate_binder_keeps_its_place_ahead_of_deform(self):
        calls = _chains('mesh("box").iterate(deform: 3, x: 1, y: 2).deform(mode: "twist", strength: 0.5)')[0]
        self.assertEqual([call[0] for call in calls], ["mesh", "iterate", "deform"])
        self.assertEqual(calls[1][2], [("deform", 3.0), ("x", 1.0), ("y", 2.0)])
        self.assertEqual(calls[2][2], [("mode", "twist"), ("strength", 0.5)])

    def test_iterate_binder_alone_keeps_the_deform_key(self):
        calls = _chains('mesh("box").iterate(deform: 3)')[0]
        self.assertEqual(calls[1][:2], ("iterate", "named"))
        self.assertEqual(calls[1][2], [("deform", 3.0)])

    def test_binder_is_not_bound_to_the_following_deform_call(self):
        ast = _program('mesh("box").iterate(deform: 3, x: 1).deform(mode: "wave", frequency: 2)')
        calls = ast["chains"][0]["calls"]
        self.assertEqual([arg["name"] for arg in calls[1]["args"]], ["deform", "x"])
        self.assertEqual([arg["name"] for arg in calls[2]["args"]], ["mode", "frequency"])

    def test_binder_survives_several_following_calls(self):
        calls = _chains(
            'mesh("box").iterate(deform: 2).deform(mode: "bend", strength: 0.1).deform(mode: "taper", strength: 0.2)'
        )[0]
        self.assertEqual([call[0] for call in calls], ["mesh", "iterate", "deform", "deform"])


if __name__ == "__main__":
    unittest.main()
