"""Surface targets are validated: no prototype/dunder keys and no invalid
read/write targets are accepted, and none of them silently rebind to a real
surface or collide with `o0`..`o7`.

Real `compile_dsl` from `noisemaker_cpu.dsl.compiler` against the real catalog,
plus `render_dsl` for the one case that could misbind at execution time: a
surface-typed effect parameter given a bare identifier. That path is documented
as leaving the parameter unset (compiler `_normalize_effect_detailed`), so the
test pins the observable consequence — a dunder name must never resolve to a
written surface, and a real surface name that was never written still raises.
"""

from __future__ import annotations

import unittest

from noisemaker_cpu import renderer
from noisemaker_cpu.dsl.compiler import DslError, compile_dsl
from noisemaker_cpu.renderer import render_dsl

HEADER = "search synth, filter, mixer, render\n"

# Prototype / dunder keys borrowed from the JS object model plus Python's own.
PROTOTYPE_KEYS = ("__proto__", "constructor", "toString", "__class__", "__dict__")

# Every surface the plan could legitimately name.
SURFACE_NAMES = {f"o{i}" for i in range(8)}


def _effects():
    return renderer._meta()["effects"]


def _steps(plan):
    return [step for chain in plan["chains"] for step in chain["steps"]]


def _plan(source):
    return compile_dsl(HEADER + source, _effects())


class SurfaceTargetValidationTest(unittest.TestCase):
    def test_write_rejects_prototype_names(self):
        for name in PROTOTYPE_KEYS:
            with self.subTest(name=name):
                with self.assertRaises(DslError) as raised:
                    _plan(f"noise().write({name})\nrender(o0)\n")
                self.assertIn("write(surface)", str(raised.exception))

    def test_read_rejects_prototype_names(self):
        for name in PROTOTYPE_KEYS:
            with self.subTest(name=name):
                with self.assertRaises(DslError) as raised:
                    _plan(f"read({name}).write(o0)\nrender(o0)\n")
                self.assertIn("read(surface)", str(raised.exception))

    def test_render_rejects_prototype_names(self):
        for name in PROTOTYPE_KEYS:
            with self.subTest(name=name):
                with self.assertRaises(DslError) as raised:
                    _plan(f"noise().write(o0)\nrender({name})\n")
                self.assertIn("surface", str(raised.exception).lower())

    def test_write_rejects_invalid_target_shapes(self):
        for target in ("1", '"o1"', "o1, o2", ""):
            with self.subTest(target=target):
                with self.assertRaises(DslError):
                    _plan(f"noise().write({target})\nrender(o0)\n")

    def test_read_rejects_invalid_target_shapes(self):
        for target in ("1", '"o1"', "o1, o2"):
            with self.subTest(target=target):
                with self.assertRaises(DslError) as raised:
                    _plan(f"read({target}).write(o0)\nrender(o0)\n")
                self.assertIn("read(surface)", str(raised.exception))

    def test_rejected_prototype_target_never_reaches_a_plan(self):
        # A rejected program yields no plan at all, so no step can carry the key.
        for name in PROTOTYPE_KEYS:
            with self.subTest(name=name):
                try:
                    plan = _plan(f"noise().write({name})\nrender(o0)\n")
                except DslError:
                    continue
                self.fail(f"write({name}) compiled instead of raising: {plan!r}")

    def test_prototype_key_in_surface_parameter_does_not_bind(self):
        # `blendTex` is surface-typed. A bare dunder identifier is left unbound,
        # so no surface entry is recorded for it and it cannot alias o0..o7.
        plan = _plan("noise().blendMode(blendTex: __proto__).write(o0)\nrender(o0)\n")
        for step in _steps(plan):
            for value in (step.get("surfaces") or {}).values():
                self.assertNotIn("__proto__", repr(value))
            self.assertIn(step.get("surface"), SURFACE_NAMES | {None})
        bound = _plan("noise().write(o1)\nnoise().blendMode(blendTex: o1).write(o0)\nrender(o0)\n")
        self.assertEqual(
            [("surface", "o1")],
            [v for step in _steps(bound) for v in (step.get("surfaces") or {}).values()],
        )

    def test_unwritten_prototype_key_is_not_treated_as_a_written_surface(self):
        # A real but unwritten surface raises; a dunder key must not silently
        # stand in for one, so rendering it must not consume a written surface.
        with self.assertRaises(ValueError) as raised:
            render_dsl(
                HEADER + "noise().blendMode(blendTex: o1).write(o0)\nrender(o0)\n",
                width=4,
                height=4,
                seed=1,
            )
        self.assertIn("Surface o1 has not been written", str(raised.exception))
        image = render_dsl(
            HEADER + "noise().blendMode(blendTex: __proto__).write(o0)\nrender(o0)\n",
            width=4,
            height=4,
            seed=1,
        ).to_rgba8()
        self.assertEqual(64, len(image))

    def test_valid_surface_targets_still_bind_exactly(self):
        plan = _plan("noise().write(o1)\nread(o1).write(o0)\nrender(o0)\n")
        self.assertEqual("o0", plan["render_surface"])
        writes = [s["surface"] for s in _steps(plan) if s["kind"] == "write"]
        reads = [s["surface"] for s in _steps(plan) if s["kind"] == "read"]
        self.assertEqual(["o1", "o0"], writes)
        self.assertEqual(["o1"], reads)
        for name in writes + reads:
            self.assertIn(name, SURFACE_NAMES)


