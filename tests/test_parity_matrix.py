"""Binding-rule coverage for the GAP-011 parameter matrix, plus the GAP-013
weekly-gate sample that renders recorded matrix cases against the pinned
oracle."""

import importlib.util
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

try:
    import pytest
except ImportError:  # a pytest-less interpreter still runs this file under unittest
    pytest = None

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

# The port package is normally installed (`pip install -e .[dev]`), but the
# card's `python3 -m unittest` must also work from a bare checkout with no
# network: put the in-tree source on the path when the import fails, since the
# matrix harness re-execs the interpreter and would otherwise try to provision
# a venv it cannot download.
try:
    import noisemaker_cpu  # noqa: F401
except ImportError:
    sys.path.insert(0, os.path.join(_ROOT, "src"))


def _values(pname, spec, ospec=None):
    return _pmx._matrix_values(pname, spec, ospec or {})


# ---------------------------------------------------------------------------
# pytest-less fallback: this file's cases are plain functions plus the
# `tmp_path`/`monkeypatch` fixtures and the `parametrize`/`skipif` marks, so a
# small shim plus a `load_tests` hook runs the identical bodies under
# `python3 -m unittest tests.test_parity_matrix`. Under pytest none of this
# block is defined and the real fixtures and marks apply.
if pytest is None:

    class _Mark:
        def __init__(self, name):
            self.name = name

        def __getattr__(self, name):
            return _Mark(name)

        def __call__(self, *args, **kwargs):
            def _decorate(target):
                return _record(target, self.name, args, kwargs)

            if not args and not kwargs:
                return _decorate
            if len(args) == 1 and callable(args[0]) and not kwargs:
                return _record(args[0], self.name, (), {})
            return _decorate

    def _record(target, name, args, kwargs):
        target._marks = getattr(target, "_marks", []) + [(name, args, kwargs)]
        return target

    class _Raises:
        def __init__(self, expected, match=None):
            self.expected, self.match = expected, match

        def __enter__(self):
            return self

        def __exit__(self, kind, value, trace):
            assert kind is not None, f"{self.expected.__name__} not raised"
            assert issubclass(kind, self.expected), kind
            if self.match is not None:
                assert self.match in str(value), str(value)
            return True

    class _MonkeyPatch:
        def __init__(self):
            self._undo = []

        def setattr(self, target, name, value):
            self._undo.append((target, name, getattr(target, name), False))
            setattr(target, name, value)

        def setenv(self, name, value):
            self._undo.append((os.environ, name, os.environ.get(name), True))
            os.environ[name] = value

        def delenv(self, name, raising=True):
            assert not raising or name in os.environ, name
            self._undo.append((os.environ, name, os.environ.get(name), True))
            os.environ.pop(name, None)

        def undo(self):
            for target, name, value, is_env in reversed(self._undo):
                if is_env:
                    if value is None:
                        os.environ.pop(name, None)
                    else:
                        os.environ[name] = value
                else:
                    setattr(target, name, value)

    _FIXTURES = {}

    def _fixture(target=None, **kwargs):
        if target is None:
            return _fixture

        def _provide():
            made = target()
            if inspect.isgenerator(made):
                yield next(made), lambda: next(made, None)
            else:
                yield made, lambda: None

        _FIXTURES[target.__name__] = _provide
        return target

    _shim = type(sys)("pytest")
    _shim.mark = _Mark("mark")
    _shim.fixture = _fixture
    _shim.raises = _Raises
    _shim.fail = lambda message="", pytrace=True: (_ for _ in ()).throw(AssertionError(message))
    pytest = _shim
    # scripts/parity-matrix's bootstrap probes `import pytest` to decide whether
    # this interpreter already has the full runtime; register the shim so the
    # probe answers for the same interpreter the tests are running in.
    sys.modules["pytest"] = _shim

    def _skip_conditions(marks):
        # pytest's skipif skips when its first argument (a bool or a callable
        # returning one) is true; the reason lives in the keyword, not args.
        return [
            (
                bool(a[0]() if callable(a[0]) else a[0]) if a else True,
                _kw.get("reason") or "marked skipif",
            )
            for n, a, _kw in marks
            if n == "skipif"
        ]

    def test_pytest_less_shim_applies_noarg_fixture_and_marks_to_real_cases():
        events = []

        @pytest.fixture()
        def probe_fixture():
            events.append("setup")
            yield 41
            events.append("teardown")

        @pytest.mark.parametrize("arg", [1])
        @pytest.mark.slow()
        @pytest.mark.alpha
        def test_probe_case(probe_fixture, arg):
            events.append(("body", probe_fixture, arg))
            assert probe_fixture == 41
            assert arg == 1

        try:
            assert "probe_fixture" in _FIXTURES
            recorded = [(name, args, kwargs) for name, args, kwargs in test_probe_case._marks]
            assert ("slow", (), {}) in recorded
            assert ("alpha", (), {}) in recorded
            assert ("parametrize", ("arg", [1]), {}) in recorded
            _run_case(test_probe_case, arg=1)
            assert events == ["setup", ("body", 41, 1), "teardown"]
        finally:
            _FIXTURES.pop("probe_fixture", None)

    def test_pytest_less_shim_records_skipif_condition_and_keyword_reason():
        @pytest.mark.skipif(True, reason="unconditional")
        @pytest.mark.skipif(False, reason="runs")
        @pytest.mark.skipif(lambda: True, reason="lazy")
        def probe_skips():
            pass

        conditions = _skip_conditions(probe_skips._marks)
        # Decorators apply bottom-up, so marks record in reverse source order;
        # every condition and keyword reason must survive.
        assert conditions == [(True, "lazy"), (False, "runs"), (True, "unconditional")]
        # A skipif with no reason keeps the default label instead of dropping.
        assert _skip_conditions(_record(lambda: None, "skipif", (True,), {})._marks) == [(True, "marked skipif")]
        # The recorded mark on the real oracle case is honoured: skipped when
        # its prerequisites are missing, so it must not silently run without them.
        oracle_case = [(n, a, kw) for n, a, kw in globals()["test_sampled_parameter_matrix_matches_the_pinned_oracle_byte_exact"]._marks
                       if n == "skipif"]
        assert oracle_case, "oracle case lost its skipif mark"
        condition, reason = _skip_conditions(oracle_case)[0]
        assert reason == "JS oracle (node + noisemaker-cpu) not available"
        assert condition == (not (shutil.which("node") and os.path.exists(os.path.join(CPU_DIR, "bin", "noisemaker-cpu.js"))))


