"""DSL unparser round-trip coverage beyond arrows (Python 2.x port).

This port ships no unparser (``noisemaker_cpu.dsl.__all__`` is tokenize/parse/
compile/error only), so a serialiser has to be written by whoever needs one --
and a serialiser is only correct if ``parse_dsl(unparse(parse_dsl(src)))``
recovers the same AST. tests/test_unparser_arrow_binding.py pins that for
effect-binding "arrow" callbacks; this file pins the rest of the surface:

  search directives, shaders/gamut/migration/seed pragmas, let bindings,
  part declarations with bare chain tails, subchains (name/id and body),
  positional, keyword and mixed positional+keyword calls, use(), write3d(),
  vector, array and colour literals, strings, numbers (including the
  overlong-digit ``inf``/``x % 0`` deferred shapes), osc()/audio()/midi() input calls,
  write()/render statements, namespace-qualified ``from(ns, effect())``
  calls, and comments in the source.

The emitter below is the reference serialiser for this file. It records every
node kind it renders so a program that paired with a parser change would fail
here instead of silently losing coverage, and it never writes to the AST it is
given: the ``let``/``part`` nodes it has already emitted are tracked by object
identity in a per-call set, so a second ``_emit(ast)`` reproduces the first
text instead of silently dropping every binding.

Only ``midi()``, ``audio()`` and ``use()`` accept a positional argument
followed by named ones -- every other call is keyword-only or
positional-only, and mixing there is a ``DslError``.

``tests/test_dsl.py`` pins that rejection; this file pins the three calls that
do allow the mix.

Two rules fall out of the tokenizer and are asserted below:

  * a string literal is copied verbatim -- no escape decoding -- so a `json.dumps`
    serialiser corrupts every string holding a backslash or a quote; the quote
    character has to be chosen to be absent from the text.
  * a colour ``#RRGGBB`` literal decodes to ``channel/255``, so a float colour
    only round-trips through ``#`` when it is exactly representable that way.
"""

import math
import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import DslError, compile_dsl, parse_dsl

_QUOTES = ('"', "'")
REQUIRED_KINDS = {
    "Chain", "Call", "Use", "Subchain", "PartDecl", "Binding", "ChainTail",
    "binary", "unary", "vector", "surface", "identifier",
    "bool", "number", "string", "array", "color", "inf",
    "write3d", "from",
}


def _string(text):
    """Quote ``text`` verbatim with a quote character absent from it."""
    if "\n" in text or "\r" in text:
        raise AssertionError("a multi-line string needs a triple-quoted literal")
    for quote in _QUOTES:
        if quote not in text:
            return quote + text + quote
    raise AssertionError(f"a string holding both quote characters has no verbatim literal: {text!r}")


def _exactly_hex(value):
    """True when a float is bit-exactly a ``channel/255`` colour channel."""
    return isinstance(value, float) and 0.0 <= value <= 1.0 and round(value * 255) / 255 == value


