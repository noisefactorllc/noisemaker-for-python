import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import CpuRenderer, _meta, render_dsl

SIZE = 8
TIME = 0.25

PART_TWICE = (
    "search synth, mixer, render\n"
    "part layer {\n"
    '  reactionDiffusion(_id: "rd", zoom: x4).write(o0)\n'
    "}\n"
    'use(layer, _id: "left")\n'
    'use(layer, _id: "right")\n'
    "render(o0)\n"
)

LABELLED_PAIR = (
    "search synth, mixer, render\n"
    'reactionDiffusion(_id: "a", zoom: x4)'
    '.blendMode(blendTex: reactionDiffusion(_id: "b", zoom: x16)).write(o0)\n'
    "render(o0)\n"
)


def _effect_steps(source):
    """Every effect step, including those expanded from an inline argument chain."""
    renderer = CpuRenderer()
    plan = compile_dsl(source, _meta()["effects"])
    steps = []
    for chain in plan["chains"]:
        for step in chain["steps"]:
            if step["kind"] != "effect":
                continue
            keys = renderer.state_keys_of(step, step.get("stepIndex", 0)) or {}
            steps.append((step, sorted(keys.values())))
            for inline in step.get("inlineChains") or ():
                for inner in (inline.get("chain") or {}).get("steps", []):
                    if inner["kind"] != "effect":
                        continue
                    inner_keys = renderer.state_keys_of(inner, inner.get("stepIndex", 0)) or {}
                    steps.append((inner, sorted(inner_keys.values())))
    return steps

PAIRS = [
    # Two reactionDiffusion instances in one chain, each with its own state
    # texture and zoom size.
    [
        "search synth, mixer\nreactionDiffusion(zoom: x4).blendMode(tex: reactionDiffusion(zoom: x16)).write(o0)\nrender(o0)\n",
        "search synth, mixer\nreactionDiffusion(zoom: x16).write(o2)\nreactionDiffusion(zoom: x4).blendMode(tex: read(o2)).write(o0)\nrender(o0)\n",
    ],
    # Two reactionDiffusion instances behind a synth, as chain arguments.
    [
        "search synth, mixer\nnoise(seed: 1).blendMode(tex: reactionDiffusion(zoom: x4)).blendMode(tex: reactionDiffusion(zoom: x16)).write(o0)\nrender(o0)\n",
        "search synth, mixer\nreactionDiffusion(zoom: x4).write(o2)\nreactionDiffusion(zoom: x16).write(o3)\nnoise(seed: 1).blendMode(tex: read(o2)).blendMode(tex: read(o3)).write(o0)\nrender(o0)\n",
    ],
    # Repeated state preserves each explicit or default zoom.
    [
        "search synth, mixer\nreactionDiffusion(zoom: x4).blendMode(tex: reactionDiffusion()).blendMode(tex: reactionDiffusion(zoom: x16)).write(o0)\nrender(o0)\n",
        "search synth, mixer\nreactionDiffusion().write(o2)\nreactionDiffusion(zoom: x16).write(o3)\nreactionDiffusion(zoom: x4).blendMode(tex: read(o2)).blendMode(tex: read(o3)).write(o0)\nrender(o0)\n",
    ],
    # Repeated stateful filters keep independent ping-pong state.
    [
        "search synth, filter\nnoise(seed: 1).watercolor().watercolor().write(o0)\nrender(o0)\n",
        "search synth, filter\nnoise(seed: 1).watercolor().write(o1)\nread(o1).watercolor().write(o0)\nrender(o0)\n",
    ],
    # Different stateful effects in one chain size from their own zoom: the
    # reactionDiffusion state keeps the chain-scoped size, the cellularAutomata
    # instance gets its own.
    [
        "search synth, mixer\nreactionDiffusion(zoom: x4).blendMode(tex: cellularAutomata(zoom: x16)).write(o0)\nrender(o0)\n",
        "search synth, mixer\ncellularAutomata(zoom: x16).write(o2)\nreactionDiffusion(zoom: x4).blendMode(tex: read(o2)).write(o0)\nrender(o0)\n",
    ],
    [
        "search synth, mixer\nnoise(seed: 1).blendMode(tex: reactionDiffusion(zoom: x4)).blendMode(tex: cellularAutomata(zoom: x16)).write(o0)\nrender(o0)\n",
        "search synth, mixer\ncellularAutomata(zoom: x16).write(o2)\nreactionDiffusion(zoom: x4).write(o3)\nnoise(seed: 1).blendMode(tex: read(o3)).blendMode(tex: read(o2)).write(o0)\nrender(o0)\n",
    ],
]

LOOP_CHAINS = [
    # Adjacent loop regions share the chain-scoped accumulator, whose content
    # equals the region input there, so each region passes the image through.
    (
        "search synth, render\nperlin(seed: 1).loopBegin().loopEnd().write(o0)\nrender(o0)\n",
        "search synth, render\nperlin(seed: 1).loopBegin().loopEnd().loopBegin().loopEnd().write(o0)\nrender(o0)\n",
    ),
]


def render_bytes(source):
    return render_dsl(source, width=SIZE, height=SIZE, seed=1, time=TIME).to_rgba8()