_loader = SourceFileLoader("_parity_matrix_test_module", os.path.join(_ROOT, "scripts", "parity-matrix"))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
_pmx = importlib.util.module_from_spec(_spec)
_loader.exec_module(_pmx)


def _run_case(fn, **supplied):
    """Call one case with its fixtures materialized and undone afterwards."""
    teardowns, kwargs = [], {}
    for name in inspect.signature(fn).parameters:
        if name in supplied:
            kwargs[name] = supplied[name]
            continue
        if name == "tmp_path":
            tmp = Path(tempfile.mkdtemp(prefix="nm-parity-"))
            teardowns.append(lambda: shutil.rmtree(tmp, ignore_errors=True))
            kwargs[name] = tmp
        elif name == "monkeypatch":
            patch = _MonkeyPatch()
            teardowns.append(patch.undo)
            kwargs[name] = patch
        else:
            made = _FIXTURES[name]()
            value, finish = next(made)
            teardowns.append(finish)
            kwargs[name] = value
    try:
        fn(**kwargs)
    finally:
        for finish in reversed(teardowns):
            finish()


def _make_test(fn, index=None, params=None):
    def case(_self):
        supplied = {}
        if params is not None:
            given = next(a for name, a, _kw in getattr(fn, "_marks") if name == "parametrize")
            names = given[0] if isinstance(given[0], str) else tuple(given[0])
            values = given[1][index]
            supplied.update(zip((names,) if isinstance(names, str) else names, (values,) if isinstance(names, str) else values))
        _run_case(fn, **supplied)

    case.__name__ = fn.__name__ if index is None else f"{fn.__name__}_{index}"
    return case


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not inspect.isfunction(fn):
            continue
        marks = getattr(fn, "_marks", [])
        # Every skip condition and its reason: _skip_conditions is the single
        # implementation of pytest's skipif semantics (first argument truthy,
        # callable invoked, reason from the keyword).
        skips = _skip_conditions(marks)
        # unittest has no marker selection, so the fallback reproduces the push
        # gate's default selection (`-m "not slow"`): slow-marked cases are
        # deselected (not registered, like a pytest deselection that never
        # reports a skip) unless NOISEMAKER_PARITY_SLOW opts them back in.
        if any(n == "slow" for n, _a, _kw in marks) and not os.environ.get("NOISEMAKER_PARITY_SLOW"):
            continue
        parametrize = tuple(a for n, a, _kw in marks if n == "parametrize")
        assert len(parametrize) <= 1, f"{name}: one parametrize axis per case"
        variants = [None] if not parametrize else range(len(parametrize[0][1]))
        for index in variants:
            body = _make_test(fn, index, parametrize[0] if parametrize else None)
            for condition, reason in skips:
                body = unittest.skipIf(condition, reason)(body)
            cls = type(name if index is None else f"{name}_{index}", (unittest.TestCase,), {"test_case": body})
            suite.addTest(cls("test_case"))
    return suite