class VolumeSurfaceTargetValidationTest(unittest.TestCase):
    """write3d/read3d take bare identifiers as volume/geometry targets, so they
    get their own reserved-name and shape checks."""

    HEADER3D = "search synth3d, filter, mixer, render\n"

    def _plan3d(self, source):
        return compile_dsl(self.HEADER3D + source, _effects())

    def test_write3d_and_read3d_reject_prototype_names(self):
        for name in PROTOTYPE_KEYS:
            with self.subTest(name=name):
                with self.assertRaises(DslError) as raised:
                    self._plan3d(
                        f"noise3d(volumeSize: 2).write3d({name}, geo0)\n"
                        "read3d(vol0, geo0).render3d().write(o0)\n"
                        "render(o0)\n"
                    )
                self.assertIn("reserved", str(raised.exception))
                with self.assertRaises(DslError) as raised:
                    self._plan3d(
                        "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                        f"read3d(vol0, {name}).render3d().write(o0)\n"
                        "render(o0)\n"
                    )
                self.assertIn("reserved", str(raised.exception))

    def test_read3d_named_form_rejects_prototype_names(self):
        with self.assertRaises(DslError) as raised:
            self._plan3d(
                "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                "read3d(tex3d: constructor, geo: geo0).render3d().write(o0)\n"
                "render(o0)\n"
            )
        self.assertIn("reserved", str(raised.exception))

    def test_volume_targets_reject_invalid_shapes(self):
        for source in (
            "noise3d(volumeSize: 2).write3d(1, geo0)\nrender(o0)\n",
            'noise3d(volumeSize: 2).write3d("vol0", geo0)\nrender(o0)\n',
            "noise3d(volumeSize: 2).write3d(o8, geo0)\nrender(o0)\n",
            "noise3d(volumeSize: 2).write3d(vol0)\nread3d(vol0).render3d()\nrender(o0)\n",
        ):
            with self.subTest(source=source):
                with self.assertRaises(DslError):
                    self._plan3d(source)

    def test_valid_volume_targets_still_bind_exactly(self):
        plan = self._plan3d(
            "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
            "read3d(vol0, geo0).render3d().write(o0)\n"
            "render(o0)\n"
        )
        steps = _steps(plan)
        self.assertEqual(
            [("write3d", "vol0", "geo0"), ("read3d", "vol0", "geo0")],
            [(s["kind"], s.get("volume"), s.get("geometry")) for s in steps if s["kind"] in {"write3d", "read3d"}],
        )
        image = render_dsl(
            self.HEADER3D
            + "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
            "read3d(vol0, geo0).render3d().write(o0)\n"
            "render(o0)\n",
            width=4,
            height=4,
            seed=1,
        ).to_rgba8()
        self.assertEqual(64, len(image))


def _outcome(source, header=HEADER):
    """Compile and reduce to a stable fingerprint.

    A rejecting program is fingerprinted by its diagnostic category, so a
    target is never merely "accepted with a different error": the fingerprint
    of a prototype key must equal a plainly unknown `foo`, and differ from a
    real surface (`o0`, `o1`) that legitimately compiles.
    """
    try:
        plan = compile_dsl(header + source, _effects())
    except DslError as exc:
        line = str(exc).splitlines()[0]
        message = line.split(":", 3)[3].strip() if line.count(":") >= 3 else line
        return ("error", "reserved" if "reserved" in message else message)
    steps = [
        (s["kind"], s.get("surface"), s.get("volume"), s.get("geometry"))
        for chain in plan["chains"]
        for s in chain["steps"]
    ]
    return ("ok", plan["render_surface"], steps)


# Targets that must never name a surface: JS object-model keys and Python
# attribute machinery. These are rejected outright with the reserved-target
# diagnostic. `o8` is a separate case: it lexes as a surface token and is
# rejected by the parser's o0..o7 range check, so it fails with a different
# (equally rejecting) message and is checked in its own test.
RESERVED_TARGETS = tuple(PROTOTYPE_KEYS) + (
    "prototype",
    "valueOf",
    "hasOwnProperty",
    "__bases__",
)