def test_repeated_stateful_instances_render_as_their_flattened_per_instance_programs():
    for inline, flat in PAIRS:
        assert render_bytes(inline) == render_bytes(flat), inline


def test_two_loop_regions_in_one_chain_share_the_chain_scoped_accumulator():
    for single, pair in LOOP_CHAINS:
        assert render_bytes(pair) == render_bytes(single), pair
    # A step between the two regions makes the shared feedback observable: the
    # second region reads the first region's accumulator, which still holds the
    # pre-invert image, so the chain is not the flattened fresh-per-region form.
    shared = (
        "search synth, filter, render\n"
        "perlin(seed: 1).loopBegin(alpha: 100).loopEnd().invert().loopBegin(alpha: 100).loopEnd().write(o0)\n"
        "render(o0)\n"
    )
    fresh = (
        "search synth, filter, render\n"
        "perlin(seed: 1).loopBegin(alpha: 100).loopEnd().write(o1)\n"
        "read(o1).invert().loopBegin(alpha: 100).loopEnd().write(o0)\n"
        "render(o0)\n"
    )
    assert render_bytes(shared) != render_bytes(fresh), shared


def test_repeated_mesh_renderers_keep_the_loader_mesh_and_work_with_the_loader_in_another_chain():
    repeated = "search render\nmeshLoader().meshRender().meshRender().write(o0)\nrender(o0)\n"
    flattened = "search render\nmeshLoader().meshRender().write(o1)\nread(o1).meshRender().write(o0)\nrender(o0)\n"
    assert render_bytes(repeated) == render_bytes(flattened), repeated
    assert (
        len(
            render_bytes(
                "search render\nmeshLoader().write(o0)\nread(o0).meshRender().meshRender().write(o1)\nrender(o1)\n"
            )
        )
        == SIZE * SIZE * 4
    )


class StatefulInstanceCompileTest(unittest.TestCase):
    """Compile-only separation checks: no render, so these stay fast."""

    def test_a_part_used_twice_scopes_each_instance_state_key(self):
        keys = [tuple(keys) for _step, keys in _effect_steps(PART_TWICE) if keys]
        self.assertEqual(len(keys), 2, keys)
        self.assertNotEqual(keys[0], keys[1])
        self.assertEqual([len(k) for k in keys], [1, 1])

    def test_two_labelled_instances_in_one_chain_keep_separate_state_keys(self):
        steps = _effect_steps(LABELLED_PAIR)
        labelled = [(s, k) for s, k in steps if s.get("element_id") in ("a", "b")]
        self.assertEqual([s["element_id"] for s, _k in labelled], ["a", "b"])
        keys = [tuple(k) for _s, k in labelled]
        self.assertEqual(keys[0], ("id_a@synth.reactionDiffusion_global_rd_state",))
        self.assertEqual(keys[1], ("id_b@synth.reactionDiffusion_global_rd_state",))
        self.assertNotEqual(keys[0], keys[1])

    def test_an_unnamed_inline_instance_keeps_its_own_node_index(self):
        # A labelled outer instance and an unnamed inline argument scope by
        # different rules, so the two keys never coincide.
        steps = _effect_steps(
            "search synth, mixer\n"
            'reactionDiffusion(_id: "a", zoom: x4).blendMode(blendTex: reactionDiffusion(zoom: x16)).write(o0)\n'
            "render(o0)\n"
        )
        self.assertEqual(
            [(s.get("element_id"), sorted(k)) for s, k in steps if s["effect_id"].endswith("reactionDiffusion")],
            [
                ("a", ["id_a@synth.reactionDiffusion_global_rd_state"]),
                (None, ["node_1_global_rd_state"]),
            ],
        )

    def test_two_unnamed_instances_in_one_chain_do_not_share_a_key(self):
        keys = [
            sorted(k)
            for s, k in _effect_steps(
                "search synth, mixer\n"
                "reactionDiffusion(zoom: x4).blendMode(blendTex: reactionDiffusion(zoom: x16)).write(o0)\n"
                "render(o0)\n"
            )
            if s["effect_id"].endswith("reactionDiffusion")
        ]
        self.assertEqual(keys, [["node_0_global_rd_state"], ["node_1_global_rd_state"]])

    def test_repeated_stateful_filters_in_one_chain_keep_independent_state(self):
        # Ping-pong state keys are per occurrence, not per effect.
        keys = [sorted(k) for s, k in _effect_steps(
            "search synth, filter\nnoise(seed: 1).watercolor().watercolor().write(o0)\nrender(o0)\n"
        ) if k]
        self.assertEqual(keys, [["node_1_global_wc_state"], ["node_2_global_wc_state"]])


def main():
    """Runs the render checks by name, then every unittest case in the module.

    The render checks are plain assert functions, so a bare ``unittest.main()``
    would report OK while never running them.
    """
    test_repeated_stateful_instances_render_as_their_flattened_per_instance_programs()
    test_two_loop_regions_in_one_chain_share_the_chain_scoped_accumulator()
    test_repeated_mesh_renderers_keep_the_loader_mesh_and_work_with_the_loader_in_another_chain()
    unittest.main(argv=[sys.argv[0]], verbosity=1)


if __name__ == "__main__":
    main()
