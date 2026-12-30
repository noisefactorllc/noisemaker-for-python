"""W26: ``echo(...)``, ``scene(...)`` and ``iterate(echo: n, ...)`` parsing in 2.x.

The oracle call shape (noisemaker 2.x ``echo.js`` at bcc623f2588b) is::

    echo(copies: 6, step: 0.05, boundary: "wrap", order: "oldestFirst",
         curve: "easeOut", opacity: [1, 0.1], scale: [1, 0.5], mesh("sphere"))
    echo(copies: 4, span: 0.2, boundary: "clamp", mesh("box"))

This port's argument grammar is single-form: a call is either all positional or
all keyword (``parser._parse_call_args``, the same rule as
``tests/test_dsl_kwarg_diagnostics_2x.py``).  So the literal oracle spelling --
keywords followed by a bare ``mesh("sphere")`` tail -- stops at that tail with
``Cannot mix positional and named arguments``.  That is a documented difference
from the oracle, not a parity claim: the canonical JS parser is not vendored
here and ``NM_REFERENCE_ROOT`` is unset, so the oracle's own reading of the
mixed form was not executed.  What this module pins is that the whole echo
payload survives the port's grammar: the six/three keywords parse verbatim, and
the same sub-chain bound by keyword (``mesh: mesh(dir: "sphere")``) parses and
lowers to an ``inlineChains`` surface, so every oracle parameter has a legal
spelling here.

``echo``/``iterate``/``scene`` are absent from this checkout's catalog (203
effect keys, none matching), so lowering is exercised against a stub spec and
the catalog tests assert only what ``_meta()`` shows.  Stdlib unittest only; no
pytest.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl  # noqa: E402
from noisemaker_cpu.renderer import _meta  # noqa: E402

ORACLE_LONG_ARGS = (
    'copies: 6, step: 0.05, boundary: "wrap", order: "oldestFirst", '
    'curve: "easeOut", opacity: [1, 0.1], scale: [1, 0.5]'
)
LONG_NAMED = "echo(%s)" % (ORACLE_LONG_ARGS,)
SHORT_NAMED = 'echo(copies: 4, span: 0.2, boundary: "clamp")'
# The oracle tail, expressed in this port's keyword spelling.
LONG_KEYED = "echo(%s, mesh: mesh(dir: \"sphere\"))" % (ORACLE_LONG_ARGS,)
SHORT_KEYED = 'echo(copies: 4, span: 0.2, boundary: "clamp", mesh: mesh(dir: "box"))'


def _program(body):
    return "search synth\n%s\nrender(o0)\n" % (body,)


def _calls(source):
    return parse_dsl(source)["chains"][0]["calls"]


def _first(body):
    call = _calls(body)[0]
    return call, [(arg["name"], arg["value"]) for arg in call["args"]], call["args"]


def _stub(surface_param):
    return {
        "kind": "filter",
        "domain": "filter",
        "params": {
            "copies": {"type": "int", "default": 6},
            "step": {"type": "float", "default": 0.05},
            "span": {"type": "float", "default": 0.2},
            "boundary": {"type": "string", "default": "wrap"},
            "order": {"type": "string", "default": "oldestFirst"},
            "curve": {"type": "string", "default": "easeOut"},
            "opacity": {"type": "float", "default": [1, 0.1]},
            "scale": {"type": "float", "default": [1, 0.5]},
            "echo": {"type": "int", "default": 1},
            surface_param: {"type": "surface", "default": "@current"},
        },
        "passes": [{"inputs": {"inputTex": "inputTex"}}],
    }


STUB = {
    "synth/mesh": {"kind": "generator", "domain": "synth",
                   "params": {"dir": {"type": "string", "default": "sphere"}},
                   "passes": [{"inputs": {}}]},
    "synth/solid": {"kind": "generator", "domain": "synth", "params": {}, "passes": [{"inputs": {}}]},
    "filter/echo": _stub("mesh"),
    "filter/iterate": _stub("steps"),
}


class EchoKeywordsTest(unittest.TestCase):
    def test_long_oracle_payload_parses_as_one_named_call(self):
        call, args, _ = _first(LONG_NAMED)
        self.assertEqual((call["kind"], call["name"], call["argMode"]), ("Call", "echo", "named"))
        self.assertEqual(args, [
            ("copies", 6.0), ("step", 0.05), ("boundary", "wrap"),
            ("order", "oldestFirst"), ("curve", "easeOut"),
            ("opacity", [1.0, 0.1]), ("scale", [1.0, 0.5]),
        ])

    def test_parameter_order_matches_the_oracle_call(self):
        _, args, _ = _first(LONG_NAMED)
        self.assertEqual([name for name, _ in args],
                         ["copies", "step", "boundary", "order", "curve", "opacity", "scale"])

    def test_opacity_and_scale_are_float_pairs(self):
        _, args, _ = _first(LONG_NAMED)
        values = dict(args)
        self.assertEqual([type(item) for item in values["opacity"]], [float, float])
        self.assertEqual([type(item) for item in values["scale"]], [float, float])

    def test_short_oracle_payload_keeps_span_and_clamp(self):
        call, args, _ = _first(SHORT_NAMED)
        self.assertEqual(call["argMode"], "named")
        self.assertEqual(args, [("copies", 4.0), ("span", 0.2), ("boundary", "clamp")])

    def test_line_breaks_comments_and_trailing_comma_survive(self):
        call, args, _ = _first('echo(copies: 6, // copies\n     step: 0.05, /* step */\n)')
        self.assertEqual(call["argMode"], "named")
        self.assertEqual(args, [("copies", 6.0), ("step", 0.05)])

    def test_argument_locations_point_at_each_value_token(self):
        # ``loc`` is the argument's value, not the key, so the columns run in
        # text order from ``6`` to the ``[1, 0.5]`` array.
        _, _, raw = _first(LONG_NAMED)
        columns = [arg["loc"]["column"] for arg in raw]
        self.assertEqual(columns, sorted(columns))
        self.assertEqual([arg["loc"]["line"] for arg in raw], [1] * 7)
        self.assertEqual((raw[0]["loc"]["line"], raw[0]["loc"]["column"]),
                         (1, LONG_NAMED.index("6") + 1))
        self.assertEqual(columns[-1], LONG_NAMED.index("[1, 0.5]") + 1)


class EchoSubchainTest(unittest.TestCase):
    """The oracle's mesh tail, bound by keyword, must parse and lower."""

    def test_long_and_short_keyed_tails_parse(self):
        for body, key in ((LONG_KEYED, "mesh"), (SHORT_KEYED, "mesh")):
            call, args, raw = _first(body)
            self.assertEqual(call["argMode"], "named")
            self.assertEqual(args[-1][0], key)
            self.assertEqual(args[-1][1]["kind"], "Chain")
            self.assertEqual([c["name"] for c in args[-1][1]["calls"]], ["mesh"])
            self.assertEqual(raw[-1]["value"]["calls"][0]["args"][0]["value"], "sphere"
                             if body is LONG_KEYED else "box")

    def test_keyed_tail_lowers_to_an_inline_surface(self):
        source = 'search synth, filter\nsolid().echo(%s).write(o0)\nrender(o0)\n' % (
            ORACLE_LONG_ARGS + ', mesh: mesh(dir: "sphere")',)
        step = compile_dsl(source, STUB)["chains"][0]["steps"][1]
        self.assertEqual(step["effect_id"], "filter/echo")
        # ``explicit_params`` is the compiler's own set order; compare as a set.
        self.assertEqual(set(step["explicit_params"]),
                         {"copies", "step", "boundary", "order", "curve", "opacity", "scale", "mesh"})
        self.assertEqual(len(step["explicit_params"]), 8)
        self.assertEqual(step["params"]["copies"], 6.0)
        self.assertEqual(step["surfaces"]["mesh"], ("surface", "inline:0"))
        self.assertEqual(step["inlineChains"][0]["chain"]["steps"][0]["effect_id"], "synth/mesh")

    def test_bare_positional_tail_is_a_single_form_violation(self):
        # This port's grammar, pinned in tests/test_dsl_kwarg_diagnostics_2x.py:
        # a positional value after a keyword one is rejected at that value.
        for body, column in ((LONG_KEYED.replace(', mesh: mesh(dir: "sphere")', ', mesh("sphere")'), 123),
                             (SHORT_KEYED.replace(', mesh: mesh(dir: "box")', ', mesh("box")'), 47)):
            with self.assertRaises(DslError) as caught:
                parse_dsl(body)
            error = caught.exception
            self.assertEqual(str(error), "<dsl>:1:%d: Cannot mix positional and named arguments" % (column,))
            self.assertEqual((error.line, error.column), (1, column))
            self.assertTrue(body[column - 1:].startswith("mesh("))

    def test_the_same_rule_applies_to_a_plain_number(self):
        with self.assertRaises(DslError) as caught:
            parse_dsl('echo(copies: 6, 0.05)')
        self.assertIn("Cannot mix positional and named arguments", str(caught.exception))


