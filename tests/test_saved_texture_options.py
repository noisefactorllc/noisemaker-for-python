"""A `let` partial captures both the callee and the arguments it was saved with.

`let a = blendMode(blendTex: c())` reads the `c` bound before it, so a later
`let c = noise(octaves: 5)` leaves the saved texture's producer alone: the inner
call stays `synth/noise` with the octaves `c` had at capture time. The callee is
captured too, which is why `let n = noise` ... `let n = perlin` still preserves
the noise call: the saved partial keeps the `noise` it was saved with, seed
included, rather than following the rebound name.

Compiled with the real catalog from `_meta()['effects']` and the program's own
`seed 7`, so the seeds below are the compiler's draws, not fixtures.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _meta

HEADER = "search synth, mixer\nseed 7\n"
TAIL = "solid().a().write(o0)\nrender(o0)"


def _compile(body):
    return compile_dsl(HEADER + body + "\n" + TAIL, _meta()["effects"])


def _steps(chain):
    out = []
    for step in chain["steps"]:
        out.append(step)
        for inline in step.get("inlineChains") or ():
            out.extend(_steps(inline["chain"]))
    return out


def _blend(program):
    blends = [s for s in program["chains"][0]["steps"] if s.get("effect_id") == "mixer/blendMode"]
    assert len(blends) == 1, [s.get("effect_id") for s in program["chains"][0]["steps"]]
    return blends[0]


def _producer(program):
    """The single effect in the blendTex inline chain, plus the surface it feeds."""
    blend = _blend(program)
    surface = blend["surfaces"]["blendTex"]
    chains = [c for c in blend["inlineChains"] if c["surface"] == surface[1]]
    assert len(chains) == 1, (surface, [c["surface"] for c in blend["inlineChains"]])
    effects = [s for s in chains[0]["chain"]["steps"] if s.get("kind") == "effect"]
    assert len(effects) == 1, [s.get("effect_id") for s in effects]
    return effects[0]


def _opts(step):
    return {name: step["params"][name] for name in ("octaves", "seed") if name in step["params"]}


class SavedTextureOptionsTest(unittest.TestCase):
    def test_redeclared_source_keeps_the_captured_octaves(self):
        program = _compile(
            "let c = noise(octaves: 3)\n"
            "let a = blendMode(blendTex: c())\n"
            "let c = noise(octaves: 5)"
        )
        producer = _producer(program)
        self.assertEqual(producer["effect_id"], "synth/noise")
        self.assertEqual(producer["params"]["octaves"], 3.0)
        self.assertEqual(producer["params"]["seed"], 83.0)

    def test_the_later_declaration_still_draws_its_own_options(self):
        program = compile_dsl(
            HEADER
            + "let c = noise(octaves: 3)\n"
            "let a = blendMode(blendTex: c())\n"
            "let c = noise(octaves: 5)\n"
            "solid().c().a().write(o0)\nrender(o0)",
            _meta()["effects"],
        )
        # The same body as the capture test, drawing the rebound `c` as well:
        # that draw is the later noise, seed included.
        top = [s for s in program["chains"][0]["steps"] if s.get("effect_id") == "synth/noise"]
        self.assertEqual([_opts(s) for s in top], [{"octaves": 5.0, "seed": 22}])
        self.assertEqual(_opts(_producer(program)), {"octaves": 3.0, "seed": 83.0})

    def test_saving_a_partial_after_octaves_five_binds_five(self):
        program = _compile(
            "let c = noise(octaves: 5)\n"
            "let a = blendMode(blendTex: c())\n"
            "let c = noise(octaves: 3)"
        )
        self.assertEqual(_opts(_producer(program)), {"octaves": 5.0, "seed": 83.0})

    def test_saved_producer_is_not_the_later_noise(self):
        captured = _producer(
            _compile(
                "let c = noise(octaves: 3)\n"
                "let a = blendMode(blendTex: c())\n"
                "let c = noise(octaves: 5)"
            )
        )
        rebound = _producer(
            _compile(
                "let c = noise(octaves: 5)\n"
                "let a = blendMode(blendTex: c())\n"
                "let c = noise(octaves: 5)"
            )
        )
        self.assertEqual(_opts(captured), {"octaves": 3.0, "seed": 83.0})
        self.assertEqual(_opts(rebound), {"octaves": 5.0, "seed": 83.0})
        self.assertNotEqual(captured["params"]["octaves"], 5.0)

    def test_a_value_argument_is_bound_at_capture_time(self):
        # `o` is a plain value, not a surface: the saved partial keeps the 3 it
        # read, so the later `let o = 5` cannot reach the saved producer.
        program = _compile(
            "let o = 3\n"
            "let c = noise(octaves: o)\n"
            "let a = blendMode(blendTex: c())\n"
            "let o = 5"
        )
        self.assertEqual(_opts(_producer(program)), {"octaves": 3.0, "seed": 83.0})

    def test_a_part_body_reads_the_rebound_partial_not_the_saved_one(self):
        # A part body declares its own `let z` and resolves `c` at its `use`,
        # so a `use` after the rebinding sees the later partial and its seed.
        program = compile_dsl(
            HEADER
            + "let c = noise(octaves: 3)\n"
            + "let a = blendMode(blendTex: c())\n"
            + "part p { let z = c()\nz().write(o1) }\n"
            + "let c = noise(octaves: 5)\n"
            + "use(p)\n"
            + "render(o0)\n",
            _meta()["effects"],
        )
        producers = [s for s in _steps(program["chains"][0]) if s.get("effect_id") == "synth/noise"]
        self.assertEqual([_opts(s) for s in producers], [{"octaves": 5.0, "seed": 91}])

    def test_part_body_used_before_the_rebinding_keeps_the_earlier_partial(self):
        # The mirror case: the same body read at an earlier `use` keeps the
        # octaves-3 partial and the seed that declaration drew.
        program = compile_dsl(
            HEADER
            + "let c = noise(octaves: 3)\n"
            + "part p { let z = c()\nz().write(o1) }\n"
            + "use(p)\n"
            + "let c = noise(octaves: 5)\n"
            + "render(o0)\n",
            _meta()["effects"],
        )
        producers = [s for s in _steps(program["chains"][0]) if s.get("effect_id") == "synth/noise"]
        self.assertEqual([_opts(s) for s in producers], [{"octaves": 3.0, "seed": 97}])

    def test_rebound_alias_keeps_the_noise_producer(self):
        program = _compile(
            "let n = noise\n"
            "let a = blendMode(blendTex: n())\n"
            "let n = perlin"
        )
        producer = _producer(program)
        self.assertEqual(producer["effect_id"], "synth/noise")
        self.assertNotIn("perlin", [s.get("effect_id") for s in _steps(program["chains"][0])])
        self.assertEqual(producer["params"]["seed"], 61.0)


class SavedTextureWrapTest(unittest.TestCase):
    """`wrap` is a `synth/noise` param, so a saved producer must pin it too."""

    def test_saved_wrap_false_survives_a_later_wrap_true(self):
        program = _compile(
            "let c = noise(octaves: 3, wrap: false)\n"
            "let a = blendMode(blendTex: c())\n"
            "let c = noise(octaves: 5, wrap: true)"
        )
        producer = _producer(program)
        self.assertIs(producer["params"]["wrap"], False)
        self.assertEqual(producer["params"]["octaves"], 3.0)

    def test_a_wrap_value_argument_is_bound_at_capture_time(self):
        program = _compile(
            "let w = false\n"
            "let c = noise(wrap: w)\n"
            "let a = blendMode(blendTex: c())\n"
            "let w = true"
        )
        producer = _producer(program)
        self.assertIs(producer["params"]["wrap"], False)

    def test_the_saved_producer_keeps_octaves_seed_and_wrap_together(self):
        program = _compile(
            "let c = noise(octaves: 3, wrap: false)\n"
            "let a = blendMode(blendTex: c())\n"
            "let c = noise(octaves: 5)"
        )
        producer = _producer(program)
        self.assertEqual(
            (producer["params"]["octaves"], producer["params"]["seed"], producer["params"]["wrap"]),
            (3.0, 83.0, False),
        )


if __name__ == "__main__":
    unittest.main()
