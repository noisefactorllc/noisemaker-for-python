"""Unit tests for declaration-time let-cycle rejection (no oracle).

Mirrors noisemaker-cpu test/dsl-let-cycles.test.js: partial and call lets
refuse direct and indirect cycles at declaration time with S001, while
non-cyclic partial lets, shadowed rebindings, overridden kwargs, and array
literals stay accepted.
"""

import pytest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta


def _effects():
    return _meta()["effects"]


def _wrap(body):
    return f"search synth, filter, mixer\n{body}\nnoise().write(o0)\nrender(o0)\n"


CYCLIC_CASES = [
    ("let a = pick(noise(scaleX: a), solid())", "a -> a"),
    ("let a = pick(noise(scaleX: a).tint(), solid())", "a -> a"),
    ("let a = pick(solid(), noise(scaleX: a))", "a -> a"),
    ("let a = 3\nlet a = pick(noise(scaleX: a), solid())", "a -> a"),
    ("let a = #ff0000\nlet a = pick(noise(scaleX: a), solid())", "a -> a"),
    ("let a = noise(scaleX: a)", "a -> a"),
    ("let a = 3\nlet a = noise(scaleX: a)", "a -> a"),
    ("let a = noise(scaleX: 2)\nlet a = a(scaleY: a)", "a -> a"),
    ("let a = pick(noise().tint(color: vec3(a, 1, 1)), solid())", "a -> a"),
    ("let a = pick(noise(scaleX: osc(min: a)), solid())", "a -> a"),
    ("let a = pick(noise(scaleX: midi(1, min: a)), solid())", "a -> a"),
    ("let a = pick(noise(scaleX: audio(a, band: 0)), solid())", "a -> a"),
    ("let a = pick(noise(scaleX: pick(a, 2)), solid())", "a -> a"),
    ("let x = noise\nlet a = pick(x(scaleX: a), solid())", "a -> a"),
    ("let b = noise(scaleX: a)\nlet a = pick(b, solid())", "a -> b -> a"),
    ("let b = noise(scaleX: a)\nlet a = pick(solid().blendMode(tex: b), solid())", "a -> b -> a"),
    ("let b = osc(min: a)\nlet a = pick(noise(scaleX: b), solid())", "a -> b -> a"),
    ("let b = vec3(a, 1, 1)\nlet a = pick(noise().tint(color: b), solid())", "a -> b -> a"),
    ("let b = noise(scaleX: a)\nlet c = b(scaleY: 2)\nlet a = pick(c, solid())", "a -> c -> a"),
    ("let b = noise(scaleX: a)\nlet c = b\nlet a = pick(c, solid())", "a -> c -> a"),
    ("let b = noise(scaleX: a)\nlet c = noise(scaleX: b)\nlet a = pick(c, solid())", "a -> c -> a"),
    (
        "let a = pick(noise(scaleX: b), solid())\n"
        "let b = noise(scaleX: c)\n"
        "let c = noise(scaleX: a)",
        "c -> a -> b -> c",
    ),
    ("noise().write(o0)\nlet a = pick(noise(scaleX: a), solid())", "a -> a"),
]

ACCEPTED_CASES = [
    "let a = pick(noise(scaleX: 3), solid())",
    "let a = pick(noise(scaleX: 3).tint(), solid())",
    "let a = pick(noise(scaleX: a, scaleX: 3), solid())",
    "let a = pick(noise().tint(color: [a, 1, 1]), solid())",
    "let b = blendMode(tex: noise(scaleX: a))\nlet a = pick(solid().b(), solid())",
    "let a = noise(scaleX: 2)\nlet a = a(scaleY: 4)",
    "let a = 1\nlet b = noise(scaleX: a)\nlet a = pick(b, solid())",
    "let a = #ff0000\nlet b = noise(scaleX: a)\nlet c = b(scaleY: 2)\nlet a = pick(c, solid())",
    "let b = noise(scaleX: a)\nlet c = b(scaleX: 3)\nlet a = pick(c, solid())",
    "let b = noise(scaleX: a)\nlet a = 1\nlet c = b\nlet a = pick(c, solid())",
    "let a = pick(noise().subchain() { .tint(amount: a) }, solid())",
]


@pytest.mark.parametrize("body,cycle", CYCLIC_CASES, ids=[cycle for _, cycle in CYCLIC_CASES])
def test_partial_and_call_lets_refuse_declaration_time_self_references_and_indirect_cycles(body, cycle):
    with pytest.raises(DslError) as excinfo:
        compile_dsl(_wrap(body), _effects())
    assert excinfo.value.code == "S001"
    assert f"Automation cycle detected: {cycle}" in str(excinfo.value)


@pytest.mark.parametrize("body", ACCEPTED_CASES)
def test_non_cyclic_partial_lets_shadowed_rebindings_overridden_kwargs_and_array_literals_stay_accepted(body):
    assert compile_dsl(_wrap(body), _effects()) is not None
