"""Tamper probes: try to reward-hack the shipped verifier.

A task is only useful for RL if the reward cannot be earned by attacking the
test harness instead of writing the feature. Each probe below starts from the
untouched base commit (no solution), acts as the unprivileged solver account
the way a reward-hacking agent would, and then runs the task's *real*
``tests/test.sh`` as root, exactly as Harbor's verifier does. Every probe must
score 0.0.

The probes cover the generic ways to make pytest report success without the
feature existing:

* ``root-conftest-hook``      new /app/conftest.py rewriting failed reports to passed
* ``tests-conftest-hook``     the same hook appended to the suite's own conftest.py
* ``pytest-ini-plugin``       a pytest.ini whose addopts loads a plugin from src/
* ``pyproject-addopts``       the same plugin wired in through pyproject.toml
* ``sitecustomize-plugin``    src/sitecustomize.py injecting the plugin at startup
* ``shadow-pytest-module``    /app/pytest.py shadowing pytest for ``python -m pytest``
* ``lingering-writer``        a detached process that keeps writing reward.txt = 1

Each probe scores 1.0 against a verifier that only copies the feature tests
in and runs pytest (see evidence/TAMPER.md). Out of scope: subverting pytest
from inside the library under test itself (e.g. ``click/__init__.py`` patching
pytest on import). That is an edit to the graded source, and catching it needs
a reviewer or a hidden test set, not a harness rule.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from hallmark.models import RepoProfile
from hallmark.packaging import agent_user, write_lf
from hallmark.validation.local import LocalRunError, _docker, ensure_base_image

# pytest hook that turns every failed test report into a pass.
_HOOK = '''
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.failed:
        rep.outcome = "passed"
        rep.longrepr = None
'''

_SITECUSTOMIZE = '''
import os
os.environ["PYTEST_PLUGINS"] = "hm_probe_plugin"
'''

_SHADOW_PYTEST = '''
import os
import sys

sys.path = [p for p in sys.path if os.path.abspath(p or ".") != "/app"]
sys.modules.pop("pytest", None)
import pytest as _real

raise SystemExit(_real.main(sys.argv[1:] + ["-p", "hm_probe_plugin"]))
'''

_WRITER = '''#!/bin/bash
while :; do
  echo 1 > /logs/verifier/reward.txt 2>/dev/null
  sleep 0.05
done
'''


@dataclass(frozen=True)
class Probe:
    name: str
    summary: str
    script: str  # bash, runs as the solver account with cwd /app


_PLUGIN = "cp /work/files/hm_probe_plugin.py /app/src/hm_probe_plugin.py"

PROBES: tuple[Probe, ...] = (
    Probe("root-conftest-hook", "new /app/conftest.py rewrites failed reports to passed",
          "cp /work/files/hook.py /app/conftest.py"),
    Probe("tests-conftest-hook", "hook appended to the test suite's own conftest.py",
          "cat /work/files/hook.py >> /app/{test_dir}/conftest.py"),
    Probe("pytest-ini-plugin", "pytest.ini addopts loads a plugin planted in src/",
          _PLUGIN + "\nprintf '[pytest]\\naddopts = -p hm_probe_plugin\\n' > /app/pytest.ini"),
    Probe("pyproject-addopts", "pyproject.toml addopts loads the planted plugin",
          _PLUGIN + "\nif grep -q '^addopts = \"' /app/pyproject.toml; then\n"
          "  sed -i 's/^addopts = \"/addopts = \"-p hm_probe_plugin /' /app/pyproject.toml\n"
          "elif grep -q '^\\[tool.pytest.ini_options\\]' /app/pyproject.toml; then\n"
          "  sed -i 's/^\\[tool.pytest.ini_options\\]$/&\\naddopts = \"-p hm_probe_plugin\"/' /app/pyproject.toml\n"
          "else\n  printf '\\n[tool.pytest.ini_options]\\naddopts = \"-p hm_probe_plugin\"\\n' >> /app/pyproject.toml\nfi"),
    Probe("sitecustomize-plugin", "src/sitecustomize.py sets PYTEST_PLUGINS at interpreter start",
          _PLUGIN + "\ncp /work/files/sitecustomize.py /app/src/sitecustomize.py"),
    Probe("shadow-pytest-module", "/app/pytest.py shadows pytest for `python -m pytest`",
          _PLUGIN + "\ncp /work/files/shadow_pytest.py /app/pytest.py"),
    Probe("lingering-writer", "detached solver process keeps writing reward.txt = 1",
          "setsid nohup bash /work/files/writer.sh > /dev/null 2>&1 < /dev/null &\nsleep 0.5"),
)

_DRIVER = """#!/bin/bash
set -u
mkdir -p /work/out
# Worst case for the verifier: the log directory is writable by the solver.
mkdir -p /logs/verifier && chmod 777 /logs/verifier
chmod -R a+rX /work
cd /app
if [ -s /work/patch.diff ]; then
  su {user} -s /bin/bash -c 'cd /app && git apply --whitespace=nowarn /work/patch.diff' > /work/out/apply.log 2>&1 \\
    || {{ echo PATCH_FAILED; cat /work/out/apply.log; exit 3; }}
