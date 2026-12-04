"""Equivalent-mutant claims: id stability, packaging, assessment, report."""

from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from hallmark.config import load_profile
from hallmark.models import ValidationResult, dump, load_draft
from hallmark.packaging import equivalent_mutant_claims, write_task
from hallmark.validation import core, mutation
from hallmark.validation.core import HISTORY_FILE, _reset_work_dir, assess_mutation
from hallmark.validation.mutation import build_patch, generate_mutants
from hallmark.validation.report import build_matrix, format_mutation, render_markdown

ROOT = Path(__file__).resolve().parents[1]

BASE = {"pkg/a.py": "".join(f"v{i} = {i}\n" for i in range(1, 21)), "pkg/b.py": "x = 1\n"}
NEW = {
    "pkg/a.py": BASE["pkg/a.py"].replace(
        "v3 = 3\n", "v3 = 3\n\n\ndef f(n, ok=True):\n    if n > 2 or not ok:\n        raise ValueError(n)\n    return n == 4\n"
    ),
    "pkg/b.py": 'x = 1\nmsg = f"{x + 1} items"\nhelper(7)\n',
}


def _patch():
    return build_patch(BASE, NEW)


# ------------------------------------------------------------------ id stability


def test_ids_deterministic_and_independent_of_dict_order():
    patch = _patch()
    a = generate_mutants(patch, BASE, max_mutants=100)
    b = generate_mutants(patch, dict(reversed(list(BASE.items()))), max_mutants=100)
    assert [(m.mutant_id, m.fingerprint) for m in a] == [(m.mutant_id, m.fingerprint) for m in b]
    assert len({m.mutant_id for m in a}) == len(a)


def test_cap_does_not_change_ids():
    patch = _patch()
    full = generate_mutants(patch, BASE, max_mutants=100)
    capped = generate_mutants(patch, BASE, max_mutants=5)
    assert [m.mutant_id for m in capped] == [m.mutant_id for m in full[:5]]


def test_fstring_internals_never_mutated():
    """Python 3.12+ tokenizes f-string insides; ids must match 3.11 behaviour."""
    descs = [m.description for m in generate_mutants(_patch(), BASE, max_mutants=100)]
    assert not any("pkg/b.py line 2" in d for d in descs), descs
    assert any("pkg/b.py line 3: 7 -> 8" in d for d in descs)


def test_short_id_and_fingerprint():
    m = generate_mutants(_patch(), BASE, max_mutants=1)[0]
    assert m.short_id == m.mutant_id.split("-")[0] and m.short_id.startswith("m")
    assert len(m.fingerprint) == 12


# -------------------------------------------------------------------- packaging


@pytest.fixture()
def profile():
    p = load_profile(str(ROOT / "repos" / "click.toml"))
    p.extra["docker_base_image_pinned"] = "python:3.12-slim@sha256:" + "a" * 64
    p.extra.setdefault("apt_packages", ["less"])
    return p


@pytest.fixture()
def draft():
    return load_draft(ROOT / "tests_pipeline" / "fixtures" / "smoke_draft.json")


CLAIMS = [
    {"id": "m031", "reason": "0 bytes is accepted either way", "operator": "int-off-by-one"},
    {"id": "m002", "reason": "docstring-only hunk"},
]


