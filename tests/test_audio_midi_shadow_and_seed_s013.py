"""`audio()`/`midi()` keyword args are not `let`-name lookups; S013 in `_seed:`.

Facts pinned against this checkout (src/noisemaker_cpu/dsl/compiler.py):

1. `band:` / `mode:` are call keywords of the unsupported `audio()` / `midi()`
   inputs, not value positions. A `let` binding with the same name (`low`,
   `high`, `velocity`, `noteChange`) is therefore never read for that keyword:
   the whole call resolves to the unsupported-input marker and is dropped from
   the step's params. Each test also proves the binding itself is live by
   reading the same name at a real value position, so a compiler that started
   resolving `band: low` through the binding (3.0, or S001 for a string, or an
   inline surface for a partial) would change the asserted plan.

2. `_seed:` is 2.x step metadata, so a random generator call there is S013
   (`randInt(1, 5)`, `pick(1, 2, 3)`); a literal still compiles.

Stdlib unittest only.
"""

import contextlib
import io
import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

BINDINGS = "let low = 3\nlet high = 0\nlet velocity = 0\nlet noteChange = 4\n"


def _noise(body, bindings=BINDINGS):
    warnings = io.StringIO()
    with contextlib.redirect_stderr(warnings):
        program = compile_dsl(f"search synth\n{bindings}{body}\nrender(o0)\n", EFFECTS)
    steps = [s for s in program["chains"][0]["steps"] if s.get("effect_id") == "synth/noise"]
    return steps[0], warnings.getvalue()


class AudioBandIsAKeywordTests(unittest.TestCase):
    def test_band_name_does_not_supply_scale(self):
        # The binding is live: at a value position `low` is 3.
        step, _ = _noise("noise(scaleY: low).write(o0)")
        self.assertEqual(step["params"]["scaleY"], 3.0)
        # Under `band:` the same name is a keyword value, so no param is bound
        # and no surface appears: the audio() call is dropped with one warning.
        for name in ("low", "high"):
            with self.subTest(name=name):
                step, warnings = _noise(f"noise(scaleY: low, scaleX: audio(band: {name})).write(o0)")
                self.assertNotIn("scaleX", step["params"])
                self.assertEqual(step["params"]["scaleY"], 3.0)
                self.assertEqual(step["surfaces"], {})
                self.assertEqual(warnings.count("audio() is unsupported"), 1)

    def test_bound_band_plans_like_a_literal_band(self):
        bound, _ = _noise("noise(scaleX: audio(band: low)).write(o0)")
        literal, _ = _noise("noise(scaleX: audio(band: 99)).write(o0)")
        self.assertEqual(bound["params"], literal["params"])
        self.assertEqual(bound["surfaces"], literal["surfaces"])

    def test_string_and_partial_bindings_are_inert_as_band(self):
        # A string binding is S001 at a numeric param...
        with self.assertRaises(DslError) as raised:
            compile_dsl(
                'search synth\nlet low = "abc"\nnoise(scaleX: low).write(o0)\nrender(o0)\n',
                EFFECTS,
            )
        self.assertEqual(getattr(raised.exception, "code", None), "S001")
        # ...but inert under `band:`.
        step, warnings = _noise(
            "noise(scaleX: audio(band: low)).write(o0)", bindings='let low = "abc"\n'
        )
        self.assertNotIn("scaleX", step["params"])
        self.assertEqual(warnings.count("audio() is unsupported"), 1)
        # A partial binding expands to an inline surface at a value position...
        expanded, _ = _noise("noise(scaleX: low).write(o0)", bindings="let low = noise()\n")
        self.assertEqual(expanded["params"]["scaleX"]["kind"], "surface")
        # ...but binds nothing under `band:`.
        step, warnings = _noise(
            "noise(scaleX: audio(band: low)).write(o0)", bindings="let low = noise()\n"
        )
        self.assertNotIn("scaleX", step["params"])
        self.assertEqual(step["surfaces"], {})
        self.assertEqual(warnings.count("audio() is unsupported"), 1)

    def test_band_name_is_not_read_out_of_order(self):
        bindings = ""
        step, warnings = _noise("noise(scaleX: audio(band: low)).write(o0)\nlet low = 3", bindings)
        self.assertNotIn("scaleX", step["params"])
        self.assertEqual(warnings.count("audio() is unsupported"), 1)
        # The same late name at a value position is the S003 read-before-write.
        with self.assertRaises(DslError) as raised:
            compile_dsl("search synth\nnoise(scaleX: low).write(o0)\nlet low = 3\nrender(o0)\n", EFFECTS)
        self.assertIn("Variable used before assignment", str(raised.exception))


class MidiModeIsAKeywordTests(unittest.TestCase):
    def test_mode_name_does_not_supply_scale(self):
        step, _ = _noise("noise(scaleY: velocity, seed: noteChange).write(o0)")
        self.assertEqual(step["params"]["scaleY"], 0.0)
        self.assertEqual(step["params"]["seed"], 4.0)
        for name in ("velocity", "noteChange"):
            with self.subTest(name=name):
                step, warnings = _noise(
                    f"noise(scaleY: velocity, scaleX: midi(mode: {name}, channel: 1)).write(o0)"
                )
                self.assertNotIn("scaleX", step["params"])
                self.assertEqual(step["params"]["scaleY"], 0.0)
                self.assertEqual(warnings.count("midi() is unsupported"), 1)

    def test_bound_mode_plans_like_a_literal_mode(self):
        bound, _ = _noise("noise(scaleX: midi(mode: velocity, channel: 1)).write(o0)")
        literal, _ = _noise("noise(scaleX: midi(mode: 0, channel: 1)).write(o0)")
        self.assertEqual(bound["params"], literal["params"])


class SeedRandomCallIsS013Tests(unittest.TestCase):
    def test_random_calls_report_s013(self):
        for call in ("randInt(1, 5)", "pick(1, 2, 3)"):
            with self.subTest(call=call):
                with self.assertRaises(DslError) as raised:
                    compile_dsl(f"search synth\nnoise(_seed: {call}).write(o0)\nrender(o0)\n", EFFECTS)
                error = raised.exception
                self.assertEqual(error.code, "S013")
                self.assertIn("_seed must be a fixed seed", str(error))
                self.assertIn(call.split("(")[0], str(error))

    def test_literal_seed_still_compiles(self):
        program = compile_dsl("search synth\nnoise(_seed: 3).write(o0)\nrender(o0)\n", EFFECTS)
        step = program["chains"][0]["steps"][0]
        self.assertNotIn("_seed", step["params"])
        self.assertIn("_seed", step["explicit_params"])


if __name__ == "__main__":
    unittest.main()
