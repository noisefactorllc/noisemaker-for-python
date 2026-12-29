"""Focused 2.x regression checks for pass feature flags and landscape edge ties.

Run: PYTHONPATH=src python3 -m unittest tests.test_pass_landscape_2x -v
"""

import unittest
from pathlib import Path

from noisemaker_cpu.renderer import _pass_enabled, _repeat_count

_SRC = Path(__file__).resolve().parents[1] / "src" / "noisemaker_cpu"
_KERNEL = _SRC / "bundle" / "kernels" / "python" / "render__renderLandscape3d__landscape.py"


def _pass(**conditions):
    return {"conditions": conditions}


class PassFeatureFlagsTest(unittest.TestCase):
    def test_no_conditions_runs(self):
        self.assertTrue(_pass_enabled({}, {}))
        self.assertTrue(_pass_enabled({"conditions": None}, {}))

    def test_run_if_requires_every_condition(self):
        p = _pass(runIf=[{"uniform": "blendMode", "equals": 1}, {"uniform": "viewMode", "equals": 2}])
        self.assertTrue(_pass_enabled(p, {"blendMode": 1, "viewMode": 2}))
        self.assertFalse(_pass_enabled(p, {"blendMode": 1, "viewMode": 1}))
        self.assertFalse(_pass_enabled(p, {"blendMode": 0, "viewMode": 2}))

    def test_run_if_and_skip_if_are_independent_gates(self):
        # Each list is checked on its own: runIf must pass *and* skipIf must
        # not fire, so a value matching neither list still disables the pass.
        p = _pass(runIf=[{"uniform": "viewMode", "equals": 1}], skipIf=[{"uniform": "viewMode", "equals": 0}])
        self.assertTrue(_pass_enabled(p, {"viewMode": 1}))
        self.assertFalse(_pass_enabled(p, {"viewMode": 0}))
        self.assertFalse(_pass_enabled(p, {"viewMode": 2}))

    def test_equals_matches_by_value_across_number_types(self):
        # Comparison is plain `==`, so 1 == 1.0 == True and 0 == 0.0 == False.
        # Pinned because the metadata's literals are ints while uniforms can
        # arrive as floats or bools; a switch to `is` or a type check would
        # silently disable every gated pass.
        p = _pass(runIf=[{"uniform": "mode", "equals": 1}])
        self.assertTrue(_pass_enabled(p, {"mode": 1}))
        self.assertTrue(_pass_enabled(p, {"mode": 1.0}))
        self.assertTrue(_pass_enabled(p, {"mode": True}))
        self.assertFalse(_pass_enabled(p, {"mode": 2.0}))
        self.assertFalse(_pass_enabled(p, {"mode": "1"}))
        zero = _pass(skipIf=[{"uniform": "mode", "equals": 0}])
        self.assertFalse(_pass_enabled(zero, {"mode": False}))
        self.assertFalse(_pass_enabled(zero, {"mode": 0.0}))

    def test_missing_uniform_fails_run_if_and_spares_skip_if(self):
        # A uniform absent from the binding map reads as None: it never equals
        # a numeric literal, so runIf fails (pass skipped) while skipIf does not
        # fire.
        p = _pass(runIf=[{"uniform": "aperture", "equals": 0}], skipIf=[{"uniform": "viewMode", "equals": 0}])
        self.assertFalse(_pass_enabled(p, {}))
        self.assertFalse(_pass_enabled(p, {"viewMode": 0}))
        self.assertTrue(_pass_enabled(p, {"aperture": 0}))
        self.assertTrue(_pass_enabled(_pass(skipIf=[{"uniform": "viewMode", "equals": 0}]), {}))

    def test_absent_uniform_with_none_literal_matches(self):
        # `equals: None` matches a missing uniform because the lookup returns
        # None. No catalog pass declares such a condition; pin the behavior so
        # a later change to a sentinel is a deliberate one.
        p = _pass(runIf=[{"uniform": "x", "equals": None}])
        self.assertTrue(_pass_enabled(p, {}))
        self.assertFalse(_pass_enabled(p, {"x": 0}))

    def test_condition_without_uniform_key_is_a_hard_error(self):
        # Metadata always names the uniform; a malformed condition must raise
        # rather than be treated as passing.
        with self.assertRaises(KeyError):
            _pass_enabled(_pass(runIf=[{"equals": 1}]), {"x": 1})

    def test_repeat_count_literal_string_and_clamp(self):
        self.assertEqual(_repeat_count({}, {}), 1)
        self.assertEqual(_repeat_count({"repeat": 3}, {}), 3)
        self.assertEqual(_repeat_count({"repeat": "passes"}, {"passes": 5}), 5)
        self.assertEqual(_repeat_count({"repeat": "passes"}, {}), 1)
        self.assertEqual(_repeat_count({"repeat": 0}, {}), 0)
        self.assertEqual(_repeat_count({"repeat": -2}, {}), 0)
        self.assertEqual(_repeat_count({"repeat": 2.9}, {}), 2)
        self.assertEqual(_repeat_count({"repeat": True}, {}), 1)

    def test_string_repeat_referencing_absent_uniform_clamps_to_one(self):
        # A missing uniform yields the literal default 1, not 0, so the pass
        # still executes once.
        self.assertEqual(_repeat_count({"repeat": "missing"}, {}), 1)


class LandscapeEdgeTieTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _KERNEL.read_text()

    def test_exposure_helpers_are_present(self):
        self.assertIn("def voxelOccupied__ivec3(", self.source)
        self.assertIn("def exposedFace__ivec3_bvec3_ivec3_vec3(", self.source)

    def test_crossed_flags_persist_across_the_step_loop(self):
        # `crossed` is declared before the loop and reassigned in place, so the
        # next loop iteration's hit branch sees the previous step's ties.
        self.assertEqual(self.source.count("crossed = rt.construct(3, False)"), 1)
        self.assertEqual(self.source.count("crossed[:] = rt.component_wise(\"lessThanEqual\", nextT"), 1)
        self.assertNotIn("crossed = rt.component_wise(\"lessThanEqual\", nextT", self.source)

    def test_every_tied_axis_is_advanced(self):
        # Determinism on an edge tie: the step is min(nextT) over all three
        # axes and crossed is `nextT <= distance`, so two equal crossings both
        # advance — no double-count of one boundary and no stalled ray. The
        # crossed product must also be *added* to cell, not merely computed.
        self.assertIn(
            'distance = rt.component_wise("min", rt.component_wise("min", '
            'rt.swizzle(nextT, "x"), rt.swizzle(nextT, "y"), width=1), '
            'rt.swizzle(nextT, "z"), width=1)',
            self.source,
        )
        self.assertIn('crossed[:] = rt.component_wise("lessThanEqual", nextT, rt.construct(3, distance), width=3)',
                      self.source)
        self.assertIn(
            'cell[:] = rt.binary("+", cell, rt.binary("*", '
            'rt.construct(3, crossed, base="int"), stepDir, 3, "int"), 3, "int")',
            self.source,
        )
        # nextT advances by the same per-axis mask, keeping ties in step.
        self.assertIn('nextT[:] = pin3__vec3(rt.construct(3, rt.binary("+", nextT, rt.binary("*", '
                      'rt.construct_raw(3, rt.construct(3, crossed)), delta, 3, \'float\'), 3, \'float\')))',
                      self.source)

    def test_exposed_face_requires_two_crossed_axes(self):
        start = self.source.index("def exposedFace__ivec3_bvec3_ivec3_vec3(")
        rest = self.source[start:]
        body = rest[: rest.index("\n    def ", 1)]
        # Fewer than two crossed axes keeps the plain face normal.
        self.assertIn('rt.i(2)):\n            return normal', body)
        self.assertIn('rt.construct(1, rt.swizzle(crossed, "x"), base="int")', body)
        self.assertIn('rt.construct(1, rt.swizzle(crossed, "y"), base="int")', body)
        self.assertIn('rt.construct(1, rt.swizzle(crossed, "z"), base="int")', body)
        # y, x, z priority, each guarded by the neighbor being unoccupied.
        order = [
            body.index('bool(rt.swizzle(crossed, "y"))'),
            body.index('bool(rt.swizzle(crossed, "x"))'),
            body.index('bool(rt.swizzle(crossed, "z"))'),
        ]
        self.assertEqual(order, sorted(order))
        self.assertEqual(body.count("voxelOccupied__ivec3("), 3)
        self.assertEqual(body.count("not (voxelOccupied__ivec3("), 3)

    def test_hit_path_uses_exposure_with_the_step_direction(self):
        # The voxel-hit branch of a filtered-off landscape frame passes the
        # persisted `crossed` flags and `stepDir`, not the y/x/z normal alone.
        self.assertIn(
            "worldNormal = forwardRotation__vec3("
            "exposedFace__ivec3_bvec3_ivec3_vec3(cell, crossed, stepDir, normal))",
            self.source,
        )
        self.assertEqual(self.source.count("exposedFace__ivec3_bvec3_ivec3_vec3(cell, crossed, stepDir, normal)"), 1)


if __name__ == "__main__":
    unittest.main()