class IterateBinderTest(unittest.TestCase):
    def test_named_binder_keeps_echo_numeric_and_steps_a_chain(self):
        call, args, raw = _first("iterate(echo: 3, steps: solid())")
        self.assertEqual((call["name"], call["argMode"]), ("iterate", "named"))
        self.assertEqual([name for name, _ in args], ["echo", "steps"])
        self.assertEqual(args[0][1], 3.0)
        self.assertEqual(raw[1]["value"]["kind"], "Chain")
        self.assertEqual([c["name"] for c in raw[1]["value"]["calls"]], ["solid"])

    def test_echo_count_alone_parses(self):
        _, args, _ = _first("iterate(echo: 3)")
        self.assertEqual(args, [("echo", 3.0)])

    def test_binder_slot_is_preserved_ahead_of_the_next_call(self):
        calls = _calls('mesh("box").iterate(echo: 3, steps: solid()).blur()')
        self.assertEqual([c["name"] for c in calls], ["mesh", "iterate", "blur"])
        self.assertEqual([a["name"] for a in calls[1]["args"]], ["echo", "steps"])
        self.assertEqual(calls[1]["args"][0]["value"], 3.0)

    def test_let_binding_keeps_the_call_node_and_its_named_args(self):
        ast = parse_dsl(_program("let it = iterate(echo: 3, steps: solid())\nsolid().iterate(it).write(o0)"))
        value = ast["bindings"][0]["value"]
        self.assertEqual((value["kind"], value["name"], value["argMode"]), ("Call", "iterate", "named"))
        self.assertEqual([a["name"] for a in value["args"]], ["echo", "steps"])
        self.assertEqual(value["args"][0]["value"], 3.0)
        self.assertEqual(value["args"][1]["value"]["kind"], "Chain")
        self.assertEqual([c["name"] for c in value["args"][1]["value"]["calls"]], ["solid"])

    def test_statement_and_chain_method_forms_agree(self):
        statement = _first("iterate(echo: 3, steps: solid())")[0]
        chained = _calls("solid().iterate(echo: 3, steps: solid()).write(o0)")[1]
        self.assertEqual(chained["name"], statement["name"])
        self.assertEqual(chained["argMode"], statement["argMode"])
        self.assertEqual([a["name"] for a in chained["args"]], [a["name"] for a in statement["args"]])
        self.assertEqual(chained["args"][0]["value"], statement["args"][0]["value"])
        self.assertEqual([c["name"] for c in chained["args"][1]["value"]["calls"]],
                         [c["name"] for c in statement["args"][1]["value"]["calls"]])

    def test_echo_binds_as_a_numeric_parameter_on_lowering(self):
        source = "search synth, filter\nsolid().iterate(echo: 3, steps: solid()).write(o0)\nrender(o0)\n"
        step = compile_dsl(source, STUB)["chains"][0]["steps"][1]
        self.assertEqual(step["effect_id"], "filter/iterate")
        self.assertEqual(step["explicit_params"], ["echo", "steps"])
        self.assertEqual(step["params"]["echo"], 3.0)
        self.assertEqual(step["surfaces"]["steps"], ("surface", "inline:0"))