@pytest.mark.parametrize("name", ["iterationCount", "stateSize", "volumeSize"])
def test_resource_sizing_controls_do_not_create_variants(name):
    assert _values(name, {"type": "int", "default": 64, "min": 1, "max": 128}) == []


def test_build_matrix_excludes_resource_sizing_variants():
    effects = {"test/effect": {"params": {
        "iterationCount": {"type": "int", "min": 1, "max": 10},
        "stateSize": {"type": "int", "min": 64, "max": 2048},
        "volumeSize": {"type": "int", "min": 16, "max": 128},
        "alpha": {"type": "float", "min": 0, "max": 1},
    }}}
    cases = {"test/effect": ("effect", None, 8)}
    matrix = _pmx.build_matrix(effects, cases, {})
    assert [item["case"] for item in matrix] == ["test/effect#alpha@min", "test/effect#alpha@max"]


def test_summary_registers_declared_volume_case_variants():
    # A ":"-suffixed VOLUME_DSL_CASES id is a declared settings variant, an
    # executable case in its own right: the summary registers it under its
    # full id, so an explicit case-id argument renders and counts it, while
    # _build_cases keeps its one-case-per-effect-id contract for the
    # whole-catalog run and the parameter matrix.
    effects = _pmx._parity._meta()["effects"]
    base_cases = _pmx._ps._build_cases(effects)
    assert set(base_cases) == set(effects)
    cases = _pmx._ps._register_declared_variants(effects, dict(base_cases))
    variants = [case_id for case_id in cases if case_id not in effects]
    declared = [case_id for case_id, *_ in _pmx._ps._tp.VOLUME_DSL_CASES if case_id not in effects]
    assert sorted(variants) == sorted(declared)
    landscape = cases["render/renderLandscape3d:voxel"]
    assert landscape[0] == "dsl" and landscape[2] == 8
    assert "filtering: 1" in landscape[1]


def test_matrix_renders_every_case_at_8x8():
    effects = _pmx._parity._meta()["effects"]
    cases = _pmx.matrix_cases(effects)
    assert set(cases) == set(effects)
    assert {width for _kind, _payload, width in cases.values()} == {8}
    # The summary keeps its own 2x2 volume and loop chains; the matrix does not.
    assert _pmx._ps._build_cases(effects)["render/render3d"][2] == 2
    assert cases["render/render3d"][2] == 8


def test_oracle_record_binds_parameters_the_port_metadata_omits():
    # synth/remap's per-zone parameters live only in the oracle's records:
    # the union still binds them (both engines thread the uniform), while
    # surface-typed zone inputs stay excluded as resources.
    effects = {"synth/remap": {"params": {
        "zoneCount": {"type": "int", "min": 0, "max": 8},
    }}}
    records = {"synth/remap": {
        "zone0_count": {"type": "int", "default": 0, "min": 0, "max": 64},
        "zone0_alpha": {"type": "float", "default": 1, "min": 0, "max": 1},
        "zone0_bounds": {"type": "vec4", "default": [0, 0, 1, 1]},
        "zone0_tex": {"type": "surface"},
    }}
    cases = {"synth/remap": ("effect", None, 8)}
    matrix = _pmx.build_matrix(effects, cases, records)
    got = [item["case"] for item in matrix]
    assert "synth/remap#zone0_count@min" in got and "synth/remap#zone0_count@max" in got
    assert "synth/remap#zone0_alpha@min" in got and "synth/remap#zone0_alpha@max" in got
    assert "synth/remap#zone0_bounds@min" in got
    assert not [c for c in got if c.startswith("synth/remap#zone0_tex")]


def test_oracle_only_undocumented_types_bind_interiors():
    assert _values("zone0_v0", {}, {"type": "vec4", "default": [0, 0, 0, 0]}) == [
        ("min", [0, 0, 0, 0]),
        ("max", [1, 1, 1, 1]),
    ]
    assert _values("zone_count", {}, {"type": "int", "default": 5}) == [("min", 0), ("max", 6)]


def test_documented_min_max_bind_the_documented_bounds():
    spec = {"type": "float", "default": 0, "min": -1, "max": 1}
    assert _values("blacks", spec) == [("min", -1), ("max", 1)]


def test_generic_int_binds_zero_and_default_plus_one():
    spec = {"type": "int", "default": 3}
    assert _values("mode", spec) == [("min", 0), ("max", 4)]