# Out-of-range surface tokens: never accepted, but by the range diagnostic.
OUT_OF_RANGE_TARGETS = ("o8", "o9", "o99")

# (label, program builder, the surface a VALID target must end up rendering).
# Every OTHER surface in these programs is written first, so a target that was
# silently accepted would be visible in the plan as its own name.
TARGET_CONTEXTS = (
    ("write", lambda t: f"noise().write(o0)\nnoise().write({t})\nrender(o0)\n", "o0"),
    ("read", lambda t: f"noise().write(o1)\nread({t}).write(o0)\nrender(o0)\n", "o0"),
    ("render", lambda t: f"noise().write(o0)\nrender({t})\n", "o1"),
    ("write_only", lambda t: f"noise().write({t})\n", "o1"),
)


class SurfaceTargetFingerprintTest(unittest.TestCase):
    def test_reserved_targets_are_rejected_in_every_position(self):
        # `write`/`read`/`render` accept only `oN` surface tokens, so a
        # prototype/dunder identifier is refused by the ordinary shape check
        # ("write(surface) requires a current image", "read(surface) must
        # begin a chain", "Expected surface reference"). Either way the
        # outcome is an error, never a plan that binds the key to o0..o7.
        for label, build, _ in TARGET_CONTEXTS:
            for target in RESERVED_TARGETS:
                with self.subTest(context=label, target=target):
                    outcome = _outcome(build(target))
                    self.assertEqual("error", outcome[0], f"{label}({target}) compiled: {outcome}")
                    self.assertNotIn(target, outcome[1])

    def test_prototype_keys_never_bind_to_a_real_surface(self):
        # The dangerous failure would be `write(__proto__)` landing on o0:
        # o0 is written first, so a misbinding would leave a plan, not an error.
        outcome = _outcome("noise().write(o0)\nnoise().write(__proto__)\nrender(o0)\n")
        self.assertEqual("error", outcome[0], outcome)
        outcome = _outcome("noise().write(o1)\nread(__proto__).write(o0)\nrender(o0)\n")
        self.assertEqual("error", outcome[0], outcome)
        outcome = _outcome("noise().write(o0)\nrender(__dict__)\n")
        self.assertEqual("error", outcome[0], outcome)

    def test_out_of_range_targets_are_rejected_by_the_range_check(self):
        # o8+ lexes as a surface but is outside o0..o7: rejected, and never
        # collapsing onto o0..o7 by truncating the digits.
        for label, build, _ in TARGET_CONTEXTS:
            for target in OUT_OF_RANGE_TARGETS:
                with self.subTest(context=label, target=target):
                    outcome = _outcome(build(target))
                    self.assertEqual("error", outcome[0], f"{label}({target}) compiled: {outcome}")
                    self.assertIn("o0 through o7", outcome[1])

    def test_valid_targets_compile_within_the_surface_range(self):
        for label, build, expected_render in TARGET_CONTEXTS:
            with self.subTest(context=label):
                outcome = _outcome(build("o1"))
                self.assertEqual("ok", outcome[0], outcome)
                self.assertEqual(expected_render, outcome[1])

    def test_plan_never_carries_a_reserved_target(self):
        programs = [
            "noise().write(o1)\nread(o1).write(o0)\nrender(o0)\n",
            "noise().write(o7)\nnoise().write(o0)\nrender(o7)\n",
        ]
        for program in programs:
            plan = compile_dsl(HEADER + program, _effects())
            self.assertIn(plan["render_surface"], SURFACE_NAMES)
            for step in _steps(plan):
                for key in ("surface", "volume", "geometry"):
                    value = step.get(key)
                    self.assertFalse(
                        isinstance(value, str) and value in PROTOTYPE_KEYS,
                        f"{step['kind']} carries reserved target {value!r}",
                    )


