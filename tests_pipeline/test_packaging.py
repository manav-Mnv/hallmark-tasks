"""packaging.write_task on the smoke fixture (no Docker needed)."""

from __future__ import annotations

import json
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from hallmark.config import load_profile
from hallmark.models import load_draft
from hallmark.packaging import dumps_toml, grading_source, write_task
from hallmark.validation.core import leaked_test_names, load_task, structural_gates

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests_pipeline" / "fixtures" / "smoke_draft.json"
PINNED = "python:3.12-slim@sha256:" + "a" * 64


@pytest.fixture()
def profile():
    p = load_profile(str(ROOT / "repos" / "click.toml"))
    p.extra["docker_base_image_pinned"] = PINNED  # keep the test docker-free
    p.extra.setdefault("apt_packages", ["less"])
    return p


@pytest.fixture()
def draft():
    return load_draft(FIXTURE)


@pytest.fixture()
def task_dir(tmp_path, draft, profile):
    return write_task(draft, profile, tmp_path)


def test_layout(task_dir, draft):
    assert task_dir.name == draft.task_id
    for rel in (
        "instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh",
        "solution/solution.patch", "tests/test.sh", "tests/grade.py",
        "tests/fail_to_pass.json", "tests/pass_to_pass.json",
        "tests/feature_tests/tests/test_bytesize.py",
    ):
        assert (task_dir / rel).is_file(), rel


def test_everything_is_lf(task_dir):
    for path in task_dir.rglob("*"):
        if path.is_file():
            assert b"\r" not in path.read_bytes(), path


def test_task_toml(task_dir, profile, draft):
    cfg = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    assert cfg["schema_version"] == "1.4"
    assert cfg["task"]["name"] == f"hallmark/{draft.task_id}"
    assert cfg["verifier"]["environment_mode"] == "shared"
    assert cfg["agent"]["user"] == "agent"
    meta = cfg["metadata"]
    assert meta["base_commit"] == profile.base_commit and len(meta["base_commit"]) == 40
    assert meta["repo_url"] == profile.url
    assert meta["license"] == "BSD-3-Clause"
    assert meta["fail_to_pass_count"] == len(draft.fail_to_pass)
    assert meta["solution_files"] == ["src/click/__init__.py", "src/click/types.py"]


def test_dockerfile_pins_commit_and_image(task_dir, profile):
    text = (task_dir / "environment" / "Dockerfile").read_text(encoding="utf-8")
    assert f"FROM {PINNED}" in text
    assert f"ARG BASE_COMMIT={profile.base_commit}" in text
    assert 'test "$(git -C /app rev-parse HEAD)" = "$BASE_COMMIT"' in text
    assert "--no-tags" in text and "remote remove origin" in text
    assert "less" in text
    assert "$$" not in text and "${" not in text  # fully rendered


def test_scripts(task_dir, draft):
    solve = (task_dir / "solution" / "solve.sh").read_text(encoding="utf-8")
    assert solve.startswith("#!/bin/bash") and "set -euo pipefail" in solve
    assert "git apply" in solve and "/solution/solution.patch" in solve
    test_sh = (task_dir / "tests" / "test.sh").read_text(encoding="utf-8")
    assert "cp -R /tests/feature_tests/. /app/" in test_sh
    assert '--junitxml="$OUT/junit.xml" tests' in test_sh
    assert "/tests/grade.py" in test_sh and "OUT=/logs/verifier" in test_sh
    assert (task_dir / "tests" / "grade.py").read_text(encoding="utf-8") == grading_source().read_text(encoding="utf-8")
    assert json.loads((task_dir / "tests" / "fail_to_pass.json").read_text()) == draft.fail_to_pass
    assert (task_dir / "solution" / "solution.patch").read_text(encoding="utf-8") == draft.solution_patch


def test_structural_gates_pass(task_dir, profile):
    gates, notes = structural_gates(task_dir, profile, load_task(task_dir))
    assert all(gates.values()), (gates, notes)


def test_instruction_leak_detected(tmp_path, draft, profile):
    leaky = replace(draft, instruction_md=draft.instruction_md + "\nSee test_bytesize_plain_numbers.\n")
    task_dir = write_task(leaky, profile, tmp_path)
    gates, notes = structural_gates(task_dir, profile, load_task(task_dir))
    assert gates["instruction_no_test_leak"] is False
    assert any("test_bytesize_plain_numbers" in n for n in notes)


def test_leak_matching_is_word_bounded():
    assert leaked_test_names("use ByteSize", {"tests/test_bytesize.py": ""}, ["tests/test_bytesize.py::test_x"]) == []
    assert leaked_test_names("see tests/test_bytesize.py", {"tests/test_bytesize.py": ""}, []) != []


@pytest.mark.parametrize(
    "change",
    [
        {"fail_to_pass": []},
        {"pass_to_pass": []},
        {"task_id": "Bad ID"},
        {"test_files": {"../escape.py": "x"}},
        {"solution_patch": ""},
    ],
)
def test_bad_drafts_rejected(tmp_path, draft, profile, change):
    with pytest.raises(ValueError):
        write_task(replace(draft, **change), profile, tmp_path)


def test_rewrites_existing_dir(tmp_path, draft, profile):
    d = write_task(draft, profile, tmp_path)
    (d / "stale.txt").write_text("x")
    d2 = write_task(draft, profile, tmp_path)
    assert d2 == d and not (d / "stale.txt").exists()


def test_dumps_toml_roundtrip():
    doc = {
        "schema_version": "1.4",
        "task": {"name": "a/b", "authors": [{"name": "X"}], "keywords": ["k"]},
        "metadata": {"quote": 'he said "hi"\n', "n": 3, "f": 1.5, "ok": True, "nested": {"x": 1}},
    }
    assert tomllib.loads(dumps_toml(doc)) == doc


def test_verifier_snapshot_and_harness_reset(task_dir, profile):
    docker = (task_dir / "environment" / "Dockerfile").read_text(encoding="utf-8")
    # snapshot is taken as root, before the solver account owns /app
    assert docker.index("/opt/verifier/pristine") < docker.index("useradd")
    assert "for p in tests pyproject.toml setup.cfg tox.ini pytest.ini .pytest.ini conftest.py;" in docker
    test_sh = (task_dir / "tests" / "test.sh").read_text(encoding="utf-8")
    reset = test_sh.index("/opt/verifier/protected.txt")
    assert reset < test_sh.index("cp -R /tests/feature_tests/. /app/") < test_sh.index("python -m pytest")
    for needle in ("-name conftest.py", "-name sitecustomize.py", "-name pytest.ini", "-name '*.pth'",
                   "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1", "PYTHONSAFEPATH=1", "PYTHONNOUSERSITE=1",
                   "unset PYTHONPATH", "id -u agent", "kill -KILL"):
        assert needle in test_sh, needle
    assert "$$" not in test_sh


def test_protected_paths(profile):
    from hallmark.packaging import protected_paths

    assert protected_paths(profile)[0] == "tests"
    profile.extra["verifier_protected"] = ["tests/", "setup.cfg", "tests"]
    assert protected_paths(profile) == ["tests", "setup.cfg"]
    for bad in (["../etc"], ["a b"], ["$(id)"]):
        profile.extra["verifier_protected"] = bad
        with pytest.raises(ValueError):
            protected_paths(profile)
