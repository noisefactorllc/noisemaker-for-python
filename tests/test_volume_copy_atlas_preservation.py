"""Volume/geometry (write3d/read3d) copies keep their source atlas size.

Parity target: noisemaker 2.x shaders/src/runtime/expander.js — a write3d/read3d
copy of a volume/geometry bundle retains the dimensions it was copied at, even
after the originating buffer name is rebound to a volume of a different atlas
size or cleared, and distinct volume/geometry names stay isolated.

Offline and fast: seeded 2x2 / 3x3 atlases, one 4x3 canvas, no generators. Every
render gets freshly built fixtures, so a render that clobbered a seeded surface
in place cannot contaminate the baseline it is compared against (and the seeded
surfaces are snapshotted to detect exactly that clobbering).
"""

import unittest

import numpy as np

from noisemaker_cpu.dsl import compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl
from noisemaker_cpu.surface import Surface

SEARCH = "search render\n"


def _atlas(width, fill):
    s = Surface(width, width * width)
    s.data[:] = fill
    return s


def _ramp_atlas(width):
    # A per-texel ramp, not a constant fill: read3d folds a geometry atlas'
    # width into `volumeSize`, so an atlas whose texels vary with width renders
    # observably differently at width 2 and width 3. A constant fill would not.
    s = Surface(width, width * width)
    length = s.data.size
    s.data[:] = np.arange(length, dtype=np.float32) / float(length - 1)
    return s


def _seeds():
    # A fresh set per render: the renderer copies the mapping but shares the
    # Surface objects, so reused fixtures would let one render's in-place
    # mutation rewrite every later baseline. Geometry atlases get ramps (see
    # _ramp_atlas) so their contents differ from the flat-filled volumes.
    return {
        "vol0": _atlas(2, 0.25),
        "geo0": _ramp_atlas(2),
        "zero": _atlas(2, 0.0),
        "zeroGeo": _atlas(2, 0.0),
        "big": _atlas(3, 0.75),
        "geoBig": _ramp_atlas(3),
    }


def _snapshot(seeds):
    return {name: (s.width, s.height, s.data.copy()) for name, s in seeds.items()}


def _render(body, width=4, height=3, seed=1, seeds=None):
    seeds = _seeds() if seeds is None else seeds
    before = _snapshot(seeds)
    result = render_dsl(SEARCH + body, width=width, height=height, seed=seed, seed_surfaces=seeds)
    return result, seeds, before


COPY = "read3d(tex3d: vol0, geo: geo0).write3d(vol1, geo1)\n"
OVERWRITE = "read3d(tex3d: big, geo: geoBig).write3d(vol0, geo0)\n"
CLEAR = "read3d(tex3d: zero, geo: zeroGeo).write3d(vol0, geo0)\n"
BIG_COPY = "read3d(tex3d: big, geo: geoBig).write3d(vol2, geo2)\n"
RENDER_V1 = "read3d(tex3d: vol1, geo: geo1).render3d().write(o0)\nrender(o0)\n"
RENDER_V2 = "read3d(tex3d: vol2, geo: geo2).render3d().write(o0)\nrender(o0)\n"
RENDER_V0 = "read3d(tex3d: vol0, geo: geo0).render3d().write(o0)\nrender(o0)\n"
# renderLandscape3d samples its `analyticalGeo` input, so binding a geometry
# name to the wrong buffer changes its output; render3d ignores geometry.
GEO_CONSUMER = "renderLandscape3d().write(o0)\nrender(o0)\n"
RENDER_G1 = "read3d(tex3d: vol1, geo: geo1)." + GEO_CONSUMER
RENDER_G2 = "read3d(tex3d: vol2, geo: geo2)." + GEO_CONSUMER
RENDER_G0 = "read3d(tex3d: vol0, geo: geo0)." + GEO_CONSUMER
# read3d sets volumeSize from the volume's own width, so reading a geometry
# copy back as a volume exposes its atlas width as a render difference.
WIDTH_PROBE_G1 = "read3d(tex3d: geo1, geo: geo1)." + GEO_CONSUMER
WIDTH_PROBE_G2 = "read3d(tex3d: geo2, geo: geo2)." + GEO_CONSUMER


