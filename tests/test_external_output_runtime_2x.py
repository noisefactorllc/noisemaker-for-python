"""External-texture/output runtime surface edge cases (Python 2.x port).

Resolver contract, as implemented by
``noisemaker_cpu/renderer.py:_resolve_external_texture``: mediaTextureId,
<stateKey>_<externalTexture>, <externalTexture>_step_<stepIndex>, then the bare
<externalTexture>. A binding counts only when its value is not None, a stepIndex
of 0 is still positional, and a bool stepIndex never takes part in an index
lookup. The output runtime raises for an unwritten render target.

Note on the bool case: the positional key is built with an f-string and
``f"{True}"`` is ``"True"`` (not ``"1"``), so a bool stepIndex can only ever
address a ``_step_True`` / ``_step_False`` key. The exclusion test therefore
seeds exactly that key: without the ``not isinstance(step_index, bool)`` guard
the resolver returns it, with the guard it falls through to the bare texture.
Seeding ``_step_1`` instead would pass either way and prove nothing.

Run: PYTHONPATH=src python3 -m unittest tests.test_external_output_runtime_2x -v
"""

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.renderer import CpuRenderer, _meta, _resolve_external_texture, _run_effect_step, render_dsl
from noisemaker_cpu.surface import Surface

EXT = "imageTex"

SOURCE = (
    "search synth\n"
    "noise().write(o1)\n"
    'media(_id: "photo", imageSize: vec2(1, 1)).write(o0)\n'
    "render(o0)"
)


def _solid(r: int, g: int, b: int, a: int = 255) -> Surface:
    return Surface.from_rgba8(1, 1, bytes((r, g, b, a)))


def _rgba8(surface: Surface) -> list[int]:
    return list(surface.to_rgba8())


class ExternalTextureNoneFallthroughTests(unittest.TestCase):
    def test_none_step_falls_through_to_bare(self):
        self.assertEqual(_resolve_external_texture(None, EXT, {EXT: "bare"}), "bare")

    def test_step_without_step_index_falls_through_to_bare(self):
        self.assertEqual(_resolve_external_texture({}, EXT, {EXT: "bare"}), "bare")

    def test_step_index_zero_is_positional(self):
        # 0 is falsy but still a valid index; `if step_index:` would lose it.
        self.assertEqual(
            _resolve_external_texture({"stepIndex": 0}, EXT, {f"{EXT}_step_0": "p0"}),
            "p0",
        )
        # An absent stepIndex must not shadow the compiled alias spelling either.
        self.assertEqual(
            _resolve_external_texture({"step_index": 0}, EXT, {f"{EXT}_step_0": "p0"}),
            "p0",
        )

    def test_bool_step_index_is_excluded(self):
        # True == 1 in Python, so the bool guard -- not the key format -- is what
        # keeps a bool out. Seed the key the value itself formats to: an
        # int-permissive resolver returns "cast", this one returns "bare".
        self.assertEqual(
            _resolve_external_texture(
                {"stepIndex": True}, EXT, {f"{EXT}_step_{True}": "cast", EXT: "bare"}
            ),
            "bare",
        )
        self.assertEqual(
            _resolve_external_texture(
                {"stepIndex": False}, EXT, {f"{EXT}_step_{False}": "cast", EXT: "bare"}
            ),
            "bare",
        )
        # A bool also never reaches the numeric key whose value it equals.
        self.assertIsNone(
            _resolve_external_texture({"stepIndex": False}, EXT, {f"{EXT}_step_0": "p0"})
        )

    def test_non_int_step_index_is_excluded(self):
        textures = {f"{EXT}_step_2": "two", EXT: "bare"}
        for index in (2.0, "2", None):
            self.assertEqual(
                _resolve_external_texture({"stepIndex": index}, EXT, textures), "bare"
            )

    def test_none_valued_bindings_fall_through(self):
        textures = {"m": None, "k_" + EXT: None, f"{EXT}_step_0": "p0"}
        # Unbound mediaTextureId and stateKey values skip to the positional key.
        self.assertEqual(
            _resolve_external_texture(
                {"mediaTextureId": "m", "stateKey": "k", "stepIndex": 0}, EXT, textures
            ),
            "p0",
        )
        # An empty stateKey still falls back to the compiled state_key spelling.
        self.assertEqual(
            _resolve_external_texture(
                {"stateKey": "", "state_key": "k"}, EXT, {"k_" + EXT: "sk"}
            ),
            "sk",
        )

    def test_unbound_everything_returns_none(self):
        textures = {"m": None, "k_" + EXT: None, f"{EXT}_step_0": None, EXT: None}
        self.assertIsNone(
            _resolve_external_texture(
                {"mediaTextureId": "m", "stateKey": "k", "stepIndex": 0}, EXT, textures
            )
        )
        self.assertIsNone(_resolve_external_texture({"stateKey": "k"}, EXT, None))


