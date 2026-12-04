"""Fast local test runner: plain ``docker``, no Harbor.

Forge's generate-fix loop and the mutation checker call this many times, so
it avoids Harbor's per-trial overhead:

* the profile's base image (same Dockerfile template as the shipped task, so
  the environment is identical) is built once and cached by tag;
* each call starts one throw-away container with ``--network none``, copies
  the patch + test files in with ``docker cp`` (works for any host drive on
  Windows, no bind-mount sharing needed), applies the patch, runs pytest with
  a junit report, and copies the results back;
* outcomes are parsed with the exact same code the task's ``grade.py`` uses.

Public API::

    run_in_docker(profile, patch, test_files, targets=None) -> {node_id: outcome}
    run_detailed(...) -> LocalRun                 # outcomes + logs + exit codes
    compute_p2p(profile, patch, test_files, fail_to_pass) -> list[str]
    check_f2p_individually(profile, test_files, fail_to_pass, patch=None) -> dict
    ensure_base_image(profile) -> str            # image tag

Outcomes are ``"passed" | "failed" | "error" | "skipped"``; a requested node
id that did not run is simply absent from the dict.
"""

from __future__ import annotations

import hashlib
import shutil
import json
import subprocess
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from taskfoundry.models import RepoProfile
from taskfoundry.packaging import render_dockerfile, render_test_cmd, write_lf
from taskfoundry.validation.grading import PASSED, parse_junit

DEFAULT_TIMEOUT_SEC = 900
_build_lock = threading.Lock()


class LocalRunError(RuntimeError):
    """Docker itself failed (build error, container crash, timeout)."""


class PatchApplyError(LocalRunError):
    """``git apply`` rejected the patch inside the container."""


@dataclass
class LocalRun:
    groups: list[dict[str, str]]          # one outcome dict per target group
    exit_codes: list[int | None]
    logs: list[str]
    patch_applied: bool
    work_dir: Path | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def outcomes(self) -> dict[str, str]:
        return self.groups[0] if self.groups else {}


# ---------------------------------------------------------------- docker utils


def _docker(*args: str, timeout: float | None = None, check: bool = True, input: str | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        input=input,
    )
    if check and proc.returncode != 0:
        raise LocalRunError(
            f"docker {' '.join(args[:3])}... failed ({proc.returncode}): {proc.stderr.strip()[-2000:]}"
        )
    return proc


def base_image_tag(profile: RepoProfile) -> str:
    dockerfile = render_dockerfile(profile, "base")
    digest = hashlib.sha256(dockerfile.encode()).hexdigest()[:10]
    return f"taskfoundry/{profile.name}-base:{profile.base_commit[:12]}-{digest}"


def ensure_base_image(profile: RepoProfile, *, rebuild: bool = False, log_path: Path | None = None) -> str:
    """Build (once) and return the tag of the profile's base image."""
    tag = base_image_tag(profile)
    with _build_lock:
        if not rebuild and _docker("image", "inspect", tag, check=False).returncode == 0:
            return tag
        with tempfile.TemporaryDirectory(prefix="tf-build-") as ctx:
            write_lf(Path(ctx) / "Dockerfile", render_dockerfile(profile, "base"))
            proc = _docker("build", "-t", tag, ctx, timeout=1800, check=False)
            if log_path is not None:
                write_lf(log_path, proc.stdout + "\n" + proc.stderr)
            if proc.returncode != 0:
                raise LocalRunError(f"base image build failed:\n{proc.stderr[-4000:]}")
    return tag


# ------------------------------------------------------------------- runner


def _run_script(profile: RepoProfile, n_groups: int, timeout_sec: int) -> str:
    lines = [
        "#!/bin/bash",
        "set -u",
        "mkdir -p /work/out",
        "cd /app",
        "if [ -s /work/patch.diff ]; then",
        "  if ! git apply --whitespace=nowarn /work/patch.diff > /work/out/apply.log 2>&1; then",
        "    echo PATCH_FAILED; cat /work/out/apply.log; exit 3",
        "  fi",
        "fi",
        "if [ -d /work/feature_tests ]; then cp -R /work/feature_tests/. /app/; fi",
        'export PYTEST_ADDOPTS="-o junit_family=xunit1"',
    ]
    for i in range(n_groups):
        cmd = render_test_cmd(profile, f"/work/out/junit_{i}.xml", '"${T[@]}"')
        lines.append(f"mapfile -t T < /work/targets_{i}.txt")
        lines.append(f"timeout {timeout_sec} {cmd} > /work/out/pytest_{i}.log 2>&1")
        lines.append(f"echo $? > /work/out/exit_{i}.txt")
    return "\n".join(lines) + "\n"