def test_named_member_default_sizes_the_variant_by_its_index():
    # filter/channel and synth/osc2d spell their enum/member default as a
    # shared-enum member name ("channel.r", "oscType.sine"), so the int() the
    # matrix used to apply raises ValueError. The index the name stands for
    # sizes the variant instead: r is the 0th channel, sine the 0th oscType.
    assert _values("channel", {"type": "member", "default": "channel.r", "enum": "channel"}) == [
        ("min", 0),
        ("max", 1),
    ]
    assert _values("oscType", {"type": "member", "default": "oscType.sine", "enum": "oscType"}) == [
        ("min", 0),
        ("max", 1),
    ]
    # An empty inline choices dict is treated as absent, so the shared enum
    # still spells the name; a shared enum the port's bundle omits but the
    # oracle's record carries resolves the same way.
    assert _values("channel", {"type": "member", "default": "channel.r", "enum": "channel", "choices": {}}) == [
        ("min", 0),
        ("max", 1),
    ]
    assert _values("channel", {"type": "member", "default": "channel.r"}, {"enum": "channel"}) == [
        ("min", 0),
        ("max", 1),
    ]
    # A non-zero shared-enum member sizes past the 0th member, not at it:
    # SHARED_ENUMS["channel"] is r=0, g=1, b=2.
    assert _values("channel", {"type": "member", "default": "channel.b", "enum": "channel"}) == [
        ("min", 0),
        ("max", 3),
    ]
    # An unspellable default keeps the defaultless fallback rather than raising.
    assert _values("mode", {"type": "int", "default": "not-a-member"}) == [("min", 0), ("max", 1)]
    # A name default on a type _coerce passes through verbatim (palette) has no
    # index to resolve, so it takes the same fallback instead of raising.
    assert _values("index", {"type": "palette", "default": "palette.brushedMetal"}) == [("min", 0), ("max", 1)]


def test_last_member_default_stays_inside_the_declared_indexes():
    # The default may be the *last* declared member (channel.a is index 3), so
    # `base + 1` would bind index 4, which _coerce accepts as an out-of-enum
    # number while no member declares it. The pair clamps to the declared set.
    assert _values("channel", {"type": "member", "default": "channel.a", "enum": "channel"}) == [
        ("min", 0),
        ("max", 3),
    ]
    # A single-member enum has no interior pair to bind at all.
    assert _values("mode", {"type": "member", "default": "mode.only", "choices": {"only": 0}}) == [("min", 0)]


def test_member_variants_name_declared_indexes_for_any_numbering():
    # An enum whose indexes do not start at 0 has no 0th member: the emit must
    # name declared indexes only, and stay ordered. A `None` choice is a group
    # heading and declares no member.
    spec = {"type": "member", "default": "m.second", "choices": {"group": None, "first": 5, "second": 6, "third": 7}}
    assert _values("m", spec) == [("min", 5), ("max", 7)]
    assert _values("m", {"type": "member", "default": "m.first", "choices": {"group": None, "first": 5, "second": 6}}) == [
        ("min", 5),
        ("max", 6),
    ]
    # The shared-enum path has no inline choices, so it reaches the declared
    # clamp: a default below the first declared index (negative here) must not
    # bind the same member at both ends.
    assert _values("m", {"type": "member", "enum": "channel", "default": -5}) == [("min", 0), ("max", 1)]
    assert _values("channel", {"type": "member", "enum": "channel"}) == [("min", 0), ("max", 1)]
    # Inline choices take the direct numeric path: the bounds span the set.
    assert _values("m", {"type": "member", "choices": {"first": 5, "second": 6}}) == [
        ("min", 5),
        ("max", 6),
    ]
    assert _values("m", {"type": "member", "choices": {"first": 5, "second": 6, "third": 7}}) == [
        ("min", 5),
        ("max", 7),
    ]
    # A default sitting above every declared index still binds two distinct
    # declared members.
    assert _values("m", {"type": "member", "default": 99, "choices": {"first": 5, "second": 6, "third": 7}}) == [
        ("min", 5),
        ("max", 7),
    ]


def test_negative_int_default_without_bounds_does_not_invert_its_pair():
    # An int default below zero with no documented bound has no 0th index; the
    # pair must stay ordered rather than emitting min 0 > max -2.
    assert _values("offset", {"type": "int", "default": -3}) == [("min", -4), ("max", -2)]
    # A documented bound still wins over the default-derived fallback.
    assert _values("offset", {"type": "int", "default": -3, "min": -8, "max": -1}) == [("min", -8), ("max", -1)]


