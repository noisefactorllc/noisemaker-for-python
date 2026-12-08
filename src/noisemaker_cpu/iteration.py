"""Iteration grouping and timing for stateful and particle effects."""

from __future__ import annotations

import re

ITERATION_DELTA_TIME = 1 / 600
_PARTICLE_STATE = re.compile(r"^global_(xyz|vel|rgba|life_data)$|^global_.*_trail$|^global_[a-z]+_base_color$")
SHARED_PARTICLE_RESOURCES = frozenset({"global_xyz", "global_vel", "global_rgba"})


def is_particle_state_name(name) -> bool:
    return isinstance(name, str) and _PARTICLE_STATE.fullmatch(name) is not None


def cooperating_group_for(definition, tex_name):
    """Return the cooperatingGroups entry declaring ``tex_name``, if any."""
    if not isinstance(definition, dict) or not isinstance(tex_name, str):
        return None
    groups = definition.get("cooperatingGroups")
    if not isinstance(groups, list):
        return None
    for entry in groups:
        if isinstance(entry, dict) and isinstance(entry.get("resources"), dict) and tex_name in entry["resources"]:
            return entry
    return None


def is_shared_global_texture(definition, tex_name, *, legacy_1x: bool = False) -> bool:
    """Return True iff ``tex_name`` is shared across steps in an iteration group.

    In 2.x, only declared ``cooperatingGroups`` resources (or, for pre-metadata
    built-ins lacking ``cooperatingGroups``, the shared particle state trio
    ``global_xyz``/``global_vel``/``global_rgba``, ``global_accum``, and
    ``global_mesh0_*``) are shared. Private behavior/renderer globals such as
    ``global_flow_base_color``, ``global_life_data``, and ``global_points_trail``
    remain isolated per step instance. Under ``shaders 1*`` legacy editions,
    legacy particle globals keep their 1.x group-sharing behavior.
    """
    if not isinstance(tex_name, str) or not tex_name.startswith("global_"):
        return False
    if legacy_1x:
        return (
            tex_name == "global_accum"
            or is_particle_state_name(tex_name)
            or tex_name.startswith("global_mesh0_")
        )
    if isinstance(definition, dict) and isinstance(definition.get("cooperatingGroups"), list):
        return cooperating_group_for(definition, tex_name) is not None
    return (
        tex_name in SHARED_PARTICLE_RESOURCES
        or tex_name == "global_accum"
        or tex_name.startswith("global_mesh0_")
    )


def _declares_xyz(step, effects):
    definition = effects[step["effect_id"]]
    return "global_xyz" in (definition.get("textures") or {})


def _references_particle_state(step, effects):
    definition = effects[step["effect_id"]]
    for render_pass in definition.get("passes") or []:
        values = [*(render_pass.get("inputs") or {}).values(), *(render_pass.get("outputs") or {}).values()]
        if any(is_particle_state_name(value) for value in values):
            return True
    return False


def _is_animated_image_generator(step, effects):
    definition = effects[step["effect_id"]]
    params = {name: spec.get("default") for name, spec in definition.get("params", {}).items()}
    params.update(step.get("params", {}))
    return (
        definition.get("kind") == "generator"
        and definition.get("domain", "image") == "image"
        and not definition.get("iterated")
        and "speed" in params
        and params["speed"] != 0
    )


def _positive_iterations(step, effects):
    count = step.get("params", {}).get(
        "iterationCount", effects[step["effect_id"]].get("params", {}).get("iterationCount", {}).get("default", 0)
    )
    try:
        return float(count) > 0
    except (TypeError, ValueError):
        return False


def compute_iteration_groups(steps, effects):
    groups = []
    open_group = None
    open_loop = None

    def close_open_group():
        nonlocal open_group
        if open_group is not None:
            groups.append(open_group)
            open_group = None

    for step in steps:
        if open_loop is not None:
            if step["kind"] in {"read", "write", "read3d", "write3d"}:
                raise ValueError("Loop iteration group cannot cross a read/write boundary")
            definition = effects[step["effect_id"]]
            if definition.get("loopRole") == "begin":
                raise ValueError("Nested loop iteration groups are not supported")
            open_loop["steps"].append(step)
            if definition.get("loopRole") == "end":
                groups.append({"steps": open_loop["steps"], "iterated": True, "loop": True})
                open_loop = None
            continue
        if step["kind"] in {"read", "write", "read3d", "write3d"}:
            close_open_group()
            groups.append({"steps": [step], "iterated": False})
            continue
        definition = effects[step["effect_id"]]
        if definition.get("loopRole") == "end":
            raise ValueError("loopEnd has no matching loopBegin")
        if definition.get("loopRole") == "begin":
            close_open_group()
            open_loop = {"steps": [step]}
            continue
        if _declares_xyz(step, effects):
            close_open_group()
            previous = groups[-1] if groups else None
            if (
                _positive_iterations(step, effects)
                and previous is not None
                and len(previous["steps"]) == 1
                and not previous["iterated"]
                and _is_animated_image_generator(previous["steps"][0], effects)
            ):
                groups.pop()
                open_group = {"steps": [previous["steps"][0], step], "iterated": definition.get("iterated") is True}
                continue
            open_group = {"steps": [step], "iterated": definition.get("iterated") is True}
            continue
        if open_group is not None and _references_particle_state(step, effects):
            open_group["steps"].append(step)
            continue
        # The authority re-runs animated noise3d before every flow3d tick.
        previous = groups[-1] if groups else None
        if (
            open_group is None
            and step["effect_id"] == "filter3d/flow3d"
            and int(step.get("params", {}).get("iterationCount") or 0) > 0
            and previous is not None
            and len(previous["steps"]) == 1
            and previous["steps"][0].get("effect_id") == "synth3d/noise3d"
            and int(previous["steps"][0].get("params", {}).get("speed") or 0) != 0
        ):
            groups.pop()
            groups.append({"steps": [previous["steps"][0], step], "iterated": True})
            continue
        close_open_group()
        groups.append({"steps": [step], "iterated": definition.get("iterated") is True})
    if open_loop is not None:
        raise ValueError("loopBegin has no matching loopEnd")
    close_open_group()
    return groups


def _wrap01(value):
    return value % 1


def iteration_schedule(time, count):
    count = max(0, int(count))
    return [
        {
            "frame": frame,
            "delta_time": ITERATION_DELTA_TIME,
            "time": _wrap01(time - (count - 1 - frame) * ITERATION_DELTA_TIME),
        }
        for frame in range(count)
    ]
