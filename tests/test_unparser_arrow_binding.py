"""Effect-binding "arrow function" round-trip for the Polymorphic DSL.

Upstream noisemaker 2.x commit 41e7449e fixed the DSL unparser
(shaders/src/lang/unparser.js) so that effect bindings holding arrow functions
serialized as "[object Object]". This port ships no unparser. The public front-end is exactly
``noisemaker_cpu.dsl.__all__`` (tokenize_dsl, parse_dsl, compile_dsl, DslError)
and the lexer copies an ``=>`` body into one FUNC token that the parser does
not accept in any position, so arrow source is rejected with a located error
rather than mis-serialized.

The arrow-function role -- a callable-producing argument, i.e. a chain handed
to an effect parameter -- is carried here by inline texture arguments,
let-bound partials and part-bound partials. The tests below:

  1. render the parsed AST back to DSL source with a small test-local emitter
     (the stand-in for the missing unparser), assert the emitted text is valid
     source and never contains "[object Object]";
  2. re-parse and re-compile that emitted source and compare the complete plan
     and diagnostics with the original;
  3. reload an AST from JSON, re-emit and re-compile it, and require the same
     plan, so the guarantee holds on the plain-data (serialized) form.

Plan note: the compiler lowers surface bindings to tuples such as
("surface", "inline:0") (compiler._surface_marker), which JSON reloads as
lists; renderer._resolve_surface_marker accepts either. Comparisons below
normalise tuples to lists and drop "loc" mirrors.
"""

import json
import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl

SEARCH = "search synth, mixer\n"

# Inline callback argument: the nearest arrow-function analogue in this DSL.
INLINE = SEARCH + (
    "noise(seed: 1).blendMode(blendTex: noise(seed: 2), mix: 0.25)"
    ".blendMode(blendTex: solid(color: #ff8000), mix: 0.5).write(o0)\n"
    "render(o0)\n"
)
# The first callback on its own, for the lowering-equivalence check.
INLINE_ONE = SEARCH + (
    "noise(seed: 1).blendMode(blendTex: noise(seed: 2), mix: 0.25).write(o0)\n"
    "render(o0)\n"
)
# The same callback bound to a let name and placed in a part body.
LET_BOUND = SEARCH + (
    "let tint = noise(seed: 2)\n"
    "let base = blendMode(blendTex: tint, mix: 0.25)\n"
    "noise(seed: 1).base().write(o0)\n"
    "render(o0)\n"
)
PART_BOUND = SEARCH + (
    "part frame {\n"
    "  .blendMode(blendTex: noise(seed: 2), mix: 0.25)\n"
    "}\n"
    "noise(seed: 1).use(frame).write(o0)\n"
    "render(o0)\n"
)


def _emit(ast):
    """Render a parsed program back to DSL source (test-local unparser)."""

    def value(node):
        if isinstance(node, bool):
            return "true" if node else "false"
        if isinstance(node, (int, float)):
            return repr(float(node))
        if isinstance(node, str):
            return json.dumps(node)
        if isinstance(node, list):
            return "[" + ", ".join(value(item) for item in node) + "]"
        if isinstance(node, dict):
            kind = node.get("kind")
            if kind == "Chain":
                return chain(node)
            if kind == "Call":
                return call(node)
            if kind == "surface":
                return node["name"]
            if kind == "identifier":
                return node["name"]
        raise AssertionError(f"unrenderable AST value: {node!r}")

    def call(node):
        args = []
        for arg in node["args"]:
            text = value(arg["value"])
            args.append(f"{arg['name']}: {text}" if arg.get("name") else text)
        return f"{node['name']}({', '.join(args)})"

    def tail(calls):
        text = ""
        for item in calls:
            if item.get("kind") == "Use":
                targets = ", ".join(value(arg["value"]) for arg in item["args"])
                text += ".use(" + item["target"]["name"] + (", " + targets if targets else "") + ")"
            else:
                text += "." + call(item)
        return text

    def chain(node):
        return call(node["calls"][0]) + tail(node["calls"][1:])

    lines = ["search " + ", ".join(ast["search"])]
    for binding in ast["bindings"]:
        lines.append(f"let {binding['name']} = {value(binding['value'])}")
    for part in ast.get("parts") or ():
        lines.append(f"part {part['name']} {{")
        for item in part["body"]:
            if item.get("kind") == "Binding":
                lines.append(f"  let {item['name']} = {value(item['value'])}")
            else:
                lines.append("  " + tail(item["calls"]))
        lines.append("}")
    for statement in ast["chains"]:
        lines.append(chain(statement))
    if ast.get("render"):
        lines.append("render(" + ast["render"]["name"] + ")")
    return "\n".join(lines) + "\n"


