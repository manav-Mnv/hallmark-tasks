"""Docker fast path on the smoke fixture. Slow (~1 min with a warm image).

Opt in with ``TASKFOUNDRY_DOCKER_TESTS=1``; skipped otherwise.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from taskfoundry.config import load_profile
from taskfoundry.models import load_draft
from taskfoundry.validation import local
from taskfoundry.validation.grading import compute_reward

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    os.environ.get("TASKFOUNDRY_DOCKER_TESTS") != "1" or shutil.which("docker") is None,
    reason="set TASKFOUNDRY_DOCKER_TESTS=1 (needs Docker)",
)


@pytest.fixture(scope="module")
def profile():
    p = load_profile(str(ROOT / "repos" / "click.toml"))
    p.extra.setdefault("apt_packages", ["less"])
    return p


@pytest.fixture(scope="module")
def draft():
    return load_draft(ROOT / "tests_pipeline" / "fixtures" / "smoke_draft.json")


def test_reference_scores_one_and_base_scores_zero(profile, draft):
    after = local.run_in_docker(profile, draft.solution_patch, draft.test_files)
    assert compute_reward(after, draft.fail_to_pass, draft.pass_to_pass)[0] == 1.0
    base = local.run_in_docker(profile, None, draft.test_files)
    assert compute_reward(base, draft.fail_to_pass, draft.pass_to_pass)[0] == 0.0


def test_targets_subset(profile, draft):
    target = draft.fail_to_pass[0]
    out = local.run_in_docker(profile, draft.solution_patch, draft.test_files, [target])
    assert out == {target: "passed"}


def test_f2p_individually(profile, draft):
    check = local.check_f2p_individually(profile, draft.test_files, draft.fail_to_pass[:3], patch=draft.solution_patch)
    assert local.f2p_individual_ok(check), check


def test_bad_patch_raises(profile, draft):
    with pytest.raises(local.PatchApplyError):
        local.run_in_docker(profile, draft.solution_patch.replace("UUID", "XXXX"), draft.test_files)
