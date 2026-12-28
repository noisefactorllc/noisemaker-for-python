"""Immutable, edition-specific 1.x shader supply for `shaders 1`, `shaders 1.0`,
and `shaders 1.0.353` pragmas.

Loads content-addressed effect definitions and transpiled Python kernels from
`src/noisemaker_cpu/legacy_1x/` (built directly from pinned upstream 1.x
releases), with zero dependency on the rolling 2.x bundle.
"""

from __future__ import annotations

import contextlib
import contextvars
import copy
import json
import os
import re

from .kernel_loader import KernelCache

SHADERS_PRAGMA_RE = re.compile(r"^1(?:\.(?:0|[1-9][0-9]*)){0,2}$")
_CURRENT_EDITION: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "noisemaker_cpu_legacy_1x_edition", default=None
)
_ARCHIVES: dict[str, dict] = {}
_BUNDLED_EDITIONS: dict[tuple[str, str], dict] = {}


def parse_pragma(version: str) -> dict:
    if not isinstance(version, str) or not SHADERS_PRAGMA_RE.match(version):
        raise ValueError(f"Invalid shaders pragma version {version!r}: expected 1, 1.0, or 1.0.353")
    parts = version.split(".")
    precision = "major" if len(parts) == 1 else ("minor" if len(parts) == 2 else "patch")
    return {"version": version, "precision": precision, "path_segment": f"/{version}/"}


def archive_dir() -> str:
    return os.environ.get("NOISEMAKER_LEGACY_1X_DIR") or os.path.join(os.path.dirname(__file__), "legacy_1x")


def _load_archive(directory: str | None = None) -> dict:
    directory = archive_dir() if directory is None else directory
    if directory in _ARCHIVES:
        return _ARCHIVES[directory]
    with open(os.path.join(directory, "editions.json"), encoding="utf-8-sig") as f:
        editions_doc = json.load(f)
    with open(os.path.join(directory, "catalog.json"), encoding="utf-8-sig") as f:
        catalog_doc = json.load(f)
    archive = {
        "line_map": editions_doc["lineMap"],
        "editions": editions_doc["editions"],
        "catalog": catalog_doc,
        "kernels_dir": os.path.join(directory, "kernels"),
    }
    _ARCHIVES[directory] = archive
    return archive


def bundled_releases(directory: str | None = None) -> dict[str, str]:
    return _load_archive(directory)["line_map"]


def load_bundled_edition(resolved_version: str, directory: str | None = None) -> dict | None:
    directory = archive_dir() if directory is None else directory
    cache_key = (directory, resolved_version)
    if cache_key in _BUNDLED_EDITIONS:
        return _BUNDLED_EDITIONS[cache_key]
    archive = _load_archive(directory)
    spec = archive["editions"].get(resolved_version)
    if spec is None:
        return None
    catalog = archive["catalog"]
    effects = {}
    for eid, digest in spec["effects"].items():
        rec = catalog.get(digest)
        if rec is None:
            raise KeyError(f"missing legacy 1.x catalog entry {digest} for {resolved_version} {eid}")
        effects[eid] = copy.deepcopy(rec)
    kernels_dir = archive["kernels_dir"]
    kernel_files = {key: os.path.join(kernels_dir, f"{digest}.py") for key, digest in spec["kernels"].items()}
    meta = {
        "provenance": {
            "version": spec["version"],
            "revision": spec["revision"],
            "sourceManifestDigest": spec["sourceManifestDigest"],
        },
        "effects": effects,
    }
    edition = {
        "resolved_version": spec["version"],
        "revision": spec["revision"],
        "source_manifest_digest": spec["sourceManifestDigest"],
        "meta": meta,
        "effects": effects,
        "kernel_files": kernel_files,
        "kernel_cache": KernelCache(),
    }
    _BUNDLED_EDITIONS[cache_key] = edition
    return edition


def default_provider(version: str, _parsed: dict) -> dict | None:
    resolved = bundled_releases().get(version)
    if not resolved:
        return None
    return load_bundled_edition(resolved)


_DEFAULT = object()


def resolve(version: str, *, provider=_DEFAULT) -> dict | None:
    parsed = parse_pragma(version)
    active = default_provider if provider is _DEFAULT else provider
    if active is None or active is False:
        return None
    if callable(active):
        supplied = active(version, parsed)
    elif isinstance(active, dict):
        supplied = active.get(version, active.get("*"))
    else:
        supplied = None
    if not isinstance(supplied, dict) or not isinstance(supplied.get("effects"), dict):
        return None
    resolved_version = supplied.get("resolved_version") or version
    meta = supplied.get("meta") if isinstance(supplied.get("meta"), dict) else {"effects": supplied["effects"]}
    return {
        "requested_version": version,
        "resolved_version": resolved_version,
        "revision": supplied.get("revision"),
        "source_manifest_digest": supplied.get("source_manifest_digest"),
        "precision": parsed["precision"],
        "meta": meta,
        "effects": supplied["effects"],
        "kernel_files": supplied.get("kernel_files"),
        "kernels": supplied.get("kernels"),
        "kernel_cache": supplied.get("kernel_cache") or KernelCache(),
    }


def current_edition() -> dict | None:
    return _CURRENT_EDITION.get()


@contextlib.contextmanager
def with_edition(edition: dict | None):
    token = _CURRENT_EDITION.set(edition)
    try:
        yield
    finally:
        _CURRENT_EDITION.reset(token)