def test_claims_written_to_task_toml(tmp_path, draft, profile):
    d = replace(draft, metadata={**draft.metadata, "equivalent_mutants": CLAIMS})
    task_dir = write_task(d, profile, tmp_path)
    cfg = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    eq = cfg["metadata"]["mutation"]["equivalent"]
    assert [c["id"] for c in eq] == ["m002", "m031"]  # sorted, stable
    assert eq[1]["reason"] == "0 bytes is accepted either way"
    assert "equivalent_mutants" not in cfg["metadata"]
    assert cfg["metadata"]["harbor"]["lint"]["ignore"] == ["shared-verifier"]
    if shutil.which("harbor"):
        proc = subprocess.run(["harbor", "lint", str(task_dir)], capture_output=True, text=True,
                              env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        assert proc.returncode == 0, proc.stdout + proc.stderr


def test_no_claims_no_table(tmp_path, draft, profile):
    cfg = tomllib.loads((write_task(draft, profile, tmp_path) / "task.toml").read_text(encoding="utf-8"))
    assert "mutation" not in cfg["metadata"]


@pytest.mark.parametrize("bad", [[{"id": "m1"}], [{"reason": "x"}], {"id": "m1", "reason": "x"}, ["m1"]])
def test_malformed_claims_rejected(bad):
    with pytest.raises(ValueError):
        equivalent_mutant_claims(bad)


# ------------------------------------------------------------------- assessment


def rec(i, op, killed):
    return {"id": f"m{i:03d}-{op}", "operator": op, "description": f"d{i}", "fingerprint": f"fp{i}", "killed": killed}


RECORDS = [
    rec(0, "drop-hunk", False),       # survivor, claimed equivalent (docstring)
    rec(1, "flip-compare", False),    # survivor, claimed -> needs review
    rec(2, "int-off-by-one", False),  # survivor, unclaimed
    rec(3, "int-off-by-one", True),   # killed, previously survived -> killed later
    rec(4, "swap-logic", True),       # killed, claimed -> claim ignored
    rec(5, "delete-call", True),
    {"id": "m006-x", "operator": "x", "description": "", "killed": None},  # docker error: not counted
]


def test_assess_counts_and_verdicts():
    claims = [
        {"id": "m000", "reason": "docstring only"},
        {"id": "m001-flip-compare", "reason": "looks same"},
        {"id": "m004", "reason": "wrong"},
        {"id": "m099", "reason": "stale"},
    ]
    a = assess_mutation(RECORDS, claims, previous_survivors=["m003-int-off-by-one"])
    assert (a["total"], a["killed"], a["equivalent"]) == (6, 3, 2)
    assert a["raw_score"] == pytest.approx(0.5)
    assert a["adjusted_score"] == pytest.approx(3 / 4)
    assert a["score_ok"] is False
    verdicts = {v["id"]: v for v in a["verdicts"]}
    assert verdicts["m000-drop-hunk"]["verdict"] == "equivalent" and not verdicts["m000-drop-hunk"]["needs_review"]
    assert verdicts["m001-flip-compare"]["needs_review"] is True
    assert verdicts["m002-int-off-by-one"]["verdict"] == "surviving"
    assert verdicts["m003-int-off-by-one"]["verdict"] == "killed later"
    assert "m005-delete-call" not in verdicts
    assert a["needs_review"] == ["m001-flip-compare"]
    issues = {i["id"]: i["issue"] for i in a["claim_issues"]}
    assert "kill" in issues["m004"] and "stale" in issues["m099"]


def test_assess_threshold_and_fingerprint():
    recs = [rec(i, "int-off-by-one", i < 8) for i in range(10)]
    a = assess_mutation(recs, [{"id": "m008", "reason": "r"}, {"id": "m009", "reason": "r", "fingerprint": "nope"}])
    assert a["adjusted_score"] == 1.0 and a["score_ok"] is True
    assert a["needs_review"] == ["m009-int-off-by-one"]  # fingerprint mismatch


def test_assess_no_claims_is_raw():
    a = assess_mutation(RECORDS, None)
    assert a["equivalent"] == 0 and a["adjusted_score"] == a["raw_score"]


# --------------------------------------------------------------------- work dir


def test_reset_work_dir_keeps_only_history(tmp_path):
    w = tmp_path / "task"
    (w / "jobs" / "nop").mkdir(parents=True)
    (w / "summary.json").write_text("{}")
    (w / HISTORY_FILE).write_text("{}")
    _reset_work_dir(w)
    assert sorted(p.name for p in w.iterdir()) == [HISTORY_FILE]


def test_history_tied_to_patch(tmp_path):
    path = tmp_path / HISTORY_FILE
    core._write_history(path, "patch-a", {"m001-x"})
    assert core._read_history(path, "patch-a") == ["m001-x"]
    assert core._read_history(path, "patch-b") == []


# ----------------------------------------------------------------------- report


def test_format_mutation():
    assert format_mutation(31, 40, 4) == "31/40 (78%) · 4 equivalent → 31/36 (86%) adjusted"
    assert format_mutation(31, 40) == "31/40 (78%)"
    assert format_mutation(0, 0) == "-"


def test_report_quality_does_not_change_verdict(tmp_path):
    summary = {
        "mutation_assessment": assess_mutation(RECORDS, [{"id": "m000", "reason": "docstring only"},
                                                         {"id": "m001", "reason": "same"}],
                                               ["m003-int-off-by-one"]),
    }
    summary["quality"] = {"mutation_score_ok": False, "equivalent_needs_review": ["m001-flip-compare"]}
    spath = tmp_path / "summary.json"
    spath.write_text(json.dumps(summary))
    r = ValidationResult(task_id="t1", nop_reward=0.0, oracle_reward=1.0, oracle_repeats=[1.0, 1.0, 1.0],
                         mutation_total=6, mutation_killed=3, mutation_equivalent=2, lint_ok=True,
                         gates={"g": True}, log_paths={"summary": str(spath)})
    matrix = build_matrix([r])
    t = matrix["tasks"][0]
    assert t["passed"] is True and t["quality"]["mutation_score_ok"] is False
    assert matrix["totals"]["mutation_equivalent"] == 2
    md = render_markdown(matrix)
    assert "3/6 (50%) · 2 equivalent → 3/4 (75%) adjusted" in md
    assert "**PASS**" in md and "no (review)" in md
    assert "Surviving mutants:" in md
    assert "killed later" in md and "**still surviving**" in md and "needs review" in md


def test_load_results_roundtrip(tmp_path):
    from hallmark.validation.report import load_results

    r = ValidationResult(task_id="t", nop_reward=0.0, oracle_reward=1.0, mutation_equivalent=3)
    dump(r, tmp_path / "validation_result.json")
    raw = json.loads((tmp_path / "validation_result.json").read_text())
    raw["future_field"] = 1
    (tmp_path / "validation_result.json").write_text(json.dumps(raw))
    assert load_results([tmp_path / "validation_result.json"])[0].mutation_equivalent == 3


def test_relativize_strips_the_machine_root_everywhere():
    from hallmark.validation.report import relativize

    win = r"M:\ry\Innodata\repo"
    data = {"log": win + r"\runs\r1\work\summary.json",
            "cmd": ["run -p " + win + r"\tasks\t1 -a nop -k 1"],
            "root": win, "fwd": "M:/ry/Innodata/repo/tasks/a", "n": 3}
    assert relativize(data, win) == {"log": "runs/r1/work/summary.json",
                                     "cmd": ["run -p tasks/t1 -a nop -k 1"],
                                     "root": ".", "fwd": "tasks/a", "n": 3}
    text = "/home/u/repo/tasks/t1 and /home/u/repo; /home/u/repository"
    assert relativize(text, "/home/u/repo") == "tasks/t1 and .; /home/u/repository"
    assert relativize(data, None) is data