def test_every_catalog_member_variant_names_a_declared_index_and_stays_ordered():
    # The catalog-wide form of both fixes: for every enum/member parameter no
    # emitted bound may fall outside the declared index set, and no pair may be
    # inverted. This is the class of bug the two cases above pin.
    from noisemaker_cpu.renderer import _member_choices, _meta

    stray, inverted = [], []
    for eid, spec in _meta()["effects"].items():
        for pname, pspec in spec["params"].items():
            values = _values(pname, pspec, {})
            if len(values) != 2:
                continue
            low, high = values[0][1], values[1][1]
            # Only scalar numeric pairs are ordered; the vector pairs are
            # direction extremes (vec3 [1, 0, 0] vs [0, 0, 1]) by design.
            if isinstance(low, (int, float)) and isinstance(high, (int, float)) and not isinstance(low, bool):
                if low > high:
                    inverted.append((eid, pname, values))
            choices = _member_choices(pspec) if pspec.get("type") in ("enum", "member") else {}
            if choices and pspec.get("min") is None and pspec.get("max") is None:
                allowed = {int(item) for item in choices.values() if isinstance(item, (int, float))}
                for _label, value in values:
                    if isinstance(value, int) and not isinstance(value, bool) and value not in allowed:
                        stray.append((eid, pname, value, sorted(allowed)))
    assert stray == []
    assert inverted == []


def test_every_catalog_variant_binds_and_stays_inside_its_choice_set():
    # The invariant the matrix depends on for the whole catalog, not one case:
    # every (parameter, bound) the matrix emits must be a value _coerce accepts
    # on the port side, and a numeric enum/member variant must name a declared
    # member. This is what the old `int(dflt or 0)` broke: it raised before any
    # variant existed.
    effects = _pmx._parity._meta()["effects"]
    from noisemaker_cpu.renderer import _coerce

    unbound, stray = [], []
    for eid, spec in effects.items():
        for pname, pspec in spec["params"].items():
            values = _values(pname, pspec, {})
            for label, value in values:
                try:
                    _coerce(pspec, value, pname)
                except Exception as exc:  # noqa: BLE001 - any rejection is the bug
                    unbound.append((eid, pname, label, value, repr(exc)))
            choices = pspec.get("choices")
            if pspec.get("type") not in ("enum", "member") or not isinstance(choices, dict) or not choices:
                continue
            declared = {int(item) for item in choices.values() if isinstance(item, (int, float))}
            for label, value in values:
                if value not in declared:
                    stray.append((eid, pname, label, value, sorted(declared)))
    assert unbound == []
    assert stray == []


def test_every_named_default_in_the_catalog_sizes_a_variant():
    # The catalog invariant behind the case above: no declared name default may
    # take the matrix down while it builds the whole-catalog case list.
    effects = _pmx._parity._meta()["effects"]
    named = sorted(
        (eid, pname)
        for eid, spec in effects.items()
        for pname, pspec in spec["params"].items()
        if isinstance(pspec.get("default"), str) and pspec.get("type") in ("int", "enum", "member", "palette")
    )
    assert named == [
        ("filter/channel", "channel"),
        ("filter/palette", "index"),
        ("filter3d/palette3d", "index"),
        ("synth/osc2d", "oscType"),
    ]
    for eid, pname in named:
        spec = effects[eid]["params"][pname]
        values = _values(pname, spec, {})
        assert values, (eid, pname)
        assert all(isinstance(value, int) for _label, value in values), (eid, pname, values)


def _cache_entry(**over):
    entry = {
        "case": "synth/test#mode@max",
        "kind": "effect",
        "eid": "synth/test",
        "params": {"mode": 4},
        "payload": None,
    }
    entry.update(over)
    return entry


def test_oracle_cache_key_binds_the_case_definition():
    # The same case id at a different bound value must not share a cache key:
    # a stale hit would feed the wrong oracle surface into the comparison.
    assert _pmx._oracle_cache_key(_cache_entry()) == _pmx._oracle_cache_key(_cache_entry())
    assert _pmx._oracle_cache_key(_cache_entry()) != _pmx._oracle_cache_key(_cache_entry(params={"mode": 3}))
    assert _pmx._oracle_cache_key(_cache_entry()) != _pmx._oracle_cache_key(_cache_entry(eid="synth/other"))
    # The render width is part of the oracle inputs: a summary width override
    # (filter/glyphMap at 64) must never hit an 8x8 oracle render's key.
    assert _pmx._oracle_cache_key(_cache_entry()) != _pmx._oracle_cache_key(_cache_entry(width=64))
    # The case-id label alone never moves the key: identical oracle inputs
    # (same effect id, same bindings) are the same oracle render.
    assert _pmx._oracle_cache_key(_cache_entry()) == _pmx._oracle_cache_key(_cache_entry(case="renamed#mode@max"))


