"""Iteration grouping and timing for stateful and particle effects."""

from __future__ import annotations

import math
import re

STEPS_PER_LOOP = 600
ITERATION_DELTA_TIME = 1 / STEPS_PER_LOOP
_PARTICLE_STATE = re.compile(r"^global_(xyz|vel|rgba|life_data)$|^global_.*_trail$|^global_[a-z]+_base_color$")
_PARTICLE_INPUTS = frozenset({"inputXyz", "inputVel", "inputRgba"})
_LEGACY_MESH_GLOBAL = re.compile(r"^global_mesh\d+_(positions|normals)$")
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


def _allows_legacy_builtin_group_inference(definition) -> bool:
    """Only pre-metadata built-in definitions in ``points`` / ``render`` may infer groups.

    Native 2.x definitions (carrying ``cooperatingGroups``, ``tiling``,
    ``loopLevel``, or Portable v2 ``format``) and ``user`` / unrelated
    definitions share ``global_*`` resources only when explicitly declared in
    ``cooperatingGroups``.
    """
    if not isinstance(definition, dict):
        return False
    if (
        definition.get("cooperatingGroups") is not None
        or definition.get("format") is not None
        or definition.get("tiling") is not None
        or definition.get("loopLevel") is not None
    ):
        return False
    return definition.get("namespace") in {"points", "render"}


