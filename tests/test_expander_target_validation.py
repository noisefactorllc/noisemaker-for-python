"""Surface target validation in the DSL expander/compiler (2.x).

Malformed, out-of-range, non-canonical, reserved, or non-string surface target
names must be rejected as located DslErrors instead of misbinding a
feedback/global surface, aliasing a different surface, or escaping as an
uncaught crash. Valid `o0`..`o7` targets and named surface parameters keep
binding exactly.

Engine-owned texture names (feedback, global_accum, output, selfTex) are a
separate, documented case: as a bare unresolved token in a surface-typed
parameter they are left unset like any other unbound bare token (see
`tests/test_bare_texture_argument.py`), never turned into a surface marker, so
they can never reach the renderer's global/feedback attachments.
"""

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.dsl.parser import parse_dsl
from noisemaker_cpu.renderer import render_dsl

HEADER = "search synth, filter, mixer\n"
RED = "solid(color: #ff0000)"

# Bare identifier tokens a surface-typed parameter must never bind, whether
# kept unset or bound: none of these is an `oN` slot.
ENGINE_TEXTURES = ("feedback", "global_accum", "output", "selfTex")
RESERVED_NAMES = ENGINE_TEXTURES + ("__proto__", "constructor", "toString", "__class__", "__dict__")


def _effects():
    return renderer._meta()["effects"]


def _first_pixel(surface):
    return list(surface.to_rgba8()[:4])


def _surface_params(plan):
    return [s["surfaces"] for c in plan["chains"] for s in c["steps"] if s.get("surfaces")]


class ValidSurfaceTargetsTest(unittest.TestCase):
    def test_every_named_surface_binds_its_own_chain(self):
        for index in range(8):
            name = "o%d" % index
            src = HEADER + "%s.write(%s)\nrender(%s)\n" % (RED, name, name)
            plan = compile_dsl(src, _effects())
            self.assertEqual(name, plan["render_surface"])
            self.assertEqual([0xFF, 0x00, 0x00, 0xFF], _first_pixel(render_dsl(src, width=4, height=4)))

    def test_surface_parameter_still_binds_a_named_surface(self):
        src = HEADER + "noise().blendMode(blendTex: o1).write(o0)\nrender(o0)\n"
        plan = compile_dsl(src, _effects())
        self.assertEqual([{"blendTex": ("surface", "o1")}], _surface_params(plan))

    def test_read_and_let_bound_surface_parameters_bind_exactly(self):
        cases = (
            "noise().write(o1)\nnoise().blendMode(blendTex: read(o1)).write(o0)\n",
            "noise().write(o1)\nlet s = o1\nnoise().blendMode(blendTex: s).write(o0)\n",
        )
        for body in cases:
            with self.subTest(body=body):
                plan = compile_dsl(HEADER + body + "render(o0)\n", _effects())
                self.assertEqual([{"blendTex": ("surface", "o1")}], _surface_params(plan))