class StepBindingTests(unittest.TestCase):
    """The resolver drives a live ``synth/media`` step, not just a unit call."""

    def _step(self):
        plan = compile_dsl(SOURCE, _meta()["effects"])
        step = dict(plan["chains"][1]["steps"][0])
        # Bind by index alone so the positional key is the only candidate.
        step["mediaTextureId"] = None
        step["state_key"] = None
        step.pop("stateKey", None)
        return step

    def test_step_index_zero_binds_positional_texture(self):
        step = self._step()
        step["stepIndex"] = 0
        out = _run_effect_step(step, None, {}, {f"{EXT}_step_0": _solid(9, 9, 9)}, 1, 1, 1, 0.0)
        self.assertEqual(_rgba8(out), [9, 9, 9, 255])

    def test_bool_step_index_is_not_positional_and_falls_to_bare(self):
        step = self._step()
        step["stepIndex"] = False
        textures = {f"{EXT}_step_0": _solid(9, 9, 9), EXT: _solid(1, 2, 3)}
        out = _run_effect_step(step, None, {}, textures, 1, 1, 1, 0.0)
        self.assertEqual(_rgba8(out), [1, 2, 3, 255])

    def test_bool_step_index_alone_leaves_the_texture_unbound(self):
        # A bool index looks up `_step_False`, never `_step_0`, so a texture
        # bound only at index 0 stays invisible and the effect raises.
        step = self._step()
        step["stepIndex"] = False
        with self.assertRaises(ValueError) as caught:
            _run_effect_step(step, None, {}, {f"{EXT}_step_0": _solid(9, 9, 9)}, 1, 1, 1, 0.0)
        self.assertIn("requires external texture", str(caught.exception))

    def test_unbound_media_id_falls_through_to_state_key(self):
        plan = compile_dsl(SOURCE, _meta()["effects"])
        step = dict(plan["chains"][1]["steps"][0])
        step["mediaTextureId"] = "unbound_slot"
        out = _run_effect_step(
            step,
            None,
            {},
            {"id_photo@synth.media_imageTex": _solid(3, 4, 5)},
            1,
            1,
            1,
            0.0,
        )
        self.assertEqual(_rgba8(out), [3, 4, 5, 255])

    def test_step_index_none_falls_through_to_bare(self):
        step = self._step()
        step["stepIndex"] = None
        textures = {f"{EXT}_step_0": _solid(9, 9, 9), EXT: _solid(6, 7, 8)}
        out = _run_effect_step(step, None, {}, textures, 1, 1, 1, 0.0)
        self.assertEqual(_rgba8(out), [6, 7, 8, 255])


class _RecordingSink:
    def __init__(self):
        self.events = []

    def configure(self, descriptor):
        self.events.append("configure")

    def submit(self, frame, timestamp):
        self.events.append("submit")

    def close(self, options=None):
        self.events.append("close")


class MissingRenderTargetTests(unittest.TestCase):
    def test_render_of_unwritten_surface_raises(self):
        with self.assertRaises(ValueError) as caught:
            render_dsl(
                "search synth\nnoise().write(o0)\nrender(o1)", width=2, height=2
            )
        self.assertEqual(str(caught.exception), "Surface o1 has not been written")

    def test_other_written_surfaces_do_not_satisfy_the_target(self):
        # o0 and o2 are written, but only the plan's render target is returned.
        with self.assertRaises(ValueError) as caught:
            render_dsl(
                "search synth\nnoise().write(o0)\nnoise().write(o2)\nrender(o1)",
                width=2,
                height=2,
            )
        self.assertEqual(str(caught.exception), "Surface o1 has not been written")

    def test_implicit_target_is_the_last_written_surface(self):
        # With no render(oN), the compiler targets the last write (o3 here).
        self.assertEqual(render_dsl("search synth\nnoise().write(o3)", width=2, height=2).width, 2)

    def test_cpu_renderer_does_not_submit_and_keeps_sink_open(self):
        renderer = CpuRenderer()
        sink = _RecordingSink()
        renderer.add_sink(sink)
        with self.assertRaises(ValueError) as caught:
            renderer.render("search filter\nread(o4).invert().write(o0)\nrender(o0)", width=1, height=1)
        self.assertEqual(str(caught.exception), "Surface o4 has not been written")
        # The failed render must not submit, and the sink stays usable.
        self.assertEqual(sink.events, ["configure"])
        self.assertEqual(
            dict(renderer.sink_manager.stats[sink]),
            {"accepted": 0, "dropped": 0, "failed": 0},
        )
        renderer.dispose()
        self.assertEqual(sink.events, ["configure", "close"])


if __name__ == "__main__":
    unittest.main()
