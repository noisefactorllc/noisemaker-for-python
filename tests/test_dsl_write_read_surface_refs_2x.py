"""write()/read() surface references: o0..o7 and `none` (stdlib unittest).

Pins the 2.x surface-reference contract for the IO builtins:

* ``write(o0)``/``write(o7)`` and ``write(none)`` are valid terminal targets;
  ``none`` is the discard target, so it is recorded as a write step but never
  binds a surface in the plan;
* ``read(o0)``/``read(s0)`` parse cleanly as chain starters (``s0`` is a plain
  identifier in this engine, kept as written);
* a plain identifier (``write(foo)``) and a missing argument (``write()``)
  are refused instead of binding a surface;
* ``read()`` is accepted by the canonical parser and then fails the
  chain-starter shape check rather than crashing;
* ``write(o8)`` lexes as a surface token, then ``parse_surface``'s o0..o7
  range check refuses it before any plan is built.

Diagnostic labels: the canonical 2.x engine names these ``P005`` (explicit
surface reference required) and ``L004`` (surface reference out of range), but
this port raises ``DslError`` with ``code is None`` -- no ``P005``/``L004``
label is attached anywhere in ``src/`` -- so the assertions pin the located
message text and the position instead of an invented code.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl import compile_dsl, parse_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import render_dsl

HEADER = "search synth\n"
RED = "solid(color: #ff0000)"
GREEN = "solid(color: #00ff00)"

MISSING_SURFACE = "write(surface) requires a current image"
STARTER = "read(surface) must begin a chain"
RANGE = "Surface reference must be o0 through o7"


def _effects():
    return renderer._meta()["effects"]


def _compile(*statements):
    return compile_dsl(HEADER + "\n".join(statements) + "\n", _effects())


def _steps(program):
    return [step for chain in program["chains"] for step in chain["steps"]]


def _writes_and_reads(program):
    return [(s["kind"], s.get("surface")) for s in _steps(program) if s["kind"] in ("read", "write")]


def _raises(self, statement, message):
    with self.assertRaises(DslError) as caught:
        _compile(statement)
    self.assertIn(message, str(caught.exception))
    self.assertIsNone(caught.exception.code)
    return caught.exception


class TerminalWriteTargetTest(unittest.TestCase):
    def test_write_accepts_every_in_range_output(self):
        for name in ("o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"):
            with self.subTest(name=name):
                program = _compile(f"{RED}.write({name})", f"render({name})")
                self.assertEqual([("write", name)], _writes_and_reads(program))
                self.assertEqual(name, program["render_surface"])

    def test_write_none_is_a_valid_terminal_target(self):
        program = _compile(f"{RED}.write(none)", f"{GREEN}.write(o0)", "render(o0)")
        self.assertEqual([("write", "none"), ("write", "o0")], _writes_and_reads(program))
        self.assertEqual("o0", program["render_surface"])

    def test_write_none_alone_never_becomes_the_render_surface(self):
        # Discard target only: with no render() the plan has no surface to
        # show, so the missing-render diagnostic must still fire.
        with self.assertRaises(DslError) as caught:
            _compile(f"{RED}.write(none)")
        self.assertIn("No render surface specified", str(caught.exception))

    def test_write_none_does_not_disturb_the_rendered_surface(self):
        with_none = render_dsl(
            HEADER + f"{RED}.write(none)\n{GREEN}.write(o0)\nrender(o0)\n", width=8, height=8
        ).to_rgba8()
        without = render_dsl(HEADER + f"{GREEN}.write(o0)\nrender(o0)\n", width=8, height=8).to_rgba8()
        self.assertEqual(len(with_none), 8 * 8 * 4)
        self.assertEqual(without, with_none)


class ChainStarterReadTest(unittest.TestCase):
    def test_read_o0_begins_a_chain(self):
        program = _compile(f"{RED}.write(o0)", "read(o0).write(o1)", "render(o1)")
        self.assertEqual([("write", "o0"), ("read", "o0"), ("write", "o1")], _writes_and_reads(program))

    def test_read_o7_begins_a_chain(self):
        program = _compile(f"{GREEN}.write(o7)", "read(o7).write(o0)", "render(o0)")
        self.assertEqual([("write", "o7"), ("read", "o7"), ("write", "o0")], _writes_and_reads(program))

    def test_read_s0_parses_cleanly_as_a_starter(self):
        # s0 is a plain identifier in this engine: the canonical parser accepts
        # it in read() position and keeps the name as written.
        ast = parse_dsl(HEADER + f"{RED}.write(o0)\nread(s0).write(o1)\nrender(o1)\n")
        chain = ast["chains"][1]
        self.assertEqual("read", chain["calls"][0]["name"])
        self.assertEqual(
            {"kind": "identifier", "name": "s0"},
            {k: chain["calls"][0]["args"][0]["value"][k] for k in ("kind", "name")},
        )


class NonSurfaceTargetDiagnosticsTest(unittest.TestCase):
    def test_write_of_a_plain_identifier_is_refused(self):
        _raises(self, f"{RED}.write(foo)", MISSING_SURFACE)

    def test_write_without_an_argument_is_refused(self):
        _raises(self, f"{RED}.write()", MISSING_SURFACE)

    def test_read_without_an_argument_does_not_crash(self):
        # The canonical parser accepts `read()` as a call with no arguments;
        # the compiler then refuses it on the chain-starter shape check, which
        # reads args[0] only after testing len(args).
        ast = parse_dsl(HEADER + "read()\n")
        self.assertEqual([], ast["chains"][0]["calls"][0]["args"])
        error = _raises(self, f"{RED}.write(o0)\nread()", STARTER)
        self.assertEqual((3, 1), (error.line, error.column))

    def test_write_out_of_range_output_is_refused_by_the_lexer_range_check(self):
        error = _raises(self, f"{RED}.write(o8)", RANGE)
        self.assertEqual(2, error.line)
        with self.assertRaises(DslError) as caught:
            parse_dsl(HEADER + f"{RED}.write(o8)\n")
        self.assertIn(RANGE, str(caught.exception))

    def test_neither_diagnostic_leaks_a_plan(self):
        for statement in (f"{RED}.write(foo)", f"{RED}.write()", f"{RED}.write(o8)"):
            with self.subTest(statement=statement):
                with self.assertRaises(DslError):
                    _compile(statement)


if __name__ == "__main__":
    unittest.main()
