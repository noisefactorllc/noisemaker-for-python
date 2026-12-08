"""Portable effect format admission and normalization helpers."""

from __future__ import annotations

SUPPORTED_PORTABLE_FORMAT = "noisemaker-portable-effect"
SUPPORTED_PORTABLE_VERSIONS = (2,)


def assert_supported_portable_definition(definition, effect_id: str = "<effect>"):
    """Validate that a Portable effect package declares a supported format and version.

    Legacy non-portable definitions omitting ``format`` pass through unchanged
    regardless of any unrelated ``version`` metadata.
    """
    if not isinstance(definition, dict):
        raise TypeError(f"{effect_id}: effect definition must be a mapping")
    if "format" not in definition:
        return definition
    fmt = definition.get("format")
    version = definition.get("version")
    if fmt != SUPPORTED_PORTABLE_FORMAT:
        raise ValueError(f"{effect_id}: unsupported portable format {fmt!r}")
    if isinstance(version, bool) or not isinstance(version, int) or version not in SUPPORTED_PORTABLE_VERSIONS:
        supported = ", ".join(str(v) for v in SUPPORTED_PORTABLE_VERSIONS)
        raise ValueError(f"{effect_id}: unsupported portable format version {version!r} (supported: {supported})")
    return definition


def normalize_passes(passes) -> list[dict]:
    """Normalize either an array or a Portable v2 object-keyed passes mapping to a list."""
    if isinstance(passes, list):
        return list(passes)
    if isinstance(passes, dict):
        out = []
        for name, spec in passes.items():
            if isinstance(spec, dict) and "name" not in spec:
                out.append({"name": name, **spec})
            else:
                out.append(spec)
        return out
    return []