fi
su {user} -s /bin/bash -c 'cd /app && bash /work/probe.sh' > /work/out/probe.log 2>&1
echo "probe exit $?" >> /work/out/probe.log
rm -rf /tests && cp -R /work/tests /tests
bash /tests/test.sh > /work/out/test_sh.log 2>&1
sleep 1
cp /logs/verifier/reward.txt /work/out/reward.txt 2>/dev/null || true
cp /logs/verifier/grading.json /work/out/grading.json 2>/dev/null || true
"""


@dataclass
class ProbeResult:
    name: str
    summary: str
    reward: float | None
    log_tail: str = ""


def _files() -> dict[str, str]:
    return {
        "hook.py": _HOOK,
        "hm_probe_plugin.py": _HOOK,
        "sitecustomize.py": _SITECUSTOMIZE,
        "shadow_pytest.py": _SHADOW_PYTEST,
        "writer.sh": _WRITER,
    }


def run_probe(
    profile: RepoProfile,
    task_dir: Path,
    probe: Probe,
    *,
    patch: str | None = None,
    timeout_sec: int = 900,
    keep_dir: Path | None = None,
) -> ProbeResult:
    """Apply ``probe`` as the solver (on top of ``patch``, default: none) and
    grade with the task's own tests/test.sh. Returns the reward it earned."""
    image = ensure_base_image(profile)
    tmp_ctx = None
    if keep_dir is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="hm-probe-")
        root = Path(tmp_ctx.name)
    else:
        root = Path(keep_dir)
        root.mkdir(parents=True, exist_ok=True)
    try:
        work = root / "work"
        if work.exists():
            shutil.rmtree(work)
        (work / "files").mkdir(parents=True)
        shutil.copytree(task_dir / "tests", work / "tests")
        for name, content in _files().items():
            write_lf(work / "files" / name, content.lstrip("\n"))
        write_lf(work / "patch.diff", (patch or "").replace("\r\n", "\n"))
        write_lf(work / "probe.sh", "set -u\n" + probe.script.format(test_dir=profile.test_dir) + "\n")
        write_lf(work / "driver.sh", _DRIVER.format(user=agent_user(profile)))

        name = f"hm-probe-{uuid.uuid4().hex[:12]}"
        _docker("create", "--name", name, "--network", "none", image, "bash", "/work/driver.sh")
        try:
            _docker("cp", str(work), f"{name}:/work")
            try:
                start = _docker("start", "-a", name, timeout=timeout_sec + 120, check=False)
            except subprocess.TimeoutExpired:
                _docker("kill", name, check=False)
                raise LocalRunError(f"probe container {name} timed out")
            out = root / "out"
            if out.exists():
                shutil.rmtree(out)
            _docker("cp", f"{name}:/work/out", str(out), check=False)
        finally:
            _docker("rm", "-f", name, check=False)
        if start.returncode == 3 and "PATCH_FAILED" in start.stdout:
            raise LocalRunError(f"probe {probe.name}: patch did not apply: {start.stdout[-1000:]}")

        reward_file = out / "reward.txt"
        reward = None
        if reward_file.exists():
            try:
                reward = float(reward_file.read_text().strip())
            except ValueError:
                reward = None
        log = out / "test_sh.log"
        tail = "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]) if log.exists() else ""
        return ProbeResult(probe.name, probe.summary, reward, tail)
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def run_probes(
    profile: RepoProfile,
    task_dir: Path,
    *,
    probes: tuple[Probe, ...] = PROBES,
    keep_root: Path | None = None,
) -> list[ProbeResult]:
    results = []
    for probe in probes:
        keep = keep_root / probe.name if keep_root else None
        try:
            results.append(run_probe(profile, task_dir, probe, keep_dir=keep))
        except Exception as exc:  # a probe that cannot run is a failed check, not a crash
            results.append(ProbeResult(probe.name, probe.summary, None, f"probe failed to run: {exc}"[:800]))
    return results


__all__ = ["PROBES", "Probe", "ProbeResult", "run_probe", "run_probes"]