class InvalidSurfaceTargetTest(unittest.TestCase):
    # o8+ is out of range, including the zero-padded spelling `o08`; the long
    # one used to escape as a bare ValueError from int().
    INVALID_LEXEMES = ("o8", "o9", "o10", "o99", "o08", "o0" + "0" * 4998, "o" + "9" * 5000)

    # Zero-padded spellings of a *valid* index stay accepted verbatim (2.x
    # contract: tests/test_dsl_search_render_2x.py). They must not alias o0/o7.
    PADDED_LEXEMES = ("o00", "o07", "o007")

    def test_padded_names_of_valid_surfaces_stay_verbatim(self):
        for lexeme in self.PADDED_LEXEMES:
            with self.subTest(lexeme=lexeme):
                src = HEADER + "%s.write(%s)\nrender(%s)\n" % (RED, lexeme, lexeme)
                plan = compile_dsl(src, _effects())
                self.assertEqual(lexeme, plan["render_surface"])
                self.assertNotEqual("o" + lexeme[-1], plan["render_surface"])
                self.assertEqual([0xFF, 0x00, 0x00, 0xFF], _first_pixel(render_dsl(src, width=4, height=4)))

    def test_invalid_targets_are_located_dsl_errors(self):
        for target in self.INVALID_LEXEMES:
            for call in ("write(%s)" % target, "render(%s)" % target):
                body = RED + ".write(o0)\n" + call + "\n" if call.startswith("render") else RED + "\n" + call + "\n"
                with self.subTest(call=call[:10], target=target[:12]):
                    with self.assertRaises(DslError) as raised:
                        parse_dsl(HEADER + body)
                    self.assertIn("o0 through o7", str(raised.exception))
                    self.assertNotIsInstance(raised.exception, ValueError)

    def test_invalid_targets_never_reach_a_plan_or_a_render(self):
        for target in self.INVALID_LEXEMES:
            src = HEADER + "%s.write(%s)\nread(o7).write(o0)\nrender(o0)\n" % (RED, target)
            with self.subTest(target=target[:12]):
                with self.assertRaises(DslError):
                    compile_dsl(src, _effects())
                with self.assertRaises(DslError):
                    render_dsl(src, width=4, height=4)

    def test_reserved_write_and_read_targets_are_rejected(self):
        specs = (
            "write(feedback)",
            "write(global_accum)",
            "write(output)",
            "write(selfTex)",
            "write(__proto__)",
            "write(7)",
            'write("o0")',
            "read(feedback).write(o0)",
            "read(global_accum).write(o0)",
            "read(7).write(o0)",
        )
        for spec in specs:
            src = HEADER + "%s\n%s\nrender(o0)\n" % (RED, spec)
            with self.subTest(spec=spec):
                with self.assertRaises(DslError):
                    compile_dsl(src, _effects())
                with self.assertRaises(DslError):
                    render_dsl(src, width=4, height=4)

    def test_reserved_render_targets_never_fall_back_to_a_real_surface(self):
        # `render(feedback)` / `render(output)` / `render(selfTex)` must not
        # degrade into o0..o7 or a global/feedback attachment.
        for name in RESERVED_NAMES:
            src = HEADER + "%s.write(o0)\nrender(%s)\n" % (RED, name)
            with self.subTest(name=name):
                with self.assertRaises(DslError) as raised:
                    compile_dsl(src, _effects())
                self.assertNotIsInstance(raised.exception, ValueError)
        good = HEADER + "%s.write(o7)\nrender(o7)\n" % RED
        self.assertEqual([0xFF, 0x00, 0x00, 0xFF], _first_pixel(render_dsl(good, width=4, height=4)))

    def test_engine_texture_parameters_never_bind_or_misbind(self):
        # Bare unresolved tokens stay unset (2.x parity), so the step records no
        # surface marker: the renderer's global_accum/feedback attachments can
        # never be named by user DSL, and o0..o7 stay untouched.
        for target in RESERVED_NAMES:
            spec = "noise().blendMode(blendTex: %s).write(o0)" % target
            src = HEADER + spec + "\nrender(o0)\n"
            with self.subTest(target=target):
                plan = compile_dsl(src, _effects())
                self.assertEqual("o0", plan["render_surface"])
                for params in _surface_params(plan):
                    self.assertNotIn("blendTex", params)
                    for value in params.values():
                        self.assertEqual("surface", value[0])
                        self.assertIn(value[1], {"o%d" % i for i in range(8)})
                image = render_dsl(src, width=4, height=4).to_rgba8()
                self.assertEqual(64, len(image))

    def test_non_surface_parameter_values_are_rejected(self):
        for value in ("7", "true", "[o0]", '"o1"'):
            src = HEADER + "noise().blendMode(blendTex: %s).write(o0)\nrender(o0)\n" % value
            with self.subTest(value=value):
                with self.assertRaises(DslError):
                    compile_dsl(src, _effects())

    def test_rejected_target_leaves_named_surfaces_intact(self):
        ok = HEADER + "%s.write(o3)\nrender(o3)\n" % RED
        self.assertEqual([0xFF, 0x00, 0x00, 0xFF], _first_pixel(render_dsl(ok, width=4, height=4)))
        bad = HEADER + '%s.write(o3)\nnoise().blendMode(blendTex: "o3").write(o0)\nrender(o3)\n' % RED
        with self.assertRaises(DslError):
            compile_dsl(bad, _effects())
        self.assertEqual([0xFF, 0x00, 0x00, 0xFF], _first_pixel(render_dsl(ok, width=4, height=4)))

    def test_unwritten_real_surface_still_reports_missing_surface(self):
        with self.assertRaises(ValueError) as raised:
            render_dsl(HEADER + "%s.write(o0)\nrender(o5)\n" % RED, width=4, height=4)
        self.assertIn("o5", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
