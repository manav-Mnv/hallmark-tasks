"""``validate_task``: everything we check before a task package ships.

Checks, in order (each recorded even if an earlier one fails):

1. structural gates  (files present, base_commit is 40 hex and matches the
   profile + Dockerfile, metadata/licence present, F2P/P2P non-empty and
   disjoint, LF line endings, instruction does not leak test names)
2. ``harbor lint --select ALL`` (``shared-verifier`` accepted by charter)
3. fast-path checks in plain Docker with ``--network none``:
   reference patch scores 1.0 offline; every F2P test fails at base when run
   on its own and passes with the patch on its own
4. ``harbor run -a nop -k 1``    -> must be 0.0
5. ``harbor run -a oracle -k 3`` -> must be 1.0 on all three attempts
6. mutation testing of the reference patch (see ``mutation.py``)

All logs live under ``<work_dir>/<task_id>/``; paths are returned in
``ValidationResult.log_paths`` and a ``summary.json`` with timings and
per-mutant outcomes is written next to them.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

from hallmark.models import RepoProfile, ValidationResult, dump
from hallmark.validation import harbor_run, local, mutation
from hallmark.validation.grading import compute_reward

REQUIRED_FILES = (
    "instruction.md",
    "task.toml",
    "environment/Dockerfile",
    "solution/solve.sh",
    "solution/solution.patch",
    "tests/test.sh",
    "tests/grade.py",
    "tests/fail_to_pass.json",
    "tests/pass_to_pass.json",
)
LF_FILES = ("solution/solve.sh", "tests/test.sh", "solution/solution.patch", "environment/Dockerfile")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


# ------------------------------------------------------------------ loading


def load_task(task_dir: Path) -> dict[str, Any]:
    task_dir = Path(task_dir)
    feature_root = task_dir / "tests" / "feature_tests"
    test_files = {
        p.relative_to(feature_root).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(feature_root.rglob("*")) if p.is_file()
    } if feature_root.is_dir() else {}

    def _json(rel: str) -> Any:
        path = task_dir / rel
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []

    config = {}
    if (task_dir / "task.toml").exists():
        config = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    patch_path = task_dir / "solution" / "solution.patch"
    return {
        "config": config,
        "instruction": (task_dir / "instruction.md").read_text(encoding="utf-8")
        if (task_dir / "instruction.md").exists() else "",
        "patch": patch_path.read_bytes().decode("utf-8") if patch_path.exists() else "",
        "test_files": test_files,
        "fail_to_pass": _json("tests/fail_to_pass.json"),
        "pass_to_pass": _json("tests/pass_to_pass.json"),
    }


# -------------------------------------------------------------------- gates


def leaked_test_names(instruction: str, test_files: dict[str, str], node_ids: list[str]) -> list[str]:
    """Test file names, test module stems and test function names that
    appear in the instruction text."""
    text = instruction.lower()
    needles: set[str] = set()
    for rel in test_files:
        name = Path(rel).name.lower()
        needles.update({name, Path(rel).stem.lower(), rel.lower()})
    for node in node_ids:
        parts = node.split("::")
        needles.add(node.lower())
        for part in parts[1:]:
            needles.add(re.sub(r"\[.*$", "", part).lower())
    return sorted(n for n in needles if n and re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", text))


def structural_gates(task_dir: Path, profile: RepoProfile, task: dict[str, Any]) -> tuple[dict[str, bool], list[str]]:
    task_dir = Path(task_dir)
    notes: list[str] = []
    gates: dict[str, bool] = {}

    missing = [f for f in REQUIRED_FILES if not (task_dir / f).is_file()]
    if not task["test_files"]:
        missing.append("tests/feature_tests/**")
    gates["files_present"] = not missing
    if missing:
        notes.append(f"missing files: {missing}")

    meta = task["config"].get("metadata", {})
    sha = str(meta.get("base_commit", ""))
    dockerfile = (task_dir / "environment" / "Dockerfile").read_text(encoding="utf-8") \
        if (task_dir / "environment" / "Dockerfile").exists() else ""
    gates["base_commit_pinned"] = bool(
        _SHA_RE.match(sha) and sha == profile.base_commit and sha in dockerfile
    )
    if not gates["base_commit_pinned"]:
        notes.append(f"base_commit {sha!r} invalid / not matching profile or Dockerfile")

    gates["metadata_complete"] = all(meta.get(k) for k in ("repo_url", "base_commit", "license", "base_ref"))
    gates["verifier_shared"] = task["config"].get("verifier", {}).get("environment_mode") == "shared"

    f2p, p2p = task["fail_to_pass"], task["pass_to_pass"]
    gates["f2p_nonempty"] = bool(f2p)
    gates["p2p_nonempty"] = bool(p2p)
    gates["f2p_p2p_disjoint"] = not (set(f2p) & set(p2p))

    crlf = [f for f in LF_FILES if (task_dir / f).exists() and b"\r" in (task_dir / f).read_bytes()]
    gates["lf_line_endings"] = not crlf
    if crlf:
        notes.append(f"CRLF found in {crlf}")

    leaks = leaked_test_names(task["instruction"], task["test_files"], f2p)
    gates["instruction_no_test_leak"] = not leaks
    if leaks:
        notes.append(f"instruction mentions test names: {leaks}")
    gates["instruction_nonempty"] = len(task["instruction"].strip()) > 80
    return gates, notes


# ----------------------------------------------------------------- mutation


def run_mutation(
    profile: RepoProfile,
    task: dict[str, Any],
    out_dir: Path,
    *,
    max_mutants: int = 40,
    workers: int = 4,
) -> dict[str, Any]:
    """Generate mutants of the reference patch and grade each one with the
    task's own F2P/P2P lists in the offline fast path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    patch = task["patch"]
    base_files = local.read_base_files(profile, mutation.touched_base_paths(patch))
    mutants = mutation.generate_mutants(patch, base_files, max_mutants=max_mutants)
    f2p, p2p = task["fail_to_pass"], task["pass_to_pass"]

    def grade(m: mutation.Mutant) -> dict[str, Any]:
        (out_dir / f"{m.mutant_id}.patch").write_bytes(m.patch.encode("utf-8"))
        rec: dict[str, Any] = {
            "id": m.mutant_id, "operator": m.operator, "description": m.description,
            "fingerprint": m.fingerprint,
        }
        try:
            outcomes = local.run_in_docker(profile, m.patch, task["test_files"])
            reward, report = compute_reward(outcomes or None, f2p, p2p)
            rec.update(
                reward=reward,
                killed=reward < 1.0,
                status=report["status"],
                f2p_passed=report.get("f2p_passed"),
                p2p_failed=len(report["p2p_failed"]),
            )
        except local.PatchApplyError as exc:
            rec.update(reward=None, killed=None, status="invalid-patch", error=str(exc)[-500:])
        except Exception as exc:  # docker trouble: record, do not count
            rec.update(reward=None, killed=None, status="error", error=f"{type(exc).__name__}: {exc}"[-500:])
        return rec

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        records = list(pool.map(grade, mutants))
    counted = [r for r in records if r["killed"] is not None]
    summary = {
        "total": len(counted),
        "killed": sum(1 for r in counted if r["killed"]),
        "generated": len(mutants),
        "mutator_version": mutation.MUTATOR_VERSION,
        "patch_sha256": hashlib.sha256(patch.encode("utf-8")).hexdigest(),
        "invalid_or_error": len(records) - len(counted),
        "by_operator": {},
        "survivors": [r for r in counted if not r["killed"]],
        "mutants": records,
    }
    for r in counted:
        slot = summary["by_operator"].setdefault(r["operator"], {"total": 0, "killed": 0})
        slot["total"] += 1
        slot["killed"] += int(bool(r["killed"]))
    (out_dir / "mutation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


# ------------------------------------------------------- equivalence review

#: An "equivalent" claim on these operators is suspicious: flipping a
#: comparison, a boolean, and/or, or deleting a raise almost always changes
#: behaviour, so the report flags such claims "needs review".
NEEDS_REVIEW_OPERATORS = frozenset({"flip-compare", "swap-bool", "swap-logic", "delete-raise"})
#: Quality bar for the adjusted mutation score. Reported, never part of ``passed``.
MUTATION_SCORE_THRESHOLD = 0.80
HISTORY_FILE = "mutation_history.json"


def _claim_matches(claim_id: str, mutant_id: str) -> bool:
    return claim_id == mutant_id or claim_id == mutant_id.split("-", 1)[0]


def assess_mutation(
    records: list[dict[str, Any]],
    claims: list[dict[str, Any]] | None,
    previous_survivors: list[str] | tuple[str, ...] = (),
    *,
    threshold: float = MUTATION_SCORE_THRESHOLD,
) -> dict[str, Any]:
    """Combine raw mutant outcomes with reviewer equivalence claims.

    * ``killed`` / ``total`` stay raw (errors and invalid patches excluded).
    * ``equivalent`` = survivors whose id appears in ``claims``.
    * ``adjusted_score`` = killed / (total - equivalent).
    * every survivor and every previously-surviving mutant gets a verdict:
      ``killed later`` | ``equivalent`` | ``surviving``.
    * claims on suspicious operators or with a stale fingerprint are flagged
      ``needs_review``; claims that match no survivor are listed in
      ``claim_issues`` and ignored.
    """
    claims = list(claims or [])
    counted = [r for r in records if r.get("killed") is not None]
    by_id = {r["id"]: r for r in counted}
    previous = set(previous_survivors)
    verdicts: list[dict[str, Any]] = []
    used_claims: set[int] = set()
    equivalent = 0
    for r in counted:
        was_survivor = r["id"] in previous
        if r["killed"]:
            if was_survivor:
                verdicts.append({**_brief(r), "verdict": "killed later"})
            continue
        idx = next((i for i, c in enumerate(claims) if _claim_matches(str(c.get("id")), r["id"])), None)
        if idx is None:
            verdicts.append({**_brief(r), "verdict": "surviving"})
            continue
        used_claims.add(idx)
        claim = claims[idx]
        equivalent += 1
        review = []
        if r["operator"] in NEEDS_REVIEW_OPERATORS:
            review.append(f"operator {r['operator']} rarely preserves behaviour")
        if claim.get("fingerprint") and claim["fingerprint"] != r.get("fingerprint"):
            review.append("fingerprint mismatch: claim was made for a different mutant")
        verdicts.append({
            **_brief(r),
            "verdict": "equivalent",
            "reason": claim.get("reason", ""),
            "needs_review": bool(review),
            "review_reasons": review,
        })
    claim_issues = []
    for i, c in enumerate(claims):
        if i in used_claims:
            continue
        cid = str(c.get("id"))
        hit = next((r for r in counted if _claim_matches(cid, r["id"])), None)
        if hit is not None and hit["killed"]:
            claim_issues.append({"id": cid, "issue": "claimed equivalent but the tests kill it (claim ignored)"})
        elif hit is None:
            claim_issues.append({"id": cid, "issue": "no mutant with this id in this run (stale claim, ignored)"})
    total = len(counted)
    killed = sum(1 for r in counted if r["killed"])
    denom = total - equivalent
    adjusted = killed / denom if denom else None
    return {
        "total": total,
        "killed": killed,
        "equivalent": equivalent,
        "raw_score": killed / total if total else None,
        "adjusted_score": adjusted,
        "threshold": threshold,
        "score_ok": (adjusted is None and total > 0) or (adjusted is not None and adjusted >= threshold),
        "verdicts": sorted(verdicts, key=lambda v: v["id"]),
        "needs_review": sorted(v["id"] for v in verdicts if v.get("needs_review")),
        "claim_issues": claim_issues,
        "known_ids": sorted(by_id),
    }


def _brief(r: dict[str, Any]) -> dict[str, Any]:
    return {k: r.get(k) for k in ("id", "operator", "description", "fingerprint")}


def _read_history(path: Path, patch: str) -> list[str]:
    """Ids that survived in an earlier run of the *same* reference patch."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if data.get("mutator_version") != mutation.MUTATOR_VERSION or data.get(
        "patch_sha256"
    ) != hashlib.sha256(patch.encode("utf-8")).hexdigest():
        return []
    return list(data.get("ever_survived", []))


def _write_history(path: Path, patch: str, ever_survived: set[str]) -> None:
    path.write_text(json.dumps({
        "mutator_version": mutation.MUTATOR_VERSION,
        "patch_sha256": hashlib.sha256(patch.encode("utf-8")).hexdigest(),
        "ever_survived": sorted(ever_survived),
    }, indent=2), encoding="utf-8")


def _reset_work_dir(wdir: Path) -> None:
    """Fresh work dir for a re-validation: everything from the previous run is
    removed (no stale jobs, mutants or JSON can be read back), except the
    mutation history used to report "killed later"."""
    if wdir.exists():
        for child in wdir.iterdir():
            if child.name == HISTORY_FILE:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    wdir.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------------- public


def validate_task(
    task_dir: Path,
    profile: RepoProfile,
    work_dir: Path,
    *,
    mutation: bool = True,
    harbor: bool = True,
    oracle_attempts: int = 3,
    max_mutants: int = 40,
    mutation_workers: int = 4,
    tamper: bool = True,
) -> ValidationResult:
    """Validate one task package. Never raises for task problems; failures
    are recorded in gates/notes. ``harbor=False`` skips the Harbor runs
    (useful for quick iteration; the result then cannot ``passed``)."""
    task_dir = Path(task_dir).resolve()
    task = load_task(task_dir)
    task_id = task["config"].get("metadata", {}).get("task_id") or task_dir.name
    wdir = Path(work_dir).resolve() / task_id
    _reset_work_dir(wdir)
    timings: dict[str, float] = {}
    summary: dict[str, Any] = {"task_id": task_id, "task_dir": str(task_dir)}

    result = ValidationResult(task_id=task_id, nop_reward=None, oracle_reward=None)

    gates, notes = structural_gates(task_dir, profile, task)
    result.gates.update(gates)
    result.notes.extend(notes)

    # lint
    t0 = time.monotonic()
    try:
        ok, findings = harbor_run.lint(task_dir)
    except Exception as exc:
        ok, findings = False, [{"rule": "lint-crashed", "message": str(exc)}]
    timings["lint"] = round(time.monotonic() - t0, 1)
    result.lint_ok = ok
    (wdir / "lint.json").write_text(json.dumps(findings, indent=2), encoding="utf-8")
    result.log_paths["lint"] = str(wdir / "lint.json")
    accepted = sorted({f["rule"] for f in findings if f.get("rule") in harbor_run.ACCEPTED_LINT_RULES})
    if accepted:
        result.notes.append(f"lint: accepted by design: {accepted}")
    for f in findings:
        if f.get("rule") not in harbor_run.ACCEPTED_LINT_RULES:
            result.notes.append(f"lint: {f.get('rule')}: {f.get('message')}")

    can_run = gates.get("files_present") and gates.get("f2p_nonempty")

    # fast path: reference offline + F2P individually
    if can_run:
        t0 = time.monotonic()
        try:
            outcomes = local.run_in_docker(profile, task["patch"], task["test_files"])
            reward, report = compute_reward(outcomes or None, task["fail_to_pass"], task["pass_to_pass"])
            result.gates["reference_offline_reward_1"] = reward == 1.0
            if reward != 1.0:
                result.notes.append(f"fast path reference reward {reward}: {report['status']}")
        except Exception as exc:
            result.gates["reference_offline_reward_1"] = False
            result.notes.append(f"fast path reference run failed: {exc}"[:500])
        timings["fastpath_reference"] = round(time.monotonic() - t0, 1)

        t0 = time.monotonic()
        try:
            check = local.check_f2p_individually(
                profile, task["test_files"], task["fail_to_pass"], patch=task["patch"]
            )
            (wdir / "f2p_individual.json").write_text(json.dumps(check, indent=2), encoding="utf-8")
            result.log_paths["f2p_individual"] = str(wdir / "f2p_individual.json")
            result.gates["f2p_fail_individually_at_base"] = all(v["base"] != "passed" for v in check.values())
            result.gates["f2p_pass_individually_with_patch"] = all(v.get("patched") == "passed" for v in check.values())
            bad = {k: v for k, v in check.items() if v["base"] == "passed" or v.get("patched") != "passed"}
            if bad:
                result.notes.append(f"F2P individual check failures: {bad}"[:800])
        except Exception as exc:
            result.gates["f2p_fail_individually_at_base"] = False
            result.notes.append(f"F2P individual check failed to run: {exc}"[:500])
        timings["fastpath_f2p_individual"] = round(time.monotonic() - t0, 1)

    # harbor nop / oracle
    if harbor and can_run:
        jobs = wdir / "jobs"
        nop = harbor_run.run_job(task_dir, "nop", jobs, attempts=1, job_name="nop")
        timings["harbor_nop"] = nop.seconds
        result.nop_reward = nop.rewards[0] if nop.rewards else None
        result.log_paths["nop_job"] = nop.job_dir or ""
        result.log_paths["nop_log"] = nop.log_path or ""
        # a 0.0 only counts if our verifier really wrote it (Harbor scores a
        # missing reward / crashed trial as 0 in its metrics)
        result.gates["nop_trial_clean"] = bool(nop.trials) and all(
            t.exception is None and t.reward_file and not t.reward_json for t in nop.trials
        )
        if nop.returncode != 0 or any(t.exception for t in nop.trials):
            result.notes.append(f"nop: rc={nop.returncode} exceptions={[t.exception for t in nop.trials]}")

        oracle = harbor_run.run_job(task_dir, "oracle", jobs, attempts=oracle_attempts, job_name="oracle")
        timings["harbor_oracle"] = oracle.seconds
        result.oracle_repeats = oracle.rewards
        result.oracle_reward = oracle.rewards[0] if oracle.rewards else None
        result.log_paths["oracle_job"] = oracle.job_dir or ""
        result.log_paths["oracle_log"] = oracle.log_path or ""
        result.gates["oracle_stable"] = len(oracle.rewards) == oracle_attempts and all(
            r == 1.0 for r in oracle.rewards
        )
        # solve.sh failing only writes agent/exit-code.txt; Harbor does not fail the trial
        result.gates["oracle_trials_clean"] = bool(oracle.trials) and all(t.clean for t in oracle.trials)
        bad = [(t.trial_name, t.exception, t.agent_exit_code) for t in oracle.trials if not t.clean]
        if bad:
            result.notes.append(f"oracle trials not clean (name, exception, solve.sh exit): {bad}")
        if oracle.returncode != 0 or any(t.exception for t in oracle.trials):
            result.notes.append(f"oracle: rc={oracle.returncode} exceptions={[t.exception for t in oracle.trials]}")
        summary["harbor"] = {
            "nop": {"rewards": nop.rewards, "seconds": nop.seconds, "command": " ".join(nop.command[1:])},
            "oracle": {"rewards": oracle.rewards, "seconds": oracle.seconds, "command": " ".join(oracle.command[1:])},
        }
    elif not harbor:
        result.notes.append("harbor runs skipped (harbor=False)")

    # tamper probes: reward-hack attempts against the real tests/test.sh
    if tamper and can_run:
        t0 = time.monotonic()
        from hallmark.validation.tamper import run_probes

        probes = run_probes(profile, task_dir)
        result.tamper_probes = {p.name: p.reward for p in probes}
        result.gates["tamper_probes_score_0"] = all(p.reward == 0.0 for p in probes)
        for p in probes:
            if p.reward != 0.0:
                result.notes.append(f"tamper probe {p.name} earned reward {p.reward}: {p.log_tail[-400:]}")
        summary["tamper_probes"] = [
            {"name": p.name, "summary": p.summary, "reward": p.reward} for p in probes
        ]
        timings["tamper_probes"] = round(time.monotonic() - t0, 1)

    # mutation
    if mutation and can_run:
        t0 = time.monotonic()
        try:
            msum = run_mutation(
                profile, task, wdir / "mutation", max_mutants=max_mutants, workers=mutation_workers
            )
            result.mutation_total = msum["total"]
            result.mutation_killed = msum["killed"]
            claims = (task["config"].get("metadata", {}).get("mutation", {}) or {}).get("equivalent", [])
            history_path = wdir / HISTORY_FILE
            previous = _read_history(history_path, task["patch"])
            assessment = assess_mutation(msum["mutants"], claims, previous)
            result.mutation_equivalent = assessment["equivalent"]
            summary["mutation_assessment"] = assessment
            summary["quality"] = {
                "mutation_score_ok": assessment["score_ok"],
                "mutation_raw_score": assessment["raw_score"],
                "mutation_adjusted_score": assessment["adjusted_score"],
                "mutation_threshold": assessment["threshold"],
                "equivalent_needs_review": assessment["needs_review"],
            }
            _write_history(history_path, task["patch"], set(previous) | {s["id"] for s in msum["survivors"]})
            if assessment["needs_review"]:
                result.notes.append(f"equivalence claims needing review: {assessment['needs_review']}")
            for issue in assessment["claim_issues"]:
                result.notes.append(f"equivalence claim {issue['id']}: {issue['issue']}")
            result.log_paths["mutation"] = str(wdir / "mutation" / "mutation.json")
            summary["mutation"] = {k: v for k, v in msum.items() if k != "mutants"}
            still = [v for v in assessment["verdicts"] if v["verdict"] == "surviving"]
            if still:
                result.notes.append(
                    f"{len(still)} surviving mutant(s), see report: "
                    + "; ".join(f"{v['id']} {v['description']}" for v in still[:5])
                )
        except Exception as exc:
            result.notes.append(f"mutation testing failed: {type(exc).__name__}: {exc}"[:500])
        timings["mutation"] = round(time.monotonic() - t0, 1)

    summary["timings_sec"] = timings
    summary["result"] = asdict(result)
    (wdir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    result.log_paths["summary"] = str(wdir / "summary.json")
    dump(result, wdir / "validation_result.json")
    return result
