"""A value let that shares an effect name leaves that call alone — port of
noisemaker-for-cpu test/dsl-let-call-shadow.test.js (GAP-108).

Upstream resolveCall leaves a call unchanged when the name's symbol holds a
value: `let noise = 5` leaves the noise effect callable, and the binding is
substituted only in value positions. A callable partial or alias of the same
name keeps the merge and rename behaviour. A binding name that answers no
effect still refuses the call. The pinned-reference-compiler leg needs a JS
runtime and stays in noisemaker-for-cpu's own suite.
"""

import pytest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

REGISTRY = _meta()["effects"]

SHADOW_EFFECT = "search synth, filter\nlet noise = 5\nnoise(scaleX: noise).write(o0)\nrender(o0)"
SHADOW_FILTER = "search synth, filter\nlet invert = 2\nnoise(scaleX: invert).invert().write(o0)\nrender(o0)"
UNRESOLVED = "search synth\nlet nope = 5\nnope(scaleX: 1).write(o0)\nrender(o0)"


def test_value_let_sharing_an_effect_name_leaves_that_effect_callable():
    program = compile_dsl(SHADOW_EFFECT, REGISTRY)
    noise, written = program["chains"][0]["steps"]
    assert noise["kind"] == "effect"
    assert noise["effect_id"] == "synth/noise"
    assert noise["params"]["scaleX"] == 5
    assert written["kind"] == "write"


def test_value_let_sharing_a_filter_name_leaves_that_filter_callable_in_a_chain():
    program = compile_dsl(SHADOW_FILTER, REGISTRY)
    steps = program["chains"][0]["steps"]
    noise, invert = steps[0], steps[1]
    assert noise["effect_id"] == "synth/noise"
    assert noise["params"]["scaleX"] == 2
    assert invert["kind"] == "effect"
    assert invert["effect_id"] == "filter/invert"


def test_value_let_binding_sharing_an_effect_name_is_still_substituted_in_value_positions():
    program = compile_dsl(
        "search synth\nlet scale = 7\nnoise(scaleX: scale, scaleY: scale).write(o0)\nrender(o0)",
        REGISTRY,
    )
    step = program["chains"][0]["steps"][0]
    assert step["params"]["scaleX"] == 7
    assert step["params"]["scaleY"] == 7


def test_partial_let_of_a_shadowed_effect_name_stays_callable():
    program = compile_dsl(
        "search synth\nlet noise = 5\nlet partial = noise(scaleX: 3)\npartial(scaleY: 9).write(o0)\nrender(o0)",
        REGISTRY,
    )
    step = program["chains"][0]["steps"][0]
    assert step["effect_id"] == "synth/noise"
    assert step["params"]["scaleX"] == 3
    assert step["params"]["scaleY"] == 9


def test_alias_let_stays_callable():
    program = compile_dsl(
        "search synth\nlet alias = noise\nalias(scaleX: 4).write(o0)\nrender(o0)",
        REGISTRY,
    )
    step = program["chains"][0]["steps"][0]
    assert step["effect_id"] == "synth/noise"
    assert step["params"]["scaleX"] == 4


def test_value_let_that_names_no_resolvable_effect_still_refuses_the_call():
    with pytest.raises(DslError, match='Binding "nope" is not callable'):
        compile_dsl(UNRESOLVED, REGISTRY)


def test_value_let_sharing_an_effect_name_leaves_a_namespace_qualified_call_callable():
    program = compile_dsl(
        "search synth\nlet noise = 5\nfrom(synth, noise(scaleX: noise)).write(o0)\nrender(o0)",
        REGISTRY,
    )
    step = program["chains"][0]["steps"][0]
    assert step["effect_id"] == "synth/noise"
    assert step["params"]["scaleX"] == 5