def _normalized(node):
    """Location-free, JSON-plain form: tuples -> lists, drop loc mirrors."""
    if isinstance(node, dict):
        return {key: _normalized(item) for key, item in node.items() if key != "loc"}
    if isinstance(node, (list, tuple)):
        return [_normalized(item) for item in node]
    return node


def _steps(plan):
    return [
        [step.get("kind"), step.get("effect_id"), step.get("params", {}), step.get("surfaces", {})]
        for step in plan["chains"][0]["steps"]
    ]


class ArrowBindingRoundTripTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.effects = renderer._meta()["effects"]

    def test_no_unparser_api_is_exported(self):
        import noisemaker_cpu.dsl as dsl

        self.assertEqual(sorted(dsl.__all__), ["DslError", "compile_dsl", "parse_dsl", "tokenize_dsl"])
        for name in ("unparse", "unparse_dsl", "serialize_dsl", "serialize"):
            self.assertFalse(hasattr(dsl, name), name)

    def test_parsed_bindings_stay_plain_data(self):
        ast = parse_dsl(INLINE)
        text = json.dumps(ast)
        self.assertNotIn("[object Object]", text)
        self.assertEqual(json.loads(text), ast)

        calls = ast["chains"][0]["calls"]
        self.assertEqual([call["name"] for call in calls], ["noise", "blendMode", "blendMode", "write"])
        self.assertEqual([arg["name"] for arg in calls[1]["args"]], ["blendTex", "mix"])
        self.assertEqual(calls[0]["args"][0]["value"], 1.0)
        self.assertEqual(calls[1]["args"][1]["value"], 0.25)
        nested = calls[1]["args"][0]["value"]
        self.assertEqual(nested["kind"], "Chain")
        self.assertEqual(nested["calls"][0]["name"], "noise")
        self.assertEqual(nested["calls"][0]["args"][0]["value"], 2.0)
        solid = calls[2]["args"][0]["value"]
        self.assertEqual(solid["kind"], "Chain")
        self.assertEqual(solid["calls"][0]["name"], "solid")
        color = solid["calls"][0]["args"][0]["value"]
        self.assertIsInstance(color, list)
        self.assertEqual([type(item) for item in color], [float, float, float])
        self.assertEqual(calls[3]["args"][0]["value"]["kind"], "surface")

    def test_effect_binding_arguments_are_compiled_not_stringified(self):
        plan = compile_dsl(INLINE, self.effects)
        text = json.dumps(plan)
        self.assertNotIn("[object Object]", text)
        self.assertEqual(plan["diagnostics"], [])
        self.assertEqual(
            _steps(plan),
            [
                ["effect", "synth/noise", {"seed": 1.0}, {}],
                ["effect", "mixer/blendMode", {"mix": 0.25}, {"blendTex": ("surface", "inline:0")}],
                ["effect", "mixer/blendMode", {"mix": 0.5}, {"blendTex": ("surface", "inline:1")}],
                ["write", None, {}, {}],
            ],
        )
        # Each surface binding is a two-string marker, not text and not a param.
        for index, name in ((1, "inline:0"), (2, "inline:1")):
            step = plan["chains"][0]["steps"][index]
            self.assertEqual(sorted(step["surfaces"]), ["blendTex"])
            marker = step["surfaces"]["blendTex"]
            self.assertIsInstance(marker, tuple)
            self.assertEqual(len(marker), 2)
            self.assertEqual(marker[0], "surface")
            self.assertEqual(marker[1], name)
            self.assertEqual(step["params"], {"mix": 0.25 if index == 1 else 0.5})
        # The marker survives JSON as a two-element list, never as text.
        surfaces = json.loads(text)["chains"][0]["steps"][1]["surfaces"]
        self.assertEqual(surfaces, {"blendTex": ["surface", "inline:0"]})

    def test_unparsed_source_is_valid_and_recompiles_identically(self):
        for program in (INLINE, LET_BOUND, PART_BOUND):
            with self.subTest(program=program.splitlines()[-2]):
                first_ast = parse_dsl(program)
                regenerated = _emit(first_ast)

                self.assertNotIn("[object Object]", regenerated)
                self.assertIn("blendTex: ", regenerated)
                self.assertTrue(regenerated.endswith("render(o0)\n"))

                second_ast = parse_dsl(regenerated)
                self.assertEqual(_normalized(first_ast), _normalized(second_ast))

                first_plan = compile_dsl(program, self.effects)
                second_plan = compile_dsl(regenerated, self.effects)
                self.assertEqual(first_plan["diagnostics"], [])
                self.assertEqual(second_plan["diagnostics"], [])
                self.assertEqual(_normalized(first_plan), _normalized(second_plan))

    def test_json_replay_of_ast_recompiles_identically(self):
        # The AST reloaded from JSON loses the parser's in-memory attributes;
        # re-emitting that plain data must still compile to the same plan.
        first_ast = parse_dsl(INLINE)
        replayed_ast = json.loads(json.dumps(first_ast))
        self.assertEqual(_normalized(replayed_ast), _normalized(first_ast))

        regenerated = _emit(replayed_ast)
        self.assertNotIn("[object Object]", regenerated)
        self.assertEqual(regenerated, _emit(first_ast))

        plan = compile_dsl(regenerated, self.effects)
        self.assertEqual(plan["diagnostics"], [])
        self.assertEqual(_normalized(plan), _normalized(compile_dsl(INLINE, self.effects)))
        step = plan["chains"][0]["steps"][1]
        self.assertEqual(step["surfaces"]["blendTex"], ("surface", "inline:0"))

    def test_json_replay_of_plan_keeps_effect_bindings(self):
        plan = compile_dsl(INLINE, self.effects)
        replayed = json.loads(json.dumps(plan))
        self.assertEqual(_normalized(replayed), _normalized(plan))
        self.assertEqual(replayed["diagnostics"], [])
        self.assertEqual(replayed["render_surface"], "o0")

        steps = replayed["chains"][0]["steps"]
        self.assertEqual([step["kind"] for step in steps], ["effect", "effect", "effect", "write"])
        self.assertEqual(steps[1]["surfaces"], {"blendTex": ["surface", "inline:0"]})
        self.assertEqual(steps[2]["surfaces"], {"blendTex": ["surface", "inline:1"]})
        self.assertEqual(steps[1]["params"], {"mix": 0.25})

        # The reloaded list marker is still executable: the renderer accepts
        # both the compiled tuple and its JSON-plain list form.
        current = renderer.Surface(2, 2)
        written = renderer.Surface(2, 2)
        for marker in (steps[1]["surfaces"]["blendTex"], plan["chains"][0]["steps"][1]["surfaces"]["blendTex"]):
            self.assertIs(renderer._resolve_surface_marker(marker, current, {"inline:0": written}), written)
        self.assertIs(renderer._resolve_surface_marker("@current", current, {}), current)

    def test_regenerated_source_renders_identically(self):
        regenerated = _emit(parse_dsl(INLINE))
        original = renderer.render_dsl(INLINE, width=4, height=4).to_rgba8()
        replayed = renderer.render_dsl(regenerated, width=4, height=4).to_rgba8()
        self.assertEqual(len(replayed), 4 * 4 * 4)
        self.assertEqual(replayed, original, "the unparsed program must render the same image")

    def test_let_bound_and_part_bound_bindings_lower_identically(self):
        inline = _steps(compile_dsl(INLINE_ONE, self.effects))
        let_bound = _steps(compile_dsl(LET_BOUND, self.effects))
        part_bound = _steps(compile_dsl(PART_BOUND, self.effects))
        self.assertEqual(inline, let_bound)
        self.assertEqual(inline, part_bound)
        self.assertEqual(
            inline[1][3], let_bound[1][3], "the let-bound callback must keep its own inline chain marker"
        )

    def test_arrow_syntax_reports_a_located_error_not_object_object(self):
        # The lexer emits one FUNC token for "=> x", and the parser consumes no
        # FUNC in this position: the program is rejected with a located error,
        # never silently object-stringified.
        with self.assertRaises(DslError) as caught:
            parse_dsl(SEARCH + "noise(mix: (x) => x)\n")
        message = str(caught.exception)
        self.assertNotIn("[object Object]", message)
        self.assertRegex(message, r"^<[^>]+>:\d+:\d+: ")


if __name__ == "__main__":
    unittest.main()