class VolumeTargetFingerprintTest(unittest.TestCase):
    HEADER3D = "search synth3d, filter, mixer, render\n"

    def _outcome3d(self, source):
        return _outcome(source, self.HEADER3D)

    def test_write3d_rejects_reserved_volume_targets(self):
        for target in RESERVED_TARGETS:
            with self.subTest(target=target):
                outcome = self._outcome3d(
                    f"noise3d(volumeSize: 2).write3d({target}, geo0)\n"
                    "read3d(vol0, geo0).render3d().write(o0)\n"
                    "render(o0)\n"
                )
                self.assertEqual(("error", "reserved"), outcome, f"write3d({target})")

    def test_read3d_rejects_reserved_volume_targets(self):
        for target in RESERVED_TARGETS:
            with self.subTest(target=target):
                outcome = self._outcome3d(
                    "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                    f"read3d({target}, geo0).render3d().write(o0)\n"
                    "render(o0)\n"
                )
                self.assertEqual(("error", "reserved"), outcome, f"read3d({target})")

    def test_volume_targets_reject_out_of_range_surface_tokens(self):
        # o8+ is a surface token, not a free-form volume name: it must fail the
        # o0..o7 range check rather than be stored as a volume called "o8".
        for target in OUT_OF_RANGE_TARGETS:
            with self.subTest(target=target):
                for program in (
                    f"noise3d(volumeSize: 2).write3d({target}, geo0)\nrender(o0)\n",
                    f"noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                    f"read3d({target}, geo0).render3d().write(o0)\nrender(o0)\n",
                ):
                    outcome = self._outcome3d(program)
                    self.assertEqual("error", outcome[0], f"{program!r} compiled: {outcome}")
                    self.assertIn("o0 through o7", outcome[1])

    def test_image_surface_tokens_are_rejected_as_volume_targets(self):
        # write3d/read3d share the `surfaces` map with images, so an oN token
        # here would alias the image surface of the same name. Reject it in
        # every position instead of binding a volume called "o0".
        for token in ("o0", "o1", "o7"):
            with self.subTest(target=token):
                for program in (
                    f"noise3d(volumeSize: 2).write3d({token}, geo0)\nrender(o1)\n",
                    f"noise3d(volumeSize: 2).write3d(vol0, {token})\nrender(o1)\n",
                    f"noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                    f"read3d({token}, geo0).render3d().write(o1)\nrender(o1)\n",
                    f"noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                    f"read3d(tex3d: vol0, geo: {token}).render3d().write(o1)\nrender(o1)\n",
                ):
                    outcome = self._outcome3d(program)
                    self.assertEqual("error", outcome[0], f"{program!r} compiled: {outcome}")
                    self.assertIn("is an image surface", outcome[1])

    def test_surface_token_volume_write_is_not_observable_through_read(self):
        # Before the check, `write3d(o0, geo0)` put a volume in surfaces["o0"]
        # and `read(o0)` / `render(o0)` consumed it, rendering a 2x4 volume
        # instead of raising. Both must now fail at compile time, so no plan
        # can carry an image read of a volume.
        for program in (
            "noise3d(volumeSize: 2).write3d(o0, geo0)\nrender(o0)\n",
            "noise3d(volumeSize: 2).write3d(o0, geo0)\nread(o0).write(o1)\nrender(o1)\n",
        ):
            with self.subTest(program=program):
                outcome = self._outcome3d(program)
                self.assertEqual("error", outcome[0], f"{program!r} compiled: {outcome}")
                self.assertIn("is an image surface", outcome[1])
                with self.assertRaises(DslError):
                    render_dsl(self.HEADER3D + program, width=4, height=4, seed=1)

    def test_volume_named_after_a_surface_never_reaches_the_surface_map(self):
        # A legal volume name is stored under its own key, so an image read of
        # o0 still reports the surface as unwritten.
        with self.assertRaises(ValueError) as raised:
            render_dsl(
                self.HEADER3D
                + "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                "read(o0).write(o1)\nrender(o1)\n",
                width=4,
                height=4,
                seed=1,
            )
        self.assertIn("Surface o0 has not been written", str(raised.exception))

    def test_free_form_volume_names_do_not_collide_with_surfaces(self):
        # A legal non-surface volume name keeps its own buffer and never
        # aliases o0..o7: the o0 surface write stays separate.
        plan = compile_dsl(
            self.HEADER3D
            + "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
            "read3d(tex3d: vol0, geo: geo0).render3d().write(o0)\n"
            "render(o0)\n",
            _effects(),
        )
        steps = [(s["kind"], s.get("volume"), s.get("geometry"), s.get("surface")) for s in _steps(plan)]
        self.assertEqual(("write3d", "vol0", "geo0", None), steps[1])
        self.assertEqual(("read3d", "vol0", "geo0", None), steps[2])
        self.assertEqual(("write", None, None, "o0"), steps[-1])

    def test_read3d_named_form_matches_positional(self):
        for target in RESERVED_TARGETS:
            with self.subTest(target=target):
                positional = self._outcome3d(
                    "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                    f"read3d({target}, geo0).render3d().write(o0)\n"
                    "render(o0)\n"
                )
                named = self._outcome3d(
                    "noise3d(volumeSize: 2).write3d(vol0, geo0)\n"
                    f"read3d(tex3d: {target}, geo: geo0).render3d().write(o0)\n"
                    "render(o0)\n"
                )
                self.assertEqual(("error", "reserved"), named, f"named read3d({target})")
                self.assertEqual(positional, named)


if __name__ == "__main__":
    unittest.main()