def test_oracle_cache_key_binds_the_spliced_program_text():
    # A graph case's oracle render is the final spliced DSL text, so the key
    # must change when the text changes even if the payload label is equal.
    def _fake_splice(program, func, pname, value):
        return f"{program}|{func}:{pname}={value}"

    real_splice = _pmx.splice_bindings
    _pmx.splice_bindings = _fake_splice
    try:
        bound = _pmx._oracle_cache_key(
            _cache_entry(kind="graph", eid="filter/grade", payload="a().b().write(o0)", params={"blacks": 1})
        )
        other = _pmx._oracle_cache_key(
            _cache_entry(kind="graph", eid="filter/grade", payload="a().b().write(o0)", params={"blacks": 0})
        )
        assert bound != other
    finally:
        _pmx.splice_bindings = real_splice


def test_oracle_cache_corrupt_or_missing_entry_falls_back(tmp_path):
    from noisemaker_cpu.png import encode_png
    from noisemaker_cpu.surface import Surface

    good = tmp_path / "good.png"
    good.write_bytes(encode_png(Surface(2, 2)))
    assert _pmx._load_oracle_cache(str(good)) is not None

    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png")
    assert _pmx._load_oracle_cache(str(bad)) is None

    assert _pmx._load_oracle_cache(str(tmp_path / "missing.png")) is None


def test_port_cache_key_binds_engine_and_case():
    assert _pmx._port_cache_key(_cache_entry()) == _pmx._port_cache_key(_cache_entry())
    assert _pmx._port_cache_key(_cache_entry()) != _pmx._port_cache_key(_cache_entry(params={"mode": 3}))
    digest = _pmx._port_inputs_digest()
    assert len(digest) == 40
    assert digest == _pmx._port_inputs_digest()


def test_port_cache_roundtrip(tmp_path):
    raw = bytes(range(256))
    path = tmp_path / "case.rgba"
    path.write_bytes(raw)
    wrapped = _pmx._CachedRGBA(path.read_bytes())
    assert wrapped.to_rgba8() == raw


def test_resume_requires_matching_source_fingerprint(tmp_path):
    path = tmp_path / "verdicts.log"
    path.write_text("EXACT test/effect#alpha@min\n")
    with pytest.raises(ValueError, match="source fingerprint"):
        _pmx._read_resume_log(str(path), "current", {"test/effect#alpha@min"})
    path.write_text("PARITY-INPUTS previous\nEXACT test/effect#alpha@min\n")
    with pytest.raises(ValueError, match="source fingerprint"):
        _pmx._read_resume_log(str(path), "current", {"test/effect#alpha@min"})
    path.write_text("PARITY-INPUTS current\nEXACT test/effect#alpha@min\n")
    assert _pmx._read_resume_log(str(path), "current", {"test/effect#alpha@min"}) == {
        "test/effect#alpha@min": "EXACT test/effect#alpha@min"
    }


def test_resume_fingerprint_binds_case_definition(monkeypatch):
    monkeypatch.setattr(_pmx._parity, "_cpu_revision", lambda: {"cpuHead": "pinned"})
    base = _cache_entry()
    changed = _cache_entry(params={"mode": 3})
    assert _pmx._resume_fingerprint([base]) == _pmx._resume_fingerprint([base])
    assert _pmx._resume_fingerprint([base]) != _pmx._resume_fingerprint([changed])


# ---------------------------------------------------------------------------
# GAP-013: an executable gate renders the parameter matrix against the pinned
# oracle. The recorded sample binds the two filters that historically diverged
# at parameter extremes (filter/spookyTicker, filter/osd) plus one effect of
# every catalog family, chosen so the whole sample renders well inside the
# weekly gate's budget. The guard test below runs in the push gate and keeps
# the recorded sample aligned with the catalog; the oracle test runs only in
# the weekly full gate (`pytest -q -ra`).
_MATRIX_SAMPLE = (
    "filter/spookyTicker",
    "filter/osd",
    "classicNoisedeck/colorLab",
    "filter3d/palette3d",
    "mixer/alphaMask",
    "points/attractor",
    "render/loopEnd",
    "synth/roll",
    "synth3d/heightmap3d",
)
_MATRIX_SUBPROCESS_TIMEOUT = 540  # ~8x the observed wall clock for the sample