def run_detailed(
    profile: RepoProfile,
    patch: str | None,
    test_files: dict[str, str] | None,
    target_groups: list[list[str]] | None = None,
    *,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    keep_dir: Path | None = None,
) -> LocalRun:
    """Run one container; each target group is a separate pytest process.

    ``target_groups=None`` runs the whole suite once (``profile.test_dir``).
    ``keep_dir``: if given, inputs and outputs are kept there for inspection.
    """
    image = ensure_base_image(profile)
    groups = target_groups or [[profile.test_dir]]
    tmp_ctx = None
    if keep_dir is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="tf-run-")
        root = Path(tmp_ctx.name)
    else:
        root = Path(keep_dir)
        root.mkdir(parents=True, exist_ok=True)
    try:
        work = root / "work"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        write_lf(work / "patch.diff", (patch or "").replace("\r\n", "\n"))
        for rel, content in (test_files or {}).items():
            write_lf(work / "feature_tests" / rel, content)
        for i, targets in enumerate(groups):
            write_lf(work / f"targets_{i}.txt", "".join(t + "\n" for t in targets))
        write_lf(work / "run.sh", _run_script(profile, len(groups), timeout_sec))

        name = f"tf-local-{uuid.uuid4().hex[:12]}"
        _docker("create", "--name", name, "--network", "none", image, "bash", "/work/run.sh")
        try:
            _docker("cp", str(work), f"{name}:/work")
            try:
                start = _docker(
                    "start", "-a", name,
                    timeout=timeout_sec * len(groups) + 120, check=False,
                )
            except subprocess.TimeoutExpired:
                _docker("kill", name, check=False)
                raise LocalRunError(f"container {name} timed out")
            out_dir = root / "out"
            if out_dir.exists():
                shutil.rmtree(out_dir)
            _docker("cp", f"{name}:/work/out", str(out_dir), check=False)
        finally:
            _docker("rm", "-f", name, check=False)

        if start.returncode == 3 and "PATCH_FAILED" in start.stdout:
            raise PatchApplyError(start.stdout.strip()[-3000:])
        if start.returncode not in (0,):
            raise LocalRunError(f"run.sh exited {start.returncode}: {start.stdout[-2000:]} {start.stderr[-2000:]}")

        outcomes, codes, logs = [], [], []
        for i in range(len(groups)):
            junit = out_dir / f"junit_{i}.xml"
            try:
                outcomes.append(parse_junit(str(junit)))
            except Exception:
                outcomes.append({})
            code_file = out_dir / f"exit_{i}.txt"
            codes.append(int(code_file.read_text().strip()) if code_file.exists() else None)
            log_file = out_dir / f"pytest_{i}.log"
            logs.append(log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else "")
        return LocalRun(
            groups=outcomes,
            exit_codes=codes,
            logs=logs,
            patch_applied=bool(patch and patch.strip()),
            work_dir=None if tmp_ctx else root,
        )
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def run_in_docker(
    profile: RepoProfile,
    patch: str | None,
    test_files: dict[str, str] | None,
    targets: list[str] | None = None,
    *,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> dict[str, str]:
    """Apply ``patch`` at base, add ``test_files``, run ``targets`` (default:
    the whole suite) once, and return ``{node_id: outcome}``.

    Raises :class:`PatchApplyError` if the patch does not apply and
    :class:`LocalRunError` on Docker failures.
    """
    run = run_detailed(profile, patch, test_files, [targets] if targets else None, timeout_sec=timeout_sec)
    return run.outcomes


def read_base_files(profile: RepoProfile, paths: list[str]) -> dict[str, str | None]:
    """Contents of repo files at the base commit (``None`` if absent), read
    from the cached base image so no host checkout is needed."""
    if not paths:
        return {}
    image = ensure_base_image(profile)
    script = "\n".join(
        [
            "import json, os, sys",
            "out = {}",
            "for p in json.loads(sys.stdin.read()):",
            "    f = os.path.join('/app', p)",
            "    out[p] = open(f, encoding='utf-8', newline='').read() if os.path.isfile(f) else None",
            "sys.stdout.write(json.dumps(out))",
        ]
    )
    proc = _docker(
        "run", "--rm", "-i", "--network", "none", image, "python", "-c", script,
        input=json.dumps(list(paths)), timeout=120,
    )
    return json.loads(proc.stdout)


# --------------------------------------------------------------- task helpers


def compute_p2p(
    profile: RepoProfile,
    patch: str,
    test_files: dict[str, str],
    fail_to_pass: list[str],
) -> list[str]:
    """Pass-to-pass list: every node id that passes both at base (with the
    feature tests present) and with the patch, minus the F2P ids. Sorted."""
    base = run_in_docker(profile, None, test_files)
    after = run_in_docker(profile, patch, test_files)
    f2p = set(fail_to_pass)
    return sorted(
        n for n, o in base.items()
        if o == PASSED and after.get(n) == PASSED and n not in f2p
    )


def check_f2p_individually(
    profile: RepoProfile,
    test_files: dict[str, str],
    fail_to_pass: list[str],
    patch: str | None = None,
) -> dict[str, dict[str, str]]:
    """Run each F2P node id in its own pytest process.

    Returns ``{node_id: {"base": outcome, "patched": outcome}}`` ("missing"
    when it did not run; "patched" only when ``patch`` is given). A good F2P
    test has base != "passed" and patched == "passed".
    """
    groups = [[n] for n in fail_to_pass]
    base_run = run_detailed(profile, None, test_files, groups)
    result = {n: {"base": base_run.groups[i].get(n, "missing")} for i, n in enumerate(fail_to_pass)}
    if patch:
        patched_run = run_detailed(profile, patch, test_files, groups)
        for i, n in enumerate(fail_to_pass):
            result[n]["patched"] = patched_run.groups[i].get(n, "missing")
    return result


def f2p_individual_ok(check: dict[str, dict[str, str]]) -> bool:
    return all(
        v["base"] != PASSED and v.get("patched", PASSED) == PASSED for v in check.values()
    )


__all__ = [
    "LocalRun",
    "LocalRunError",
    "PatchApplyError",
    "base_image_tag",
    "ensure_base_image",
    "run_in_docker",
    "run_detailed",
    "compute_p2p",
    "read_base_files",
    "check_f2p_individually",
    "f2p_individual_ok",
]