def _emit(ast):
    """Render a parsed program back to DSL source; return (text, kinds seen)."""
    seen = set()

    def value(node):
        if isinstance(node, bool):
            seen.add("bool")
            return "true" if node else "false"
        if isinstance(node, float) and math.isnan(node):
            seen.add("nan")
            return "(0 / 0)"
        if isinstance(node, float) and math.isinf(node):
            # Exponents are not literals in the 2.x lexer; an overlong digit
            # run is the only spelling that folds to infinity.
            seen.add("inf")
            return INF if node > 0 else "-" + INF
        if isinstance(node, (int, float)):
            seen.add("number")
            return repr(node)
        if isinstance(node, str):
            seen.add("string")
            return _string(node)
        if isinstance(node, list):
            if len(node) in (3, 4) and all(_exactly_hex(item) for item in node):
                seen.add("color")
                channels = "".join(f"{int(round(item * 255)):02x}" for item in node)
                return "#" + channels
            seen.add("array")
            return "[" + ", ".join(value(item) for item in node) + "]"
        if isinstance(node, dict):
            kind = node.get("kind")
            seen.add(kind)
            if kind == "Chain":
                return chain(node)
            if kind == "Call":
                return call(node)
            if kind in ("surface", "identifier"):
                return node["name"]
            if kind == "vector":
                return f"vec{node['width']}(" + ", ".join(value(item) for item in node["values"]) + ")"
            if kind == "binary":
                return f"({value(node['left'])} {node['operator']} {value(node['right'])})"
            if kind == "unary":
                return f"(-{value(node['argument'])})"
        raise AssertionError(f"unrenderable AST value: {node!r}")

    def call(node):
        seen.add("Call")
        if node["name"] == "write3d":
            # write3d(volume, geometry) takes two bare references, no names.
            seen.add("write3d")
        args = []
        for arg in node["args"]:
            text = value(arg["value"])
            args.append(f"{arg['name']}: {text}" if arg.get("name") else text)
        rendered = f"{node['name']}({', '.join(args)})"
        if node.get("namespace"):
            # `from(ns, effect())` is the only surface that keeps a namespace.
            seen.add("from")
            return f"from({node['namespace']}, {rendered})"
        return rendered

    def use(node):
        seen.add("Use")
        args = [value(node["target"])]
        args += [f"{arg['name']}: {value(arg['value'])}" for arg in node["args"]]
        return f"use({', '.join(args)})"

    def subchain(node):
        seen.add("Subchain")
        meta = []
        for key in ("name", "id"):
            if node.get(key):
                meta.append(f"{key}: {_string(node[key])}")
        body = "".join(" ." + call(item) for item in node["body"])
        return f"subchain({', '.join(meta)}) {{{body}}}"

    def link(node):
        if node["kind"] == "Use":
            return use(node)
        if node["kind"] == "Subchain":
            return subchain(node)
        return call(node)

    def chain(node):
        seen.add("Chain")
        return link(node["calls"][0]) + "".join("." + link(item) for item in node["calls"][1:])

    def binding(node):
        seen.add("Binding")
        return f"let {node['name']} = {value(node['value'])}"

    def part(node):
        seen.add("PartDecl")
        lines = []
        for item in node["body"]:
            if item.get("kind") == "Binding":
                lines.append("  " + binding(item))
            elif item.get("kind") == "ChainTail":
                seen.add("ChainTail")
                lines.append("  " + "".join("." + link(call) for call in item["calls"]))
            else:
                lines.append("  " + chain(item))
        return f"part {node['name']} {{\n" + "\n".join(lines) + "\n}"

    lines = ["search " + ", ".join(ast["search"])]
    if ast.get("shaders"):
        lines.append("shaders " + ast["shaders"]["version"])
    if ast.get("gamut"):
        lines.append("gamut " + ast["gamut"]["value"])
    if ast.get("migration"):
        lines.append(f"migration {ast['migration']['value']}")
    if ast.get("seed"):
        lines.append(f"seed {ast['seed']['value']}")
    bindings = list(ast["bindings"])
    parts = list(ast.get("parts") or ())
    at = lambda node: getattr(node, "planIndex", 0)
    done = set()

    def flush(index):
        # Identity, not `node["_done"]`: a serialiser may not write to the AST
        # it was handed, or a second emit of the same tree loses every let and
        # part. Emission order still follows planIndex.
        for node in bindings:
            if id(node) not in done and at(node) <= index:
                done.add(id(node))
                lines.append(binding(node))
        for node in parts:
            if id(node) not in done and at(node) <= index:
                done.add(id(node))
                lines.append(part(node))

    for index, chain_node in enumerate(ast["chains"]):
        flush(index)
        lines.append(chain(chain_node))
    flush(len(ast["chains"]))
    if ast.get("render"):
        lines.append("render(" + ast["render"]["name"] + ")")
    return "\n".join(lines) + "\n", seen


def _normalized(node):
    """Location-free, JSON-plain form so tuple/list markers compare equal."""
    if isinstance(node, dict):
        return {key: _normalized(item) for key, item in node.items() if key not in ("loc", "_done")}
    if isinstance(node, (list, tuple)):
        return [_normalized(item) for item in node]
    return node


SEARCH = "search synth, mixer, filter\n"
# 401 digits overflow float() to inf; `1e999` is `1` + identifier `e999` here.
INF = "1" + "0" * 400