class VolumeCopyAtlasPreservationTest(unittest.TestCase):
    def assertSurfacesUntouched(self, seeds, before):
        # No copy may resize or rewrite a seeded buffer in place: a shared
        # backing array here is the dimension-clobber class under test.
        self.assertEqual(set(seeds), set(before))
        for name, (width, height, data) in before.items():
            surface = seeds[name]
            self.assertEqual(
                (surface.width, surface.height), (width, height), msg=f"{name} was resized in place"
            )
            self.assertTrue(np.array_equal(surface.data, data), msg=f"{name} was rewritten in place")

    def test_copy_then_source_overwrite_preserves_atlas(self):
        # vol1 is copied from the size-2 vol0, then vol0 is rebound to a size-3
        # volume. vol1 must still render as the size-2 copy, against a baseline
        # rendered from its own untouched fixtures.
        copied, seeds, before = _render(COPY + OVERWRITE + RENDER_V1)
        pristine, _, _ = _render(COPY + RENDER_V1)
        self.assertEqual((copied.width, copied.height), (4, 3))
        self.assertEqual(copied.to_rgba8(), pristine.to_rgba8())
        self.assertSurfacesUntouched(seeds, before)

    def test_copy_then_source_cleared_preserves_atlas(self):
        # The same copy, then the source volume/geometry cleared at DSL level
        # (rebound to a zero-filled size-2 atlas): the copy keeps its pixels.
        cleared, seeds, before = _render(COPY + CLEAR + RENDER_V1)
        pristine, _, _ = _render(COPY + RENDER_V1)
        self.assertEqual(cleared.to_rgba8(), pristine.to_rgba8())
        self.assertSurfacesUntouched(seeds, before)

    def test_rebound_source_is_the_new_size(self):
        # The same overwrite applied without a copy does change the result, so
        # the equalities above are not vacuous.
        rebound, _, _ = _render(COPY + OVERWRITE + RENDER_V0)
        original, _, _ = _render(COPY + RENDER_V0)
        self.assertNotEqual(rebound.to_rgba8(), original.to_rgba8())

    def test_geometry_copy_then_source_overwrite_preserves_atlas(self):
        # Same shape as the volume case, but asserted through a geometry
        # consumer: renderLandscape3d samples the geometry it is handed, so a
        # geo1 that tracked geo0's rebound (size 3) or was never bound would not
        # match the pristine render.
        copied, seeds, before = _render(COPY + OVERWRITE + RENDER_G1)
        pristine, _, _ = _render(COPY + RENDER_G1)
        self.assertEqual((copied.width, copied.height), (4, 3))
        self.assertEqual(copied.to_rgba8(), pristine.to_rgba8())
        self.assertSurfacesUntouched(seeds, before)

    def test_geometry_copy_then_source_cleared_preserves_atlas(self):
        cleared, seeds, before = _render(COPY + CLEAR + RENDER_G1)
        pristine, _, _ = _render(COPY + RENDER_G1)
        self.assertEqual(cleared.to_rgba8(), pristine.to_rgba8())
        self.assertSurfacesUntouched(seeds, before)

    def test_rebound_geometry_source_changes_output(self):
        # Non-vacuity for the geometry assertions: with no copy in between, the
        # overwritten geo0 renders differently from the original geo0.
        rebound, _, _ = _render(COPY + OVERWRITE + RENDER_G0)
        original, _, _ = _render(COPY + RENDER_G0)
        self.assertNotEqual(rebound.to_rgba8(), original.to_rgba8())

    def test_geometry_copy_preserves_atlas_dimensions(self):
        # Dimensions, not just pixels: read3d takes volumeSize from the buffer's
        # own width, so reading geo1 back as a volume renders it at its stored
        # atlas width. After geo0 is rebound to a size-3 atlas, geo1 must still
        # match a size-2 probe and must not match a size-3 probe.
        probe2, _, _ = _render("read3d(tex3d: probe, geo: probe)." + GEO_CONSUMER, seeds={"probe": _ramp_atlas(2)})
        probe3, _, _ = _render("read3d(tex3d: probe, geo: probe)." + GEO_CONSUMER, seeds={"probe": _ramp_atlas(3)})
        self.assertNotEqual(probe2.to_rgba8(), probe3.to_rgba8())

        copied, _, _ = _render(COPY + OVERWRITE + WIDTH_PROBE_G1)
        self.assertEqual(copied.to_rgba8(), probe2.to_rgba8())
        self.assertNotEqual(copied.to_rgba8(), probe3.to_rgba8())

    def test_geometry_consumer_reads_the_geometry_channel(self):
        # The geo argument must reach the geometry sampler, not be dropped or
        # aliased to the volume: geo0 (size-2 ramp) and vol0 (flat 0.25) render
        # differently, as do a size-2 and a size-3 geometry.
        as_geo, _, _ = _render(COPY + RENDER_G0)
        as_volume, _, _ = _render("read3d(tex3d: vol0, geo: vol0)." + GEO_CONSUMER)
        self.assertNotEqual(as_geo.to_rgba8(), as_volume.to_rgba8())
        size2, _, _ = _render(COPY + RENDER_G1)
        size3, _, _ = _render(COPY + BIG_COPY + RENDER_G2)
        self.assertNotEqual(size2.to_rgba8(), size3.to_rgba8())

    def test_distinct_named_geometry_buffers_stay_isolated(self):
        # Both geometry copies live in one render: writing the 3-atlas geo2 must
        # not resize or overwrite the size-2 geo1, and each name keeps its own
        # atlas width.
        both_g1, seeds, before = _render(COPY + BIG_COPY + RENDER_G1)
        alone_g1, _, _ = _render(COPY + RENDER_G1)
        self.assertEqual(both_g1.to_rgba8(), alone_g1.to_rgba8())
        self.assertSurfacesUntouched(seeds, before)

        both_g2, _, _ = _render(COPY + BIG_COPY + RENDER_G2)
        alone_g2, _, _ = _render(BIG_COPY + RENDER_G2)
        self.assertEqual(both_g2.to_rgba8(), alone_g2.to_rgba8())
        self.assertNotEqual(both_g1.to_rgba8(), both_g2.to_rgba8())

        probe2, _, _ = _render("read3d(tex3d: probe, geo: probe)." + GEO_CONSUMER, seeds={"probe": _ramp_atlas(2)})
        probe3, _, _ = _render("read3d(tex3d: probe, geo: probe)." + GEO_CONSUMER, seeds={"probe": _ramp_atlas(3)})
        width_g1, _, _ = _render(COPY + BIG_COPY + WIDTH_PROBE_G1)
        width_g2, _, _ = _render(COPY + BIG_COPY + WIDTH_PROBE_G2)
        self.assertEqual(width_g1.to_rgba8(), probe2.to_rgba8())
        self.assertEqual(width_g2.to_rgba8(), probe3.to_rgba8())

    def test_copied_buffers_report_their_original_atlas_size(self):
        # Metadata, not just pixels: read3d derives `volumeSize` from the read
        # buffer's own width, and a volume-renderer inherits it. So a size-2
        # and a size-3 buffer of identical texel data still render differently.
        # After the size-2 sources are rebound to size 3, vol1/geo1 must still
        # report size 2, and the rebound source must really now report size 3.
        same_data = "read3d(tex3d: vol1, geo: geo1)." + GEO_CONSUMER
        size2, _, _ = _render(COPY + same_data)
        probe2, _, _ = _render("read3d(tex3d: probe, geo: probe)." + GEO_CONSUMER, seeds={"probe": _ramp_atlas(2)})
        probe3, _, _ = _render("read3d(tex3d: probe, geo: probe)." + GEO_CONSUMER, seeds={"probe": _ramp_atlas(3)})
        self.assertNotEqual(probe2.to_rgba8(), probe3.to_rgba8())

        copied, _, _ = _render(COPY + OVERWRITE + same_data)
        self.assertEqual(copied.to_rgba8(), size2.to_rgba8())
        self.assertNotEqual(copied.to_rgba8(), probe3.to_rgba8())

        rebound, _, _ = _render(COPY + OVERWRITE + "read3d(tex3d: vol0, geo: geoBig)." + GEO_CONSUMER)
        original, _, _ = _render(COPY + "read3d(tex3d: vol0, geo: geo0)." + GEO_CONSUMER)
        self.assertNotEqual(rebound.to_rgba8(), original.to_rgba8())

    def test_read_metadata_size_survives_the_source_rebind(self):
        # `volumeSize` is metadata derived from the read volume's own atlas
        # width, and renderLandscape3d consumes it, so a size-2 and size-3
        # volume of the same texels render differently. A copy taken from the
        # size-2 volume must keep reporting size 2 after that source name is
        # rebound to the size-3 volume.
        seeds = {"v2": _ramp_atlas(2), "v3": _ramp_atlas(3), "g": _ramp_atlas(2)}
        read2 = "read3d(tex3d: v2, geo: g)." + GEO_CONSUMER
        read3 = "read3d(tex3d: v3, geo: g)." + GEO_CONSUMER
        size2_ref, _, _ = _render(read2, seeds=dict(seeds))
        size3_ref, _, _ = _render(read3, seeds=dict(seeds))
        self.assertNotEqual(size2_ref.to_rgba8(), size3_ref.to_rgba8())

        copy = "read3d(tex3d: v2, geo: g).write3d(cv, cg)\n"
        rebound = copy + "read3d(tex3d: v3, geo: g).write3d(v2, g)\n"
        after = _render(rebound + "read3d(tex3d: cv, geo: cg)." + GEO_CONSUMER, seeds=dict(seeds))[0]
        self.assertEqual(after.to_rgba8(), size2_ref.to_rgba8())
        rebound_source = _render(rebound + "read3d(tex3d: v2, geo: g)." + GEO_CONSUMER, seeds=dict(seeds))[0]
        self.assertEqual(rebound_source.to_rgba8(), size3_ref.to_rgba8())

    def test_geometry_copies_survive_a_later_source_rebind(self):
        # geo1 and geo2 are both copied first; only then is geo0 (a third
        # buffer's worth of atlas) cleared. Neither copy may move or resize.
        both, seeds, before = _render(COPY + BIG_COPY + CLEAR + RENDER_G1)
        alone, _, _ = _render(COPY + RENDER_G1)
        self.assertEqual(both.to_rgba8(), alone.to_rgba8())
        both2, _, _ = _render(COPY + BIG_COPY + CLEAR + RENDER_G2)
        alone2, _, _ = _render(BIG_COPY + RENDER_G2)
        self.assertEqual(both2.to_rgba8(), alone2.to_rgba8())
        self.assertSurfacesUntouched(seeds, before)

    def test_copy_is_a_stable_compiled_chain(self):
        plan = compile_dsl(SEARCH + COPY + OVERWRITE + RENDER_V1, _meta()["effects"])
        steps = [step for chain in plan["chains"] for step in chain["steps"]]
        self.assertEqual(
            [s["kind"] for s in steps],
            ["read3d", "write3d", "read3d", "write3d", "read3d", "effect", "write"],
        )
        self.assertEqual((steps[1]["volume"], steps[1]["geometry"]), ("vol1", "geo1"))

    def test_distinct_named_buffers_stay_isolated(self):
        # Both copies live in one render: writing the 3-atlas vol2 must not
        # disturb the size-2 vol1, and each name renders as its own copy.
        both_v1, seeds, before = _render(COPY + BIG_COPY + RENDER_V1)
        alone_v1, _, _ = _render(COPY + RENDER_V1)
        self.assertEqual(both_v1.to_rgba8(), alone_v1.to_rgba8())
        self.assertSurfacesUntouched(seeds, before)

        both_v2, _, _ = _render(COPY + BIG_COPY + RENDER_V2)
        alone_v2, _, _ = _render(BIG_COPY + RENDER_V2)
        self.assertEqual(both_v2.to_rgba8(), alone_v2.to_rgba8())
        # Two sizes really are in play: vol1 and vol2 do not render alike.
        self.assertNotEqual(both_v1.to_rgba8(), both_v2.to_rgba8())


if __name__ == "__main__":
    unittest.main()