def is_shared_global_texture(definition, tex_name, *, legacy_1x: bool = False) -> bool:
    """Return True iff ``tex_name`` is shared across steps in an iteration group.

    In 2.x, only declared ``cooperatingGroups`` resources — or, strictly for
    pre-metadata built-in ``points``/``render`` definitions lacking 2.x metadata,
    the shared particle trio (``global_xyz``/``global_vel``/``global_rgba``),
    loop accumulator ``global_accum`` (on ``loopRole`` begin/end), and
    ``global_mesh<N>_{positions,normals}`` — are shared. Native 2.x, Portable v2,
    ``user``, and unrelated definitions never share ``global_*`` textures by
    coincidental name, and private behavior/renderer globals such as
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
            or _LEGACY_MESH_GLOBAL.fullmatch(tex_name) is not None
        )
    if not isinstance(definition, dict):
        return False
    if isinstance(definition.get("cooperatingGroups"), list):
        return cooperating_group_for(definition, tex_name) is not None
    if not _allows_legacy_builtin_group_inference(definition):
        return False
    if tex_name in SHARED_PARTICLE_RESOURCES:
        return True
    if tex_name == "global_accum":
        return definition.get("loopRole") in {"begin", "end"}
    return _LEGACY_MESH_GLOBAL.fullmatch(tex_name) is not None


def _declares_xyz(step, effects):
    definition = effects[step["effect_id"]]
    return "global_xyz" in (definition.get("textures") or {})


def _references_particle_state(step, effects):
    definition = effects[step["effect_id"]]
    for render_pass in definition.get("passes") or []:
        values = [*(render_pass.get("inputs") or {}).values(), *(render_pass.get("outputs") or {}).values()]
        if any(value in _PARTICLE_INPUTS or is_particle_state_name(value) for value in values):
            return True
    return False


def _is_animated_image_generator(step, effects):
    # read/write boundary steps carry no effect_id, so a chain that starts with
    # read(oN) before an iterated effect has no animated generator to fold in.
    if step.get("kind") != "effect" or "effect_id" not in step:
        return False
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


def _is_nonzero_number(value) -> bool:
    """Tolerant ``value != 0`` for a resolved param.

    ``speed`` may hold an ``osc()`` automation value (a dict) or a non-numeric
    string until the renderer resolves it, so a raw ``int()`` probe on the step
    params raised TypeError out of grouping. An unresolvable value is treated as
    unavailable instead of crashing the render.
    """
    try:
        return float(value) != 0
    except (TypeError, ValueError):
        return False


def _is_animated_speed(step, effects) -> bool:
    """Resolve ``speed`` like the renderer: step param over the effect default.

    The DSL emits only the params a program sets, so an omitted ``speed`` must
    fall back to the definition default (``synth3d/noise3d`` defaults to 1) or
    an animated noise3d would look static and stop joining flow3d.
    """
    if step.get("kind") != "effect" or "effect_id" not in step:
        return False
    speed = step.get("params", {}).get("speed")
    if speed is None:
        spec = effects[step["effect_id"]].get("params", {}).get("speed")
        speed = spec.get("default") if isinstance(spec, dict) else None
    return _is_nonzero_number(speed)


def compute_iteration_groups(steps, effects, *, legacy_1x: bool = False, iteration_count=None):
    groups = []
    open_group = None
    open_loop = None

    def close_open_group():
        nonlocal open_group
        if open_group is not None:
            groups.append(open_group)
            open_group = None

    def has_positive_iterations(step):
        if iteration_count is not None:
            try:
                return float(iteration_count(step)) > 0
            except (TypeError, ValueError):
                return False
        return _positive_iterations(step, effects)

    def with_animated_input(group_steps):
        previous = groups[-1] if groups else None
        if (
            previous is None
            or len(previous["steps"]) != 1
            or previous["iterated"]
            or not _is_animated_image_generator(previous["steps"][0], effects)
            or not has_positive_iterations(group_steps[0])
        ):
            return group_steps
        groups.pop()
        return [previous["steps"][0], *group_steps]

    for step in steps:
        if open_loop is not None:
            if step["kind"] in {"read", "write", "read3d", "write3d"}:
                raise ValueError("Loop iteration group cannot cross a read/write boundary")
            definition = effects[step["effect_id"]]
            if definition.get("loopRole") == "begin":
                raise ValueError("Nested loop iteration groups are not supported")
            open_loop["steps"].append(step)
            if definition.get("loopRole") == "end":
                loop_steps = open_loop["steps"] if legacy_1x else with_animated_input(open_loop["steps"])
                groups.append({"steps": loop_steps, "iterated": True, "loop": True})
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
            open_group = {"steps": with_animated_input([step]), "iterated": definition.get("iterated") is True}
            continue
        if open_group is not None and _references_particle_state(step, effects):
            open_group["steps"].append(step)
            continue
        # The authority re-runs animated noise3d before every flow3d tick.
        previous = groups[-1] if groups else None
        if (
            open_group is None
            and step["effect_id"] == "filter3d/flow3d"
            and has_positive_iterations(step)
            and previous is not None
            and len(previous["steps"]) == 1
            and previous["steps"][0].get("effect_id") == "synth3d/noise3d"
            and _is_animated_speed(previous["steps"][0], effects)
        ):
            groups.pop()
            groups.append({"steps": [previous["steps"][0], step], "iterated": True})
            continue
        close_open_group()
        iterated = definition.get("iterated") is True
        image_history = not legacy_1x and iterated and definition.get("domain", "image") == "image"
        groups.append({"steps": with_animated_input([step]) if image_history else [step], "iterated": iterated})
    if open_loop is not None:
        raise ValueError("loopBegin has no matching loopEnd")
    close_open_group()
    return groups


def _wrap01(value):
    return value % 1


def iteration_time(time, remaining, *, legacy_1x: bool = False):
    if legacy_1x:
        return _wrap01(time - remaining * ITERATION_DELTA_TIME)
    index = math.floor(time * STEPS_PER_LOOP + 1e-6) - remaining
    return (index % STEPS_PER_LOOP) / STEPS_PER_LOOP


def iteration_schedule(time, count, *, legacy_1x: bool = False):
    count = max(0, int(count))
    return [
        {
            "frame": frame,
            "delta_time": ITERATION_DELTA_TIME,
            "time": iteration_time(time, count - 1 - frame, legacy_1x=legacy_1x),
        }
        for frame in range(count)
    ]
