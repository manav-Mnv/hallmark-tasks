"""Thin wrapper around the ``harbor`` CLI: run a job, read rewards, lint.

Harbor 0.25 writes ``<jobs_dir>/<job_name>/`` containing ``result.json`` (job
summary) and one ``<task>__<suffix>/`` directory per trial with
``result.json`` (``verifier_result.rewards.reward``, ``exception_info``) and
``verifier/`` (our reward.txt, grading.json, junit.xml, pytest.log,
test-stdout.txt). A trial whose verifier never wrote a reward has
``verifier_result: null`` and an ``exception_info`` -> reward ``None``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

# Lint rules we deliberately accept. ``shared-verifier``: the charter fixes
# verifier.environment_mode = "shared" (SWE-bench style: tests must see the
# repo the agent edited).
ACCEPTED_LINT_RULES = ("shared-verifier",)


@dataclass
class TrialOutcome:
    trial_name: str
    reward: float | None
    exception: str | None
    trial_dir: str
    grading: dict | None = None
    reward_file: bool = False          # verifier/reward.txt exists (not reward.json)
    reward_json: bool = False          # verifier/reward.json exists (would shadow reward.txt)
    agent_exit_code: int | None = None # agent/exit-code.txt (oracle: solve.sh failed)

    @property
    def clean(self) -> bool:
        """Reward came from our reward.txt, no exception, agent exited 0."""
        return (self.reward is not None and self.exception is None and self.reward_file
                and not self.reward_json and not self.agent_exit_code)


@dataclass
class HarborJob:
    agent: str
    command: list[str]
    returncode: int
    seconds: float
    job_dir: str | None
    trials: list[TrialOutcome] = field(default_factory=list)
    log_path: str | None = None

    @property
    def rewards(self) -> list[float | None]:
        return [t.reward for t in self.trials]


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("COLUMNS", "160")
    return env


def harbor_exe() -> str:
    exe = shutil.which("harbor")
    if not exe:
        raise FileNotFoundError("`harbor` not found on PATH (pip/uv install harbor==0.25.*)")
    return exe


def read_job(job_dir: Path) -> list[TrialOutcome]:
    trials = []
    for result_path in sorted(job_dir.glob("*/result.json")):
        data = json.loads(result_path.read_text(encoding="utf-8"))
        vr = data.get("verifier_result") or {}
        rewards = vr.get("rewards") or {}
        reward = rewards.get("reward")
        exc = data.get("exception_info")
        grading_path = result_path.parent / "verifier" / "grading.json"
        grading = None
        if grading_path.exists():
            try:
                grading = json.loads(grading_path.read_text(encoding="utf-8"))
            except ValueError:
                grading = None
        trials.append(
            TrialOutcome(
                trial_name=data.get("trial_name", result_path.parent.name),
                reward=float(reward) if reward is not None else None,
                exception=(exc.get("exception_type") or str(exc)) if isinstance(exc, dict) else (str(exc) if exc else None),
                trial_dir=str(result_path.parent),
                grading=grading,
                reward_file=(result_path.parent / "verifier" / "reward.txt").is_file(),
                reward_json=(result_path.parent / "verifier" / "reward.json").is_file(),
                agent_exit_code=_exit_code(result_path.parent / "agent" / "exit-code.txt"),
            )
        )
    return trials


def _exit_code(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def run_job(
    task_dir: Path,
    agent: str,
    jobs_dir: Path,
    *,
    attempts: int = 1,
    job_name: str | None = None,
    delete: bool = False,
    timeout_sec: int = 3600,
    extra_args: list[str] | None = None,
) -> HarborJob:
    """``harbor run -p <task_dir> -a <agent> -k <attempts> -o <jobs_dir> --no-delete -y``

    (the organisers' validation command; ``delete=True`` swaps in ``--delete``).
    """
    jobs_dir = Path(jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    job_name = job_name or f"{agent}-{time.strftime('%Y%m%d-%H%M%S')}"
    cmd = [
        harbor_exe(), "run",
        "-p", str(task_dir),
        "-a", agent,
        "-k", str(attempts),
        "-o", str(jobs_dir),
        "--job-name", job_name,
        "--delete" if delete else "--no-delete",
        "-y",
        *(extra_args or []),
    ]
    if (jobs_dir / job_name).exists():
        shutil.rmtree(jobs_dir / job_name)
    start = time.monotonic()
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=timeout_sec,
    )
    seconds = time.monotonic() - start
    job_dir = jobs_dir / job_name
    log_path = jobs_dir / f"{job_name}.harbor.log"
    log_path.write_text(
        "$ " + " ".join(cmd) + "\n\n" + proc.stdout + "\n--- stderr ---\n" + proc.stderr,
        encoding="utf-8",
    )
    trials = read_job(job_dir) if job_dir.is_dir() else []
    return HarborJob(
        agent=agent,
        command=cmd,
        returncode=proc.returncode,
        seconds=round(seconds, 1),
        job_dir=str(job_dir) if job_dir.is_dir() else None,
        trials=trials,
        log_path=str(log_path),
    )


def lint(task_dir: Path, *, accepted: tuple[str, ...] = ACCEPTED_LINT_RULES) -> tuple[bool, list[dict]]:
    """Run ``harbor lint --select ALL`` and return ``(ok, findings)``.

    ``ok`` ignores the rules in ``accepted``; all findings are returned.
    """
    proc = subprocess.run(
        [harbor_exe(), "lint", "--select", "ALL", "--json", str(task_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env(),
        timeout=300,
    )
    try:
        findings = json.loads(proc.stdout or "[]")
    except ValueError:
        return False, [{"rule": "lint-crashed", "message": (proc.stdout + proc.stderr)[-2000:]}]
    blocking = [f for f in findings if f.get("rule") not in accepted]
    return not blocking, findings
