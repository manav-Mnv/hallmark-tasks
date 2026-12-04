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

import json
import re
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

from taskfoundry.models import RepoProfile, ValidationResult, dump
from taskfoundry.validation import harbor_run, local, mutation
from taskfoundry.validation.grading import compute_reward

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
        rec: dict[str, Any] = {"id": m.mutant_id, "operator": m.operator, "description": m.description}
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
) -> ValidationResult:
    """Validate one task package. Never raises for task problems; failures
    are recorded in gates/notes. ``harbor=False`` skips the Harbor runs
    (useful for quick iteration; the result then cannot ``passed``)."""
    task_dir = Path(task_dir).resolve()
    task = load_task(task_dir)
    task_id = task["config"].get("metadata", {}).get("task_id") or task_dir.name
    wdir = Path(work_dir).resolve() / task_id
    wdir.mkdir(parents=True, exist_ok=True)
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

    # mutation
    if mutation and can_run:
        t0 = time.monotonic()
        try:
            msum = run_mutation(
                profile, task, wdir / "mutation", max_mutants=max_mutants, workers=mutation_workers
            )
            result.mutation_total = msum["total"]
            result.mutation_killed = msum["killed"]
            result.log_paths["mutation"] = str(wdir / "mutation" / "mutation.json")
            summary["mutation"] = {k: v for k, v in msum.items() if k != "mutants"}
            if msum["survivors"]:
                result.notes.append(
                    "surviving mutants: " + "; ".join(s["description"] for s in msum["survivors"][:8])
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
