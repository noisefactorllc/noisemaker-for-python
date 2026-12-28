"""Named intermediate surfaces stay isolated from each other and from o0..o7.

Real compile_dsl (noisemaker_cpu.dsl.compiler) against the real catalog and
real render_dsl execution. A `write(oN)` names an intermediate surface; a later
chain's `read(oN)` must resolve exactly that surface, distinct names must not
share storage, and a surface written but never read must not disturb the
passes that produce the rendered output.

Note on spelling: this engine's tokenizer accepts `^o\\d+$` as a surface token
and the parser narrows it to o0..o7, so the DSL's named surfaces are `o0`..`o7`
(the same eight names output passes use). `write(tex0)` is not a surface
reference here; test_non_surface_names_are_rejected pins that boundary.
"""

from __future__ import annotations

import unittest

import numpy as np

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import render_dsl

HEADER = "search synth, filter, mixer\n"

RED = "solid(color: #ff0000)"
GREEN = "solid(color: #00ff00)"
BLUE = "solid(color: #0000ff)"

NAMED_PAIR = HEADER + f"{RED}.write(o1)\n{GREEN}.write(o2)\n" + "read(o2).write(o0)\nrender(o0)\n"

UNUSED_NAMED = (
    HEADER
    + f"{BLUE}.write(o7)\n{RED}.write(o1)\n{GREEN}.write(o0)\nrender(o0)\n"
)

ACTIVE_ONLY = HEADER + f"{RED}.write(o1)\n{GREEN}.write(o0)\nrender(o0)\n"

# Seeded live output so an extra unused chain cannot perturb it via seed draws.
ACTIVE_SEEDED = HEADER + "noise(seed: 3, scaleX: 8).write(o1)\n" + f"{RED}.write(o0)\nrender(o0)\n"

UNUSED_STATEFUL = (
    HEADER
    + "navierStokes(iterationCount: 3).write(o5)\n"
    + "noise(seed: 3, scaleX: 8).write(o1)\n"
    + f"{RED}.write(o0)\nrender(o0)\n"
)


def _effects():
    return renderer._meta()["effects"]


def _bytes(source, size=4):
    return render_dsl(source, width=size, height=size, seed=1).to_rgba8()


def _rgba(source, size=4):
    return np.frombuffer(_bytes(source, size), dtype=np.uint8)


def _steps(plan, kind):
    return [step for chain in plan["chains"] for step in chain["steps"] if step["kind"] == kind]