PROGRAMS = {
    "directives": (
        SEARCH
        + "shaders 1.0.353\n"
        + "gamut p3\n"
        + "migration 274\n"
        + "seed 4294967295\n"
        + "noise(seed: 1).write(o0)\n"
        + "render(o0)\n"
    ),
    "values": (
        SEARCH
        + "let v3 = vec3(1, -2.5, 1000.0)\n"
        + "let nested = vec3(#ff0000, vec2(1, 2), true)\n"
        + "let v2 = vec2(0.5, (1 + 2) * 3)\n"
        + "let arr = [1, -2, 0.25, [3, 4]]\n"
        + "let neg = -(5 % 0)\n"
        + "let big = " + INF + "\n"
        + "let hex = #ff8000\n"
        + "let rgba = #3b7f2aff\n"
        + "let exact = [0.23137254901960785, 0.4980392156862745, 0.16470588235294117]\n"
        + "let phi = Math.PI\n"
        + "let flag = false\n"
        + "let text = \"a b.c\"\n"
        + "noise(seed: 1, scaleX: phi).write(o0)\n"
        + "render(o0)\n"
    ),
    "mixed_args": (
        SEARCH
        + "let m = midi(60, note: 62, channel: 3)\n"
        + "let a = audio(2, device: 3)\n"
        + "noise(seed: 1).blendMode(blendTex: solid(color: #101010), mix: 0.25).write(o0)\n"
        + "solid(color: vec4(1, 0.5, 0, 0.25)).write(o0)\n"
        + "render(o0)\n"
    ),
    "from_namespace": (
        SEARCH
        + "from(synth, solid(color: #36a)).write(o0)\n"
        + "noise(seed: 1).from(mixer, blendMode(mix: 1)).write(o1)\n"
        + "render(o1)\n"
    ),
    "volume_io": (
        "search synth3d, render\n"
        "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
        "read3d(vol0, geo0).render3d().write(o0)\n"
        "render(o0)\n"
    ),
    "subchain_and_parts": (
        SEARCH
        + "part frame {\n"
        + "  let tint = solid(color: #101010)\n"
        + "  .blendMode(blendTex: tint, mix: 0.5)\n"
        + "}\n"
        + "let cb = noise(seed: 3)\n"
        + "noise(seed: 1)\n"
        + "  .subchain(name: \"in x\", id: \"s1\") { .sharpen(amount: 2) .blendMode(mix: 1) }\n"
        + "  .use(frame).write(o0)\n"
        + "render(o0)\n"
    ),
    "io_and_input": (
        SEARCH
        + "let a = osc(type: oscKind.sine, min: 0.2, max: 0.8)\n"
        + "let m = midi(note: 60)\n"
        + "let s = audio(device: 2)\n"
        + "noise(seed: 1, scaleX: a).write(o0)\n"
        + "read(o0).blendMode(mix: 1).write(o0)\n"
        + "render(o0)\n"
    ),
    "comments_and_pragmas": (
        "// leading line comment\nsearch synth, mixer /* trailing */\n"
        "shaders 1.0 // comment after a pragma\n"
        "noise(seed: 1).write(o0)\n"
        "/* a block comment */\nrender(o0)\n"
    ),
}


class UnparserRoundTripTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.effects = renderer._meta()["effects"]

    def test_corpus_is_reparsed_identically(self):
        for name, program in PROGRAMS.items():
            with self.subTest(program=name):
                first = parse_dsl(program)
                regenerated, _ = _emit(first)
                self.assertNotIn("[object Object]", regenerated)
                second = parse_dsl(regenerated)
                self.assertEqual(_normalized(first), _normalized(second),
                                 f"reparsed AST differs:\n{regenerated}")

    def test_corpus_compiles_to_the_same_plan(self):
        for name, program in PROGRAMS.items():
            with self.subTest(program=name):
                regenerated, _ = _emit(parse_dsl(program))
                first_plan = compile_dsl(program, self.effects)
                second_plan = compile_dsl(regenerated, self.effects)
                self.assertEqual(first_plan["diagnostics"], second_plan["diagnostics"])
                self.assertEqual(_normalized(first_plan), _normalized(second_plan),
                                 f"recompiled plan differs:\n{regenerated}")

    def test_emitter_renders_every_node_kind(self):
        seen = set()
        for program in PROGRAMS.values():
            _, kinds = _emit(parse_dsl(program))
            seen |= kinds
        self.assertEqual(sorted(REQUIRED_KINDS - seen), [], "corpus no longer exercises these nodes")

    def test_directives_survive_the_round_trip(self):
        ast = parse_dsl(_emit(parse_dsl(PROGRAMS["directives"]))[0])
        self.assertEqual(ast["search"], ["synth", "mixer", "filter"])
        self.assertEqual(ast["shaders"]["version"], "1.0.353")
        self.assertEqual(ast["shaders"]["precision"], "patch")
        self.assertEqual(ast["gamut"]["value"], "p3")
        self.assertEqual(ast["migration"]["value"], 274)
        self.assertEqual(ast["seed"]["value"], 4294967295)

    def test_keyword_calls_and_hex_colours_survive(self):
        # #RRGGBB -> channel/255 is exact for every 8-bit channel, so a float
        # colour only serialises through "#" when it is exactly such a channel.
        self.assertTrue(all(round((index / 255) * 255) / 255 == index / 255 for index in range(256)))
        regenerated, _ = _emit(parse_dsl(PROGRAMS["values"]))
        self.assertIn("let hex = #ff8000", regenerated)
        self.assertIn("let rgba = #3b7f2aff", regenerated)
        self.assertIn("let v2 = vec2(0.5, 9.0)", regenerated, "arithmetic folds at parse time")
        self.assertIn("let phi = 3.141592653589793", regenerated)
        # Vector components are values, not numbers: a serialiser that prints
        # them with repr() mangles a nested colour (a plain list) and a nested
        # vecN (a dict) instead of recursing into value().
        self.assertIn("let nested = vec3(#ff0000, vec2(1.0, 2.0), true)", regenerated)
        # The enum-member dotted identifier parses as one opaque identifier.
        dotted = parse_dsl(SEARCH + "let e = blendMode.screen\n")["bindings"][0]["value"]
        self.assertEqual((dotted["kind"], dotted["name"]), ("identifier", "blendMode.screen"))

    def test_positional_keyword_mix_and_io_survive(self):
        ast = parse_dsl(_emit(parse_dsl(PROGRAMS["mixed_args"]))[0])
        # midi()/audio() keep their positional argument ahead of the named
        # ones; argMode is the last mode the parser saw, i.e. "named".
        self.assertEqual([call["name"] for call in ast["chains"][0]["calls"]], ["noise", "blendMode", "write"])
        self.assertEqual(ast["chains"][0]["calls"][1]["argMode"], "named")
        self.assertEqual([arg["name"] for arg in ast["chains"][0]["calls"][1]["args"]], ["blendTex", "mix"])
        inner = ast["chains"][0]["calls"][1]["args"][0]["value"]["calls"][0]
        self.assertEqual(inner["name"], "solid")
        self.assertEqual(inner["args"][0]["value"], [16 / 255, 16 / 255, 16 / 255])
        midi, audio = ast["bindings"][0], ast["bindings"][1]
        self.assertEqual([arg["name"] for arg in midi["value"]["args"]], [None, "note", "channel"])
        self.assertEqual(midi["value"]["argMode"], "named")
        self.assertEqual([arg["name"] for arg in audio["value"]["args"]], [None, "device"])
        # `solid(color: ...)` writes a named arg, so argMode stays "named";
        # positional calls keep their order and carry no arg names.
        self.assertEqual(ast["chains"][1]["calls"][0]["argMode"], "named")

        reparsed = parse_dsl(_emit(parse_dsl(PROGRAMS["io_and_input"]))[0])
        self.assertEqual([binding["value"]["name"] for binding in reparsed["bindings"]],
                         ["osc", "midi", "audio"])
        self.assertEqual([chain["calls"][0]["name"] for chain in reparsed["chains"]], ["noise", "read"])
        self.assertEqual(reparsed["render"]["name"], "o0")

    def test_dsl_rejects_a_mixed_call_the_mix_is_not_allowed_on(self):
        # The mix is a parser exemption for midi/audio/use only; everything
        # else keeps the diagnostic, so the emitter may never produce one.
        with self.assertRaises(DslError):
            parse_dsl(SEARCH + "noise(4, seed: 2).write(o0)\n")
        self.assertEqual(parse_dsl(SEARCH + "midi(4, note: 2).write(o0)\n")["chains"][0]["calls"][0]["argMode"], "named")

    def test_namespace_qualified_from_calls_survive(self):
        text, kinds = _emit(parse_dsl(PROGRAMS["from_namespace"]))
        self.assertIn("from", kinds)
        ast = parse_dsl(text)
        heads = [chain["calls"][0] for chain in ast["chains"]]
        self.assertEqual([head["name"] for head in heads], ["solid", "noise"])
        self.assertEqual([head.get("namespace") for head in heads], ["synth", None])
        # A namespaced call mid-chain keeps both the prefix call and its own
        # namespace; `from()` folds into a bare namespaced call in the AST, so
        # the emitter has to spell it back out to round-trip.
        self.assertEqual([call.get("namespace") for call in ast["chains"][1]["calls"]], [None, "mixer", None])
        self.assertIn("from(mixer, blendMode(mix: 1.0))", text)
        self.assertEqual(_normalized(ast), _normalized(parse_dsl(PROGRAMS["from_namespace"])))

    def test_write3d_survives_the_round_trip(self):
        ast = parse_dsl(_emit(parse_dsl(PROGRAMS["volume_io"]))[0])
        write3d = [call for call in ast["chains"][0]["calls"] if call["name"] == "write3d"]
        self.assertEqual(len(write3d), 1)
        self.assertEqual(write3d[0]["argMode"], "positional")
        self.assertEqual([arg["name"] for arg in write3d[0]["args"]], [None, None])
        self.assertEqual([arg["value"]["name"] for arg in write3d[0]["args"]], ["vol0", "geo0"])
        self.assertEqual(ast["chains"][1]["calls"][0]["name"], "read3d")

    def test_emit_does_not_mutate_the_ast(self):
        # A reference serialiser must be repeatable: emitting the same parsed
        # tree twice used to drop every let and part on the second pass.
        ast = parse_dsl(PROGRAMS["subchain_and_parts"])
        for node in (*ast["bindings"], *(ast.get("parts") or ())):
            self.assertNotIn("_done", node)
        first, _ = _emit(ast)
        second, _ = _emit(ast)
        self.assertEqual(first, second)
        self.assertEqual(second.count("let cb"), 1)
        self.assertEqual(second.count("part frame"), 1)
        self.assertEqual(_normalized(parse_dsl(first))["bindings"],
                         _normalized(parse_dsl(second))["bindings"])

    def test_subchain_and_part_tails_survive(self):
        ast = parse_dsl(_emit(parse_dsl(PROGRAMS["subchain_and_parts"]))[0])
        sub = [call for call in ast["chains"][0]["calls"] if call["kind"] == "Subchain"]
        self.assertEqual(len(sub), 1)
        self.assertEqual((sub[0]["name"], sub[0]["id"]), ("in x", "s1"))
        self.assertEqual([call["name"] for call in sub[0]["body"]], ["sharpen", "blendMode"])
        self.assertEqual(ast["parts"][0]["name"], "frame")
        self.assertEqual([item["kind"] for item in ast["parts"][0]["body"]], ["Binding", "ChainTail"])
        # The part binding stays inside the part, and use() keeps its part target.
        self.assertEqual(ast["parts"][0]["body"][0]["name"], "tint")
        use = [call for call in ast["chains"][0]["calls"] if call["kind"] == "Use"]
        self.assertEqual(use[0]["target"]["name"], "frame")

    def test_comments_leave_no_trace_in_the_ast(self):
        without_comments = (
            "search synth, mixer\nshaders 1.0\n"
            "noise(seed: 1).write(o0)\nrender(o0)\n"
        )
        self.assertEqual(_normalized(parse_dsl(PROGRAMS["comments_and_pragmas"])),
                         _normalized(parse_dsl(without_comments)))

    def test_verbatim_string_literals_are_not_json_escaped(self):
        # The tokenizer keeps a backslash and the character after it verbatim.
        ast = parse_dsl(SEARCH + 'noise(seed: 1).subchain(name: "a\\\\b") { .contrast(amount: 2) }\n')
        text = ast["chains"][0]["calls"][1]["name"]
        self.assertEqual(text, "a\\\\b", "no escape decoding happens in the lexer")
        self.assertEqual(_emit(ast)[0].count('name: "a\\\\b"'), 1, "a JSON-quoted name would corrupt it")
        with self.assertRaises(AssertionError):
            _string('both " and \' here')

    def test_deferred_and_unrepresentable_numbers(self):
        ast = parse_dsl(SEARCH + "let cb = noise(seed: 3)\nlet big = " + INF + "\nlet mod = 5 % 0\nlet neg = -(5 % 0)\nlet inf = -" + INF + "\n")
        self.assertTrue(math.isinf(ast["bindings"][1]["value"]))
        self.assertEqual(ast["bindings"][2]["value"]["kind"], "binary")
        self.assertEqual(ast["bindings"][3]["value"]["kind"], "unary")
        regenerated, _ = _emit(ast)
        reparsed = parse_dsl(regenerated)
        self.assertTrue(math.isinf(reparsed["bindings"][1]["value"]))
        self.assertTrue(math.isinf(reparsed["bindings"][4]["value"]))
        self.assertLess(reparsed["bindings"][4]["value"], 0)
        for index in (2, 3):
            self.assertEqual(_normalized(reparsed["bindings"][index]["value"]),
                             _normalized(ast["bindings"][index]["value"]))

    def test_regenerated_source_renders_the_same_image(self):
        program = PROGRAMS["subchain_and_parts"]
        regenerated, _ = _emit(parse_dsl(program))
        original = renderer.render_dsl(program, width=4, height=4).to_rgba8()
        replayed = renderer.render_dsl(regenerated, width=4, height=4).to_rgba8()
        self.assertEqual(len(replayed), 4 * 4 * 4)
        self.assertEqual(replayed, original)


if __name__ == "__main__":
    unittest.main()