def test_recorded_matrix_sample_covers_every_family_and_the_prior_divergers():
    effects = _pmx._parity._meta()["effects"]
    families = {eid.split("/")[0] for eid in effects}
    assert {eid.split("/")[0] for eid in _MATRIX_SAMPLE} == families
    assert len(_MATRIX_SAMPLE) == len(set(_MATRIX_SAMPLE))
    unknown = [eid for eid in _MATRIX_SAMPLE if eid not in effects]
    assert unknown == []
    assert "filter/spookyTicker" in _MATRIX_SAMPLE
    assert "filter/osd" in _MATRIX_SAMPLE


def test_recorded_matrix_sample_binds_parameter_variants():
    # Every sampled effect must actually reach the matrix: an effect id the
    # catalog lists but whose case the matrix cannot build would silently
    # shrink the rendered sample. This guard uses the port's own parameter
    # metadata so it can run in the push gate without the oracle; the oracle
    # run below re-derives the union with the pinned oracle's records.
    effects = _pmx._parity._meta()["effects"]
    cases = _pmx.matrix_cases(effects)
    matrix = _pmx.build_matrix(effects, cases, {}, set(_MATRIX_SAMPLE))
    assert [entry["case"] for entry in matrix if entry.get("kind") == "missing"] == []
    assert len({entry["case"] for entry in matrix}) >= len(_MATRIX_SAMPLE)


def test_matrix_cache_defaults_follow_the_oracle_cache_root(monkeypatch, tmp_path):
    monkeypatch.delenv("NOISEMAKER_ORACLE_CACHE", raising=False)
    assert _pmx._cache_defaults(None, None) == (None, None)
    root = str(tmp_path / "cache")
    monkeypatch.setenv("NOISEMAKER_ORACLE_CACHE", root)
    assert _pmx._cache_defaults(None, None) == (
        os.path.join(root, "matrix-oracle"),
        os.path.join(root, "matrix-port"),
    )
    assert _pmx._cache_defaults("/explicit/oracle", "/explicit/port") == ("/explicit/oracle", "/explicit/port")


def test_parity_runtime_bootstrap_is_a_noop_when_the_runtime_imports():
    # The test interpreter has numpy and the port package, so ensure_runtime
    # must return without re-exec or provisioning.
    assert _pmx._boot.ensure_runtime(_ROOT) is None


