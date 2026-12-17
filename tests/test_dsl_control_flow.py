"""Control-flow parsing and compilation — port of noisemaker-cpu
test/dsl-control-flow.test.js against the real catalog bundle.

The authority parses and compiles if, elif, else, break, continue and return
into control-flow plans and does not render them.
"""

import re

import pytest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl


def _effects():
    return _meta()["effects"]


def _compile(source):
    return compile_dsl(source, _effects())


def _kinds(plan):
    return [entry.get("kind", "chain") for entry in plan["chains"]]


UNARY_PLUS_CHANCE = "search synth, filter\nnoise().write(o0)\nif (+chance(0.5)) {\n  noise().write(o1)\n}\nrender(o0)"

# Programs the authority accepts, with the kinds of the compiled top-level plans.
ACCEPTED = [
    ("search synth\nlet x = synth.noise\nlet y = x\nif (y.type.simplex) {}\nrender(o0)", ["branch"]),
    ("search synth\nlet x = synth.noise.type\nlet y = x\nif (y.simplex) {}\nrender(o0)", ["branch"]),
    (UNARY_PLUS_CHANCE, ["chain", "branch"]),
    ("search synth\nnoise().write(o0)\nif (chance(0.5)) {\n  noise().write(o1)\n}\nrender(o0)", ["chain", "branch"]),
    (
        "search synth\nnoise().write(o0)\nif (1) {\n  let x = 2\n  noise(scaleX: x).write(o1)\n}"
        " elif (0) {\n  break\n} else {\n  return\n}\nrender(o0)",
        ["chain", "branch"],
    ),
    ("search synth\nnoise().write(o0)\nreturn\nrender(o0)", ["chain", "return"]),
    ("search synth\nnoise().write(o0)\nreturn undefinedName\nrender(o0)", ["chain", "return"]),
    ("search synth\nnoise().write(o0)\ncontinue\nrender(o0)", ["chain", "continue"]),
    ("search synth\nlet a = 3\nnoise().write(o0)\nif (a) {\n  noise().write(o1)\n}\nrender(o0)", ["chain", "branch"]),
    ("search synth\nnoise().write(o0)\nif (time) {\n  noise().write(o1)\n}\nrender(o0)", ["chain", "branch"]),
    ('search synth\nnoise().write(o0)\nif ("s") {\n  noise().write(o1)\n}\nrender(o0)', ["chain", "branch"]),
    ("search synth\nnoise().write(o0)\nif (oscKind.sine) {\n  noise().write(o1)\n}\nrender(o0)", ["chain", "branch"]),
    (
        "search synth\nnoise().write(o0)\nif (synth.noise.type.simplex) {\n  noise().write(o1)\n}\nrender(o0)",
        ["chain", "branch"],
    ),
    ("search synth\nnoise().write(o0)\nif (palette.blueSkies) {\n  noise().write(o1)\n}\nrender(o0)", ["chain", "branch"]),
    ("search synth\nnoise().write(o0)\nif (bogusEffect().blur()) {\n  noise().write(o1)\n}\nrender(o0)", ["chain", "branch"]),
    (
        "search synth\nnoise().write(o0)\nif (1) {\n  if (0) {\n    noise().write(o1)\n  } else {\n    continue\n  }\n}\n"
        "render(o0)",
        ["chain", "branch"],
    ),
    ("search synth\nnoise().write(o0)\nif (1) {} elif (0) {} else {}\nrender(o0)", ["chain", "branch"]),
    ("search synth;\nnoise().write(o0);\nif (1) { noise().write(o1);; };\nrender(o0)", ["chain", "branch"]),
    ("search synth\nlet x = foo.return\nnoise().write(o0)\nrender(o0)", ["chain"]),
]

# Programs without an output surface: they compile, and the runtime refuses them.
SURFACELESS = ["if (true) {}", "return", "continue", "break"]

