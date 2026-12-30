"""Phase 2 scene transparency / non-solid surface contract for the 2.x DSL.

Pins the canonical noisemaker 2.x (4a53b8f7, a67ecb07) scene surface syntax as
it reaches the Python 2.x parser -- syntax only, no effect-catalogue lookup:

* ``scene.transparency``: ``solid(color: [...]).blend(mode: "alpha"|"add",
  opacity: 0.5)`` is a nested *value* chain (an argument), not a new statement,
  and both named arguments survive verbatim;
* ``scene.nonSolid``: ``billboard(width:, height:)``, ``sprite(size:)``,
  ``line(points: [[x,y,z], ...], width:)``, ``ribbon(points: ..., width:)`` and
  ``.wireframe(width:)`` parse as ordinary chain calls whose arguments are
  numbers, strings and (for points) nested array literals.

Every program below is parsed with the unmodified parser in
``src/noisemaker_cpu/dsl``; the assertions describe the AST the canonical 2.x
grammar produces. Stdlib unittest only -- no pytest, no reference checkout.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.error import DslError  # noqa: E402
from noisemaker_cpu.dsl.parser import parse_dsl  # noqa: E402


def _program(body):
    return f"search synth\n{body}\nrender(o0)\n"


def _chain(body):
    """Parse ``body`` as a single chain statement and return its first chain."""
    ast = parse_dsl(_program(body))
    chains = ast["chains"]
    assert len(chains) == 1, json.dumps(chains)
    return chains[0]


def _names(chain):
    return [call["name"] for call in chain["calls"]]


def _call(chain, name):
    for call in chain["calls"]:
        if call["name"] == name:
            return call
    raise AssertionError(f"{name} missing from {_names(chain)}")


def _named_args(call):
    """Map of argument name -> AST value, for a named-argument call."""
    return {arg["name"]: arg["value"] for arg in call["args"]}


def _is_chain(value):
    return isinstance(value, dict) and value.get("kind") == "Chain"


ORACLE_MATERIAL = (
    'mesh("sphere").material('
    'solid(color: [1, 0.5, 0.2]).blend(mode: "alpha", opacity: 0.5)'
    ").write(o0)"
)


class TransparencyBlendTests(unittest.TestCase):
    def test_oracle_alpha_chain_keeps_its_nested_value_shape(self):
        chain = _chain(ORACLE_MATERIAL)
        self.assertEqual(_names(chain), ["mesh", "material", "write"])
        self.assertEqual(chain["calls"][0]["args"][0]["value"], "sphere")

        material = _call(chain, "material")
        self.assertEqual(material["argMode"], "positional")
        self.assertEqual(len(material["args"]), 1)
        self.assertIsNone(material["args"][0]["name"])

        surface = material["args"][0]["value"]
        self.assertTrue(_is_chain(surface), json.dumps(surface)[:200])
        self.assertEqual(_names(surface), ["solid", "blend"])

    def test_solid_color_vector_is_unchanged_by_blend(self):
        surface = _call(_chain(ORACLE_MATERIAL), "material")["args"][0]["value"]
        solid = _call(surface, "solid")
        self.assertEqual(solid["argMode"], "named")
        self.assertEqual(_named_args(solid)["color"], [1.0, 0.5, 0.2])

    def test_blend_mode_and_opacity_are_named_numbers_and_strings(self):
        surface = _call(_chain(ORACLE_MATERIAL), "material")["args"][0]["value"]
        blend = _call(surface, "blend")
        self.assertEqual(blend["argMode"], "named")
        self.assertEqual([arg["name"] for arg in blend["args"]], ["mode", "opacity"])
        self.assertEqual(blend["args"][0]["value"], "alpha")
        self.assertIsInstance(blend["args"][0]["value"], str)
        self.assertEqual(blend["args"][1]["value"], 0.5)

    def test_additive_mode_is_preserved_verbatim(self):
        source = ORACLE_MATERIAL.replace('"alpha"', '"add"')
        surface = _call(_chain(source), "material")["args"][0]["value"]
        self.assertEqual(_named_args(_call(surface, "blend"))["mode"], "add")

    def test_blend_arg_locations_point_at_their_own_tokens(self):
        surface = _call(_chain(ORACLE_MATERIAL), "material")["args"][0]["value"]
        blend = _call(surface, "blend")
        for arg in blend["args"]:
            self.assertEqual(arg["loc"]["line"], 2)
        self.assertEqual(blend["args"][0]["loc"]["column"], 65)
        self.assertEqual(blend["args"][1]["loc"]["column"], 83)

    def test_blend_chain_tolerates_semicolons_comments_and_newlines(self):
        source = (
            "mesh(\"sphere\")\n"
            "  .material(\n"
            "    solid(color: [1, 0.5, 0.2]) /* coat */\n"
            "      .blend(mode: \"alpha\", opacity: 0.5) // veil\n"
            "  ).write(o0);\n"
        )
        surface = _call(_chain(source), "material")["args"][0]["value"]
        self.assertEqual(_names(surface), ["solid", "blend"])
        self.assertEqual(_named_args(_call(surface, "blend"))["opacity"], 0.5)

    def test_blend_survives_a_let_binding(self):
        ast = parse_dsl(
            _program(
                "let coat = solid(color: [1, 0.5, 0.2]).blend(mode: \"alpha\", opacity: 0.5)\n"
                'mesh("sphere").material(coat).write(o0)'
            )
        )
        self.assertEqual(len(ast["bindings"]), 1)
        bound = ast["bindings"][0]["value"]
        self.assertTrue(_is_chain(bound))
        self.assertEqual(_names(bound), ["solid", "blend"])

    def test_blend_rejects_a_positional_named_mix(self):
        with self.assertRaises(DslError) as ctx:
            parse_dsl(_program('solid(color: [1, 0.5, 0.2]).blend(mode: "alpha", 0.5).write(o0)'))
        self.assertIn("Cannot mix positional and named arguments", str(ctx.exception))


class BillboardAndSpriteTests(unittest.TestCase):
    def test_billboard_width_and_height(self):
        chain = _chain("billboard(width: 0.5, height: 0.5).write(o0)")
        self.assertEqual(_names(chain), ["billboard", "write"])
        call = _call(chain, "billboard")
        self.assertEqual([arg["name"] for arg in call["args"]], ["width", "height"])
        self.assertEqual(_named_args(call), {"width": 0.5, "height": 0.5})

    def test_sprite_size(self):
        call = _call(_chain("sprite(size: 0.3).write(o0)"), "sprite")
        self.assertEqual(call["argMode"], "named")
        self.assertEqual(_named_args(call), {"size": 0.3})


class LineAndRibbonPointsTests(unittest.TestCase):
    def test_line_points_are_nested_numeric_arrays(self):
        call = _call(_chain("line(points: [[0,0,0],[1,1,0]], width: 2).write(o0)"), "line")
        args = _named_args(call)
        self.assertEqual(sorted(args), ["points", "width"])
        self.assertEqual(args["points"], [[0, 0, 0], [1, 1, 0]])
        for point in args["points"]:
            self.assertIsInstance(point, list)
            self.assertEqual(len(point), 3)
        self.assertEqual(args["width"], 2)

    def test_ribbon_accepts_three_points_and_a_fractional_width(self):
        call = _call(
            _chain("ribbon(points: [[0,0,0],[1,0,0],[2,1,0]], width: 0.2).write(o0)"), "ribbon"
        )
        args = _named_args(call)
        self.assertEqual(args["points"], [[0, 0, 0], [1, 0, 0], [2, 1, 0]])
        self.assertEqual(args["width"], 0.2)

    def test_multiline_points_with_trailing_commas(self):
        source = (
            "ribbon(points: [\n"
            "  [0, 0, 0],\n"
            "  [1, 0, 0],\n"
            "  [2, 1, 0],\n"
            "], width: 0.2,).write(o0)"
        )
        args = _named_args(_call(_chain(source), "ribbon"))
        self.assertEqual(len(args["points"]), 3)
        self.assertEqual(args["points"][2], [2, 1, 0])
        self.assertEqual(args["width"], 0.2)

    def test_negative_and_arithmetic_point_components_fold(self):
        call = _call(
            _chain("line(points: [[0,0,0],[-1,1 + 0.5,0]], width: 2).write(o0)"), "line"
        )
        self.assertEqual(_named_args(call)["points"][1], [-1, 1.5, 0])

    def test_empty_point_list_is_still_an_array_literal(self):
        call = _call(_chain("line(points: [], width: 2).write(o0)"), "line")
        self.assertEqual(_named_args(call)["points"], [])


class WireframeTests(unittest.TestCase):
    def test_wireframe_width_follows_mesh(self):
        chain = _chain('mesh("box").wireframe(width: 1.5).write(o0)')
        self.assertEqual(_names(chain), ["mesh", "wireframe", "write"])
        self.assertEqual(_call(chain, "mesh")["args"][0]["value"], "box")
        call = _call(chain, "wireframe")
        self.assertEqual(call["argMode"], "named")
        self.assertEqual(_named_args(call), {"width": 1.5})

    def test_wireframe_chain_continues_across_lines(self):
        chain = _chain('mesh("box")\n  .wireframe(width: 1.5)\n  .write(o0)')
        self.assertEqual(_names(chain), ["mesh", "wireframe", "write"])

    def test_wireframe_argument_rejects_a_named_positional_mix(self):
        with self.assertRaises(DslError) as ctx:
            parse_dsl(_program('mesh("box").wireframe(width: 1.5, 2).write(o0)'))
        self.assertIn("Cannot mix positional and named arguments", str(ctx.exception))


class NonSolidInventoryTests(unittest.TestCase):
    """The five non-solid entry points all parse; none needs catalogue lookup."""

    SOURCES = {
        "billboard": "billboard(width: 0.5, height: 0.5)",
        "sprite": "sprite(size: 0.3)",
        "line": "line(points: [[0,0,0],[1,1,0]], width: 2)",
        "ribbon": "ribbon(points: [[0,0,0],[1,0,0],[2,1,0]], width: 0.2)",
        "wireframe": 'mesh("box").wireframe(width: 1.5)',
    }

    def test_each_non_solid_form_parses_to_a_single_chain(self):
        for label, source in self.SOURCES.items():
            with self.subTest(form=label):
                ast = parse_dsl(_program(f"{source}.write(o0)"))
                self.assertEqual(len(ast["chains"]), 1)
                self.assertEqual(ast["chains"][0]["calls"][-1]["name"], "write")
                self.assertEqual(ast["render"], {"kind": "surface", "name": "o0",
                                                "loc": ast["render"]["loc"]})

    def test_parse_reports_no_unknown_effect_for_non_solid_forms(self):
        for label, source in self.SOURCES.items():
            with self.subTest(form=label):
                try:
                    parse_dsl(_program(f"{source}.write(o0)"))
                except DslError as error:  # pragma: no cover - failure detail
                    self.fail(f"{label}: {error}")

    def test_two_non_solid_calls_can_be_chained(self):
        chain = _chain("billboard(width: 0.5, height: 0.5).wireframe(width: 2).write(o0)")
        self.assertEqual(_names(chain), ["billboard", "wireframe", "write"])


if __name__ == "__main__":
    unittest.main()