class SceneWrapperTest(unittest.TestCase):
    def test_scene_of_a_keyed_echo_tail_parses(self):
        outer = _calls("scene(%s)" % (LONG_KEYED,))[0]
        self.assertEqual((outer["name"], outer["argMode"]), ("scene", "positional"))
        inner = outer["args"][0]["value"]
        self.assertEqual(inner["kind"], "Chain")
        self.assertEqual(inner["calls"][0]["name"], "echo")
        self.assertEqual(inner["calls"][0]["argMode"], "named")
        self.assertEqual(len(inner["calls"][0]["args"]), 8)

    def test_scene_of_an_iterate_binder_parses(self):
        outer = _calls("scene(iterate(echo: 3, steps: solid()))")[0]
        inner = outer["args"][0]["value"]["calls"][0]
        self.assertEqual((inner["name"], inner["argMode"]), ("iterate", "named"))

    def test_scene_and_echo_are_absent_from_the_catalog(self):
        effects = _meta()["effects"]
        self.assertEqual(len(effects), 203)
        self.assertEqual([k for k in effects if any(t in k for t in ("echo", "iterate", "scene"))], [])


class CollectionTest(unittest.TestCase):
    def test_every_case_in_this_module_is_discovered(self):
        suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
        expected = sum(
            1
            for name, obj in vars(sys.modules[__name__]).items()
            if isinstance(obj, type) and issubclass(obj, unittest.TestCase)
            and obj is not unittest.TestCase and name.endswith("Test")
            for attr in dir(obj) if attr.startswith("test_") and callable(getattr(obj, attr))
        )
        self.assertEqual(suite.countTestCases(), expected)
        self.assertGreaterEqual(expected, 20)


if __name__ == "__main__":
    unittest.main()
