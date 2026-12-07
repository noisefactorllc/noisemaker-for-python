"""The 2.x branch's workflow contract.

The test jobs run on every push to ``2.x``, and every release, notice or
dispatch job runs only for ``main``. A job runs only for ``main`` when its
condition names ``refs/heads/main`` or a ``workflow_run`` head branch of
``main``, or when every trigger of its workflow is a ``schedule`` (which runs
only from the default branch) or a ``push`` or ``workflow_run`` filtered to
``main`` alone.
"""

import re
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"

# Workflows whose jobs are test jobs, and must run on every 2.x push.
TEST_WORKFLOWS = ["tests.yml"]
# Workflows whose jobs release, notify or dispatch, and must run only for main.
RELEASE_WORKFLOWS = ["export-kit.yml"]
# Manual-only 2.x export-kit dispatch jobs: never triggered by push, schedule,
# or workflow_run, gated on refs/heads/2.x + workflow_dispatch + tests.yml full
# run, and pinned to series=2.0.
MANUAL_2X_DISPATCH_JOBS = {
    "export-kit.yml": ["dispatch-2x"],
}

MAIN_ONLY_CONDITIONS = (
    re.compile(r"github\.ref\s*==\s*'refs/heads/main'"),
    re.compile(r"github\.event\.workflow_run\.head_branch\s*==\s*'main'"),
)


def _lines(name):
    lines = []
    for raw in (WORKFLOWS / name).read_text(encoding="utf-8").splitlines():
        raw = re.sub(r"\s+#[^'\"]*$", "", raw)
        if raw.strip() and not raw.lstrip().startswith("#"):
            lines.append((len(raw) - len(raw.lstrip(" ")), raw.strip()))
    return lines


def _children(lines, start, indent):
    """Return (key, value, index) for each key one level below lines[start]."""
    found = []
    child = None
    for index in range(start + 1, len(lines)):
        depth, text = lines[index]
        if depth <= indent:
            break
        if child is None:
            child = depth
        if depth == child and not text.startswith("- "):
            key, _, value = text.partition(":")
            found.append((key.strip().strip("'\""), value.strip(), index))
    return found


def _block(lines, index):
    """The scalar at lines[index]: inline, or a folded or literal block."""
    depth, text = lines[index]
    value = text.partition(":")[2].strip()
    if value[:1] not in (">", "|"):
        return value
    parts = []
    for later in range(index + 1, len(lines)):
        if lines[later][0] <= depth:
            break
        parts.append(lines[later][1])
    return " ".join(parts)


def _top(lines, key):
    for index, (depth, text) in enumerate(lines):
        if depth == 0 and text.partition(":")[0].strip().strip("'\"") == key:
            return index
    raise AssertionError(f"no top-level {key!r}")


def triggers(name):
    """Map each trigger to its branch filter (None when it has none)."""
    lines = _lines(name)
    start = _top(lines, "on")
    result = {}
    for event, value, index in _children(lines, start, 0):
        branches = None
        for key, inline, child in _children(lines, index, lines[index][0]):
            if key != "branches":
                continue
            if inline.startswith("["):
                branches = [b.strip().strip("'\"") for b in inline.strip("[]").split(",") if b.strip()]
            else:
                branches = []
                for later in range(child + 1, len(lines)):
                    depth, text = lines[later]
                    if depth <= lines[child][0] and not text.startswith("- "):
                        break
                    if text.startswith("- "):
                        branches.append(text[2:].strip().strip("'\""))
        result[event] = branches
    return result


def jobs(name):
    """Map each job to its condition ('' when it has none)."""
    lines = _lines(name)
    start = _top(lines, "jobs")
    result = {}
    for job, _, index in _children(lines, start, 0):
        condition = ""
        for key, _, child in _children(lines, index, lines[index][0]):
            if key == "if":
                condition = _block(lines, child)
        result[job] = condition
    return result


def runs_only_for_main(name, condition):
    # A condition with an alternative can hold outside main, so only the
    # triggers can make such a job main-only.
    if "||" not in condition and any(pattern.search(condition) for pattern in MAIN_ONLY_CONDITIONS):
        return True
    for event, branches in triggers(name).items():
        if event == "schedule":
            continue
        if event in ("push", "workflow_run") and branches == ["main"]:
            continue
        return False
    return True


@pytest.mark.parametrize("name", TEST_WORKFLOWS)
def test_the_test_jobs_run_on_every_2x_push(name):
    found = triggers(name)
    # A push trigger with no branch filter runs on every branch.
    assert "push" in found and (found["push"] is None or "2.x" in found["push"]), (
        f"{name} does not run on a 2.x push")
    for job, condition in jobs(name).items():
        assert "refs/heads/main" not in condition or "refs/heads/2.x" in condition, (
            f"{name} job {job} runs only for main: {condition}")


@pytest.mark.parametrize("name", RELEASE_WORKFLOWS)
def test_every_release_notice_or_dispatch_job_runs_only_for_main(name):
    found = jobs(name)
    assert found, f"{name} has no jobs"
    manual_2x = set(MANUAL_2X_DISPATCH_JOBS.get(name, []))
    main_jobs = {job: cond for job, cond in found.items() if job not in manual_2x}
    assert main_jobs, f"{name} has no main-only release jobs"
    for job, condition in main_jobs.items():
        assert runs_only_for_main(name, condition), f"{name} job {job} can run outside main"


def test_manual_2x_dispatch_jobs_run_only_on_2x_workflow_dispatch():
    for name, job_names in MANUAL_2X_DISPATCH_JOBS.items():
        found = jobs(name)
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        for job in job_names:
            assert job in found, f"{name} has no job {job}"
            cond = found[job]
            assert "||" not in cond, f"{name} job {job} condition has alternative: {cond}"
            assert re.search(r"github\.event_name\s*==\s*'workflow_dispatch'", cond)
            assert re.search(r"github\.ref\s*==\s*'refs/heads/2\.x'", cond)
            assert "tests.yml/runs" in text
            assert "-f series=2.0" in text


def test_the_contract_reader_finds_every_workflow_trigger_and_job():
    for name in TEST_WORKFLOWS + RELEASE_WORKFLOWS:
        assert triggers(name), f"no triggers read from {name}"
        assert jobs(name), f"no jobs read from {name}"
    assert "dispatch" in jobs("export-kit.yml")
    assert "dispatch-2x" in jobs("export-kit.yml")
    assert "push" in triggers("tests.yml")