@pytest.mark.slow
def test_venv_bootstrap_installs_the_checkout(tmp_path):
    python = _pmx._boot.ensure_venv(_ROOT, str(tmp_path / "venv"))
    run = subprocess.run(
        [python, "-c", "import numpy, noisemaker_cpu; print('runtime-ok')"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stderr[-400:]
    assert "runtime-ok" in run.stdout


CPU_DIR = os.environ.get("NOISEMAKER_CPU_DIR") or os.path.normpath(
    os.path.join(_ROOT, "..", "noisemaker-for-cpu")
)


@pytest.fixture()
def _restore_oracle_globals():
    # ensure_oracle rebinds the parity harness module's oracle globals; give
    # every resolution test its import-time values back.
    saved = (_pmx._parity.CPU_DIR, _pmx._parity.CLI)
    yield
    _pmx._parity.CPU_DIR, _pmx._parity.CLI = saved


def _pin_fixture_repo(tmp_path, name="oracle-fixture", marker="pinned\n"):
    """A tiny git repository standing in for the pinned oracle."""
    import subprocess as sp

    repo = tmp_path / name
    repo.mkdir()
    run = lambda *cmd: sp.run(cmd, check=True, capture_output=True, text=True, cwd=repo)  # noqa: E731
    run("git", "init", "-q", ".")
    (repo / "marker.txt").write_text(marker, encoding="utf-8")
    run("git", "add", "marker.txt")
    run("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "pin")
    rev = run("git", "rev-parse", "HEAD").stdout.strip()
    tree = run("git", "rev-parse", "HEAD^{tree}").stdout.strip()
    return repo, rev, tree


def test_parity_oracle_env_wins(tmp_path, monkeypatch, _restore_oracle_globals):
    before = (_pmx._parity.CPU_DIR, _pmx._parity.CLI)
    monkeypatch.setenv("NOISEMAKER_CPU_DIR", str(tmp_path / "explicit"))
    _pmx._parity.ensure_oracle(url=f"file://{tmp_path / 'nowhere'}")
    assert not (tmp_path / "cache").exists()
    resolved = (_pmx._parity.CPU_DIR, _pmx._parity.CLI)
    assert resolved == before


def test_parity_oracle_provisions_the_pinned_clone(tmp_path, monkeypatch, _restore_oracle_globals):
    repo, rev, tree = _pin_fixture_repo(tmp_path)
    monkeypatch.setattr(_pmx._parity, "_pinned_oracle_pin", lambda: (rev, tree))
    monkeypatch.delenv("NOISEMAKER_CPU_DIR", raising=False)
    monkeypatch.setenv("NOISEMAKER_ORACLE_CACHE", str(tmp_path / "cache"))
    _pmx._parity.ensure_oracle(url=f"file://{repo}")
    resolved = _pmx._parity.CPU_DIR
    assert resolved == str(tmp_path / "cache" / "cpu-oracle-py" / rev)
    assert _pmx._parity._git_head_and_tree(resolved) == (rev, tree)
    resolved_cli = _pmx._parity.CLI
    assert resolved_cli == os.path.join(resolved, "bin", "noisemaker-cpu.js")
    # A second resolution reuses the verified clone instead of re-fetching.
    _pmx._parity.ensure_oracle(url=f"file://{repo}")
    reused = _pmx._parity.CPU_DIR
    assert reused == resolved


def test_parity_oracle_rejects_an_unpinned_sibling(tmp_path, monkeypatch, _restore_oracle_globals):
    repo, rev, tree = _pin_fixture_repo(tmp_path)
    # A second checkout sitting at a different revision than the pin.
    other, _other_rev, _other_tree = _pin_fixture_repo(tmp_path, name="other-oracle", marker="other\n")
    monkeypatch.setattr(_pmx._parity, "_pinned_oracle_pin", lambda: (rev, tree))
    monkeypatch.delenv("NOISEMAKER_CPU_DIR", raising=False)
    monkeypatch.setenv("NOISEMAKER_ORACLE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(_pmx._parity, "CPU_DIR", str(other))
    monkeypatch.setattr(_pmx._parity, "CLI", os.path.join(str(other), "bin", "noisemaker-cpu.js"))
    _pmx._parity.ensure_oracle(url=f"file://{repo}")
    resolved = _pmx._parity.CPU_DIR
    assert resolved == str(tmp_path / "cache" / "cpu-oracle-py" / rev)
    assert _pmx._parity._git_head_and_tree(resolved) == (rev, tree)


def test_parity_oracle_reuses_a_sibling_at_the_pin(tmp_path, monkeypatch, _restore_oracle_globals):
    repo, rev, tree = _pin_fixture_repo(tmp_path)
    monkeypatch.setattr(_pmx._parity, "_pinned_oracle_pin", lambda: (rev, tree))
    monkeypatch.delenv("NOISEMAKER_CPU_DIR", raising=False)
    monkeypatch.setattr(_pmx._parity, "CPU_DIR", str(repo))
    monkeypatch.setattr(_pmx._parity, "CLI", os.path.join(str(repo), "bin", "noisemaker-cpu.js"))
    _pmx._parity.ensure_oracle(url=f"file://{tmp_path / 'nowhere'}")
    kept = _pmx._parity.CPU_DIR
    assert kept == str(repo)


@pytest.mark.oracle
@pytest.mark.slow
@pytest.mark.skipif(
    not (shutil.which("node") and os.path.exists(os.path.join(CPU_DIR, "bin", "noisemaker-cpu.js"))),
    reason="JS oracle (node + noisemaker-cpu) not available",
)
def test_sampled_parameter_matrix_matches_the_pinned_oracle_byte_exact():
    """Run scripts/parity-matrix --only over the recorded sample and require
    an exact (byte-identical) verdict for every sampled case."""
    result = subprocess.run(
        [sys.executable, os.path.join(_ROOT, "scripts", "parity-matrix"), "--only", ",".join(_MATRIX_SAMPLE)],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        timeout=_MATRIX_SUBPROCESS_TIMEOUT,
    )
    verdicts = {
        line.split()[1]: line
        for line in result.stdout.splitlines()
        if line.startswith(("EXACT ", "FAIL "))
    }
    summary = next((line for line in result.stdout.splitlines() if line.startswith("PARITY-SUMMARY ")), None)
    assert summary is not None, (
        f"matrix produced no summary (exit {result.returncode})\n"
        f"stdout:\n{result.stdout[-4000:]}\nstderr:\n{result.stderr[-2000:]}"
    )
    counts = json.loads(summary[len("PARITY-SUMMARY "):])
    assert counts["expected"] == counts["executed"] == counts["exact"] > 0, counts
    assert counts["fail"] == counts["near"] == counts["defer"] == counts["skip"] == counts["missing"] == 0, counts
    assert result.returncode == 0, (
        f"matrix exited {result.returncode}\n"
        f"stderr:\n{result.stderr[-2000:]}"
    )
    failures = [text for text in verdicts.values() if text.startswith("FAIL ")]
    assert not failures, failures[:8]
    assert len(verdicts) == counts["expected"], counts
