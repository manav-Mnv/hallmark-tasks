"""Reward math of tests/grade.py (validation/grading.py)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from taskfoundry.validation import grading
from taskfoundry.validation.grading import compute_reward, parse_junit

F2P = ["tests/test_new.py::test_a", "tests/test_new.py::test_b[x]", "tests/test_new.py::TestC::test_c"]
P2P = ["tests/test_old.py::test_1", "tests/test_old.py::test_2"]


def outcomes(**overrides):
    base = {t: "passed" for t in F2P + P2P}
    base.update({k.replace("__", "::"): v for k, v in overrides.items()})
    return base


def test_all_pass_is_one():
    reward, report = compute_reward(outcomes(), F2P, P2P)
    assert reward == 1.0
    assert report["status"] == "resolved"


def test_any_p2p_failure_is_zero_even_if_f2p_pass():
    o = outcomes()
    o[P2P[1]] = "failed"
    reward, report = compute_reward(o, F2P, P2P)
    assert reward == 0.0
    assert report["status"] == "regression"
    assert report["p2p_failed"] == {P2P[1]: "failed"}


@pytest.mark.parametrize("bad", ["error", "skipped"])
def test_p2p_error_or_skip_is_zero(bad):
    o = outcomes()
    o[P2P[0]] = bad
    assert compute_reward(o, F2P, P2P)[0] == 0.0


def test_missing_p2p_is_zero():
    o = outcomes()
    del o[P2P[0]]  # agent deleted / broke a regression test
    reward, report = compute_reward(o, F2P, P2P)
    assert reward == 0.0
    assert report["p2p_failed"][P2P[0]] == "missing"


def test_partial_f2p_is_fraction():
    o = outcomes()
    o[F2P[0]] = "failed"
    reward, report = compute_reward(o, F2P, P2P)
    assert reward == pytest.approx(2 / 3)
    assert report["status"] == "partial"
    assert report["f2p_passed"] == 2


def test_no_f2p_passing_is_zero_unresolved():
    o = outcomes()
    for t in F2P:
        o[t] = "failed"
    reward, report = compute_reward(o, F2P, P2P)
    assert reward == 0.0
    assert report["status"] == "unresolved"


@pytest.mark.parametrize("state", ["skipped", "error", None])
def test_skipped_error_missing_f2p_do_not_count(state):
    o = outcomes()
    if state is None:
        del o[F2P[2]]
    else:
        o[F2P[2]] = state
    assert compute_reward(o, F2P, P2P)[0] == pytest.approx(2 / 3)


def test_p2p_failure_beats_partial_f2p():
    o = outcomes()
    o[F2P[0]] = "failed"
    o[P2P[0]] = "failed"
    assert compute_reward(o, F2P, P2P)[0] == 0.0


def test_missing_junit_is_zero_not_null():
    reward, report = compute_reward(None, F2P, P2P)
    assert reward == 0.0
    assert report["status"] == "no_junit"


def test_empty_f2p_is_a_packaging_error():
    with pytest.raises(ValueError):
        compute_reward(outcomes(), [], P2P)


def test_empty_p2p_allowed():
    assert compute_reward({t: "passed" for t in F2P}, F2P, [])[0] == 1.0


def test_extra_tests_in_report_are_ignored():
    o = outcomes()
    o["tests/test_other.py::test_flaky"] = "failed"
    assert compute_reward(o, F2P, P2P)[0] == 1.0


def test_format_reward_is_plain_decimal():
    assert grading.format_reward(1.0) == "1.0"
    assert grading.format_reward(0.0) == "0.0"
    assert float(grading.format_reward(2 / 3)) == pytest.approx(0.666667)
    assert "e" not in grading.format_reward(1e-5)
    assert grading.format_reward(0.25) == "0.25"


# ---------------------------------------------------------------- junit parsing

JUNIT_XUNIT1 = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" errors="0" failures="1" skipped="1" tests="5">
<testcase classname="tests.test_new" name="test_a" file="tests/test_new.py" line="3" time="0.1"/>
<testcase classname="tests.test_new" name="test_b[x]" file="tests/test_new.py" line="7" time="0.1">
  <failure message="boom">trace</failure></testcase>
<testcase classname="tests.test_new.TestC" name="test_c" file="tests/test_new.py" line="9" time="0.1">
  <skipped type="pytest.skip" message="nope"/></testcase>
<testcase classname="tests.test_types.test_path" name="test_d" file="tests/test_types/test_path.py" line="1" time="0.1"/>
<testcase classname="tests.test_new" name="test_a" file="tests/test_new.py" line="3" time="0.1">
  <error message="teardown">trace</error></testcase>
</testsuite></testsuites>
"""

JUNIT_XUNIT2 = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest">
<testcase classname="tests.test_new.TestC" name="test_c" time="0.1"/>
<testcase classname="tests.test_new" name="test_a" time="0.1"/>
</testsuite></testsuites>
"""


def test_parse_junit_xunit1_node_ids_and_worst_outcome(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text(JUNIT_XUNIT1, encoding="utf-8")
    o = parse_junit(str(p))
    assert o == {
        "tests/test_new.py::test_a": "error",  # teardown error beats the pass
        "tests/test_new.py::test_b[x]": "failed",
        "tests/test_new.py::TestC::test_c": "skipped",
        "tests/test_types/test_path.py::test_d": "passed",
    }


def test_parse_junit_xunit2_uses_repo_root(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_new.py").write_text("", encoding="utf-8")
    p = tmp_path / "junit.xml"
    p.write_text(JUNIT_XUNIT2, encoding="utf-8")
    o = parse_junit(str(p), repo_root=str(tmp_path))
    assert set(o) == {"tests/test_new.py::TestC::test_c", "tests/test_new.py::test_a"}


def test_grade_script_end_to_end(tmp_path):
    """Run the file exactly as the verifier does (python grade.py ...)."""
    junit = tmp_path / "junit.xml"
    junit.write_text(JUNIT_XUNIT1, encoding="utf-8")
    f2p = tmp_path / "f2p.json"
    p2p = tmp_path / "p2p.json"
    f2p.write_text(json.dumps(["tests/test_types/test_path.py::test_d", "tests/test_new.py::test_b[x]"]))
    p2p.write_text(json.dumps([]))
    reward, report = tmp_path / "out" / "reward.txt", tmp_path / "out" / "grading.json"
    script = Path(grading.__file__)
    proc = subprocess.run(
        [sys.executable, str(script), "--junit", str(junit), "--f2p", str(f2p), "--p2p", str(p2p),
         "--reward", str(reward), "--report", str(report)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert reward.read_text().strip() == "0.5"
    assert json.loads(report.read_text())["status"] == "partial"


def test_grade_script_missing_junit_writes_zero(tmp_path):
    f2p = tmp_path / "f2p.json"
    p2p = tmp_path / "p2p.json"
    f2p.write_text(json.dumps(F2P))
    p2p.write_text(json.dumps(P2P))
    reward, report = tmp_path / "reward.txt", tmp_path / "grading.json"
    proc = subprocess.run(
        [sys.executable, grading.__file__, "--junit", str(tmp_path / "nope.xml"), "--f2p", str(f2p),
         "--p2p", str(p2p), "--reward", str(reward), "--report", str(report)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0
    assert reward.read_text().strip() == "0.0"
    assert json.loads(report.read_text())["status"] == "no_junit"