class NamedSurfaceIsolationTest(unittest.TestCase):
    def test_distinct_named_surfaces_do_not_share_storage(self):
        one = _rgba(HEADER + f"{RED}.write(o1)\nrender(o1)\n")
        two = _rgba(HEADER + f"{GREEN}.write(o2)\nrender(o2)\n")
        self.assertEqual(one.shape, two.shape)
        self.assertFalse(np.array_equal(one, two))
        self.assertEqual([255, 0, 0, 255], one[:4].tolist())
        self.assertEqual([0, 255, 0, 255], two[:4].tolist())

    def test_cross_chain_read_resolves_the_written_surface(self):
        # o1 written red, o2 written green; the consumer chain reads o2 only.
        self.assertEqual([0, 255, 0, 255], _rgba(NAMED_PAIR)[:4].tolist())
        flipped = HEADER + f"{RED}.write(o1)\n{GREEN}.write(o2)\nread(o1).write(o0)\nrender(o0)\n"
        self.assertEqual([255, 0, 0, 255], _rgba(flipped)[:4].tolist())

    def test_named_surface_is_isolated_from_the_output_pass(self):
        # o4 holds blue while o0 is produced by the same chain that is rendered.
        source = HEADER + f"{BLUE}.write(o4)\n{GREEN}.write(o0)\nrender(o0)\n"
        self.assertEqual([0, 255, 0, 255], _rgba(source)[:4].tolist())
        # Writing the same producer to a named surface and to o0 keeps both equal.
        mirrored = HEADER + f"{RED}.write(o4)\nread(o4).write(o0)\nrender(o0)\n"
        self.assertEqual([255, 0, 0, 255], _rgba(mirrored)[:4].tolist())

    def test_compiled_read_and_write_steps_keep_their_own_names(self):
        plan = compile_dsl(NAMED_PAIR, _effects())
        self.assertEqual("o0", plan["render_surface"])
        self.assertEqual(["o1", "o2", "o0"], [s["surface"] for s in _steps(plan, "write")])
        self.assertEqual(["o2"], [s["surface"] for s in _steps(plan, "read")])
        # Each chain's read records the name it was written with, unchanged.
        reads = [s for chain in plan["chains"] for s in chain["steps"] if s["kind"] == "read"]
        self.assertEqual([{"surface": "o2"}], [{k: s[k] for k in ("surface",)} for s in reads])

    def test_unused_written_surface_leaves_the_output_untouched(self):
        active = _bytes(ACTIVE_ONLY)
        with_unused = _bytes(UNUSED_NAMED)
        self.assertEqual(len(active), len(with_unused))
        self.assertEqual(active, with_unused)
        self.assertEqual([0, 255, 0, 255], list(with_unused[:4]))

    def test_unused_surface_written_last_does_not_shadow_the_output(self):
        # A trailing unused write must not become the rendered surface.
        source = HEADER + f"{GREEN}.write(o0)\n{BLUE}.write(o6)\nrender(o0)\n"
        self.assertEqual([0, 255, 0, 255], _rgba(source)[:4].tolist())
        plan = compile_dsl(source, _effects())
        self.assertEqual("o0", plan["render_surface"])

    def test_non_surface_names_are_rejected(self):
        for name in ("tex0", "tex1", "s0"):
            with self.assertRaises(DslError) as raised:
                compile_dsl(HEADER + f"{RED}.write({name})\nrender(o0)\n", _effects())
            self.assertIn("surface", str(raised.exception).lower())

    def test_out_of_range_surface_is_rejected(self):
        for name in ("o8", "o9", "o10"):
            with self.assertRaises(DslError) as raised:
                compile_dsl(HEADER + f"{RED}.write({name})\nrender(o0)\n", _effects())
            self.assertIn("o0 through o7", str(raised.exception))

    def test_every_surface_name_holds_its_own_image(self):
        images = {}
        for index in range(8):
            body = f"noise(seed: {index + 1}, scaleX: {4 * (index + 1)})"
            images[index] = _rgba(
                HEADER + f"{body}.write(o{index})\nrender(o{index})\n", size=8
            )
        self.assertEqual(len({v.tobytes() for v in images.values()}), 8)

    def test_effect_parameter_read_resolves_the_named_surface(self):
        # The same o1 image feeds a sampler parameter instead of a chain start.
        plain = _rgba(HEADER + "noise(seed: 5, scaleX: 8).write(o0)\nrender(o0)\n", size=8)
        alone = _rgba(
            HEADER + f"{RED}.write(o1)\nrender(o1)\n", size=8
        )
        self.assertEqual([255, 0, 0, 255], alone[:4].tolist())
        blended = render_dsl(
            HEADER
            + f"{RED}.write(o1)\nnoise(seed: 5, scaleX: 8)"
            ".blendMode(blendTex: o1).write(o0)\nrender(o0)\n",
            width=8,
            height=8,
            seed=1,
        ).to_rgba8()
        self.assertEqual(len(blended), len(plain))
        self.assertNotEqual(bytes(plain), bytes(blended))

    def test_write_snapshots_the_current_image(self):
        # Mutating the chain after write(oN) must not retroactively edit oN.
        body = "noise(seed: 4, scaleX: 8)"
        reference = _rgba(HEADER + f"{body}.write(o1)\nread(o1).write(o0)\nrender(o0)\n", 8)
        for suffix in (".invert()", ".blur()"):
            mutated = _rgba(
                HEADER + f"{body}.write(o1){suffix}.write(o0)\nread(o1).write(o0)\nrender(o0)\n",
                8,
            )
            self.assertEqual(reference.tobytes(), mutated.tobytes())

    def test_rewriting_a_name_keeps_the_last_image_only(self):
        plan = compile_dsl(
            HEADER + f"{RED}.write(o1)\n{GREEN}.write(o1)\nread(o1).write(o0)\nrender(o0)\n",
            _effects(),
        )
        self.assertEqual(
            ["o1", "o1", "o0"], [s["surface"] for s in _steps(plan, "write")]
        )
        # Last write wins, and the earlier producer does not leak through.
        self.assertEqual([0, 255, 0, 255], _rgba(
            HEADER + f"{RED}.write(o1)\n{GREEN}.write(o1)\nread(o1).write(o0)\nrender(o0)\n"
        )[:4].tolist())

    def test_surfaces_do_not_leak_between_render_calls(self):
        # o1 is written in one program; a later program must not see it.
        _bytes(HEADER + f"{RED}.write(o1)\nrender(o1)\n")
        with self.assertRaises(ValueError) as raised:
            _bytes(HEADER + f"{GREEN}.write(o0)\nread(o1).write(o0)\nrender(o0)\n")
        self.assertIn("Surface o1 has not been written", str(raised.exception))

    def test_unused_stateful_chain_does_not_disturb_the_output(self):
        active = _bytes(ACTIVE_SEEDED)
        self.assertEqual(active, _bytes(UNUSED_STATEFUL))
        self.assertEqual([255, 0, 0, 255], list(active[:4]))


if __name__ == "__main__":
    unittest.main()