REFUSED = [
    ("search synth\nlet x = synth.noise\nlet y = x\nif (y.simplex) {}\nrender(o0)", "S001",
     "Unknown enum path: 'y\\.simplex'"),
    ("search synth\nlet a = noise\nif (a.type.simplex) {}\nrender(o0)", "S001", "Unknown enum path: 'a\\.type\\.simplex'"),
    ("search synth\nlet x = noise\nlet y = x\nif (y) {}\nrender(o0)", "S003", "Variable used before assignment: 'noise'"),
    ("search synth\nif (noise(scaleX: t)) {}\nlet t = 4\nrender(o0)", "S003", "Variable used before assignment: 't'"),
    ("search synth\nif (1) { let x = 5 } elif (x) {}\nrender(o0)", "S003", "Variable used before assignment: 'x'"),
    ("search synth\nif (oscKind.return) {}\nrender(o0)", "S001", "Unknown enum path: 'oscKind\\.return'"),
    ("search synth\nif (oscKind.o0) {}\nrender(o0)", "S001", "Unknown enum path: 'oscKind\\.o0'"),
    ("search synth\nnoise().write(o0)\nif (-chance(0.5)) {\n  noise().write(o1)\n}\nrender(o0)", None, "Expected number"),
    (
        "search synth\nnoise().write(o0)\nif (undefinedName) {\n  noise().write(o1)\n}\nrender(o0)",
        "S003",
        "Variable used before assignment: 'undefinedName'",
    ),
    (
        "search synth\nnoise().write(o0)\nif (b) {\n  noise().write(o1)\n}\nlet b = 1\nrender(o0)",
        "S003",
        "Variable used before assignment: 'b'",
    ),
    ("search synth\nnoise().write(o0)\nreturn b\nlet b = 1\nrender(o0)", "S003", "Variable used before assignment: 'b'"),
    ("search synth\nnoise().write(o0)\nif (noise) {\n  noise().write(o1)\n}\nrender(o0)", "S003",
     "Variable used before assignment: 'noise'"),
    (
        "search synth\nnoise().write(o0)\nif (oscKind.bogus) {\n  noise().write(o1)\n}\nrender(o0)",
        "S001",
        "Unknown enum path: 'oscKind\\.bogus'",
    ),
    ("search synth\nnoise().write(o0)\nelif (1) {\n}\nrender(o0)", None, "Expected effect or IO function name"),
    ("search synth\nnoise().write(o0)\nif 1 {\n}\nrender(o0)", None, r'Expected "\("'),
    ("search synth\nnoise().write(o0)\nif (1) {\n  render(o0)\n}", None, "Expected effect or IO function name"),
    ("search synth\nnoise().write(o0)\nif (1) {\n  noise().write(o1)\n", None, "Expected '}'"),
    ("search synth\nlet if = 1\nnoise().write(o0)\nrender(o0)", None, "Expected binding name after let"),
]


@pytest.mark.parametrize("source,kinds", ACCEPTED)
def test_control_flow_statements_compile_into_plans(source, kinds):
    plan = _compile(source)
    assert _kinds(plan) == kinds, source
    assert plan["render_surface"] == "o0", source


def test_an_if_keeps_its_condition_branches_and_block_scoped_lets():
    branch = _compile(
        "search synth\nlet x = 5\nnoise().write(o0)\nif (1) {\n  let x = 2\n  noise(scaleX: x).write(o1)\n}"
        " elif (0) {\n  break\n} else {\n  return 3\n}\nnoise(scaleX: x).write(o2)\nrender(o0)"
    )
    _, plan, after = branch["chains"]
    assert plan["kind"] == "branch"
    assert plan["condition"] == 1
    assert plan["then"][0]["steps"][0]["params"]["scaleX"] == 2
    assert len(plan["elif"]) == 1
    assert plan["elif"][0]["condition"] == 0
    assert [entry["kind"] for entry in plan["elif"][0]["then"]] == ["break"]
    assert [[entry["kind"], entry["value"]] for entry in plan["else"]] == [["return", 3]]
    # The block's `let x = 2` does not reach the statement after the block.
    assert after["steps"][0]["params"]["scaleX"] == 5


def test_a_condition_enum_path_follows_a_chained_value_binding():
    # A value binding whose expression is any identifier is followed, dotted or
    # not: `y` reaches `synth.noise.type.simplex` through `x`.
    chained = "search synth\nlet x = synth.noise.type\nlet y = x\nif (y.simplex) {}\nrender(o0)"
    assert _kinds(_compile(chained)) == ["branch"]
    # The same chain headed by the effect leaves no enum member, so it refuses.
    with pytest.raises(DslError) as excinfo:
        _compile("search synth\nlet x = synth.noise\nlet y = x\nif (y.simplex) {}\nrender(o0)")
    assert excinfo.value.code == "S001"
    assert "Unknown enum path: 'y.simplex'" in str(excinfo.value)


def test_the_render_surface_defaults_to_the_last_write_including_control_flow():
    assert _compile("search synth\nif (true) {\n  noise().write(o1)\n}")["render_surface"] == "o1"


def test_a_program_without_a_write_and_without_control_flow_still_needs_a_surface():
    with pytest.raises(DslError, match="No render surface specified"):
        _compile("search synth\nlet x = 1")


@pytest.mark.parametrize("source,code,message", REFUSED)
def test_control_flow_errors_follow_the_authority(source, code, message):
    with pytest.raises(DslError) as excinfo:
        _compile(source)
    assert getattr(excinfo.value, "code", None) == code, source
    assert re.search(message, str(excinfo.value)), source


@pytest.mark.parametrize("statement", SURFACELESS)
def test_control_flow_without_a_surface_compiles_but_fails_before_rendering(statement):
    source = f"search synth\n{statement}"
    assert _compile(source)["render_surface"] is None
    keyword = statement.split(" ")[0]
    with pytest.raises(ValueError, match=f"The runtime does not yet execute control flow \\('{keyword}'\\)"):
        render_dsl(source, width=2, height=2)


def test_a_program_with_control_flow_does_not_render():
    with pytest.raises(ValueError, match=r"The runtime does not yet execute control flow \('if'\)"):
        render_dsl(UNARY_PLUS_CHANCE, width=2, height=2)
    with pytest.raises(ValueError, match=r"The runtime does not yet execute control flow \('return'\)"):
        render_dsl("search synth\nnoise().write(o0)\nreturn\nrender(o0)", width=2, height=2)
