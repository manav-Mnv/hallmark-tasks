"""Running tests for the generate -> test -> repair loop.

Two interchangeable runners:

* :class:`DockerRunner` - Sentinel's fast path
  ``taskfoundry.validation.local.run_detailed`` (``run_in_docker`` plus logs),
  i.e. the same image the Harbor verifier uses. Preferred.
* :class:`LocalRunner` - fallback when that module is unavailable: a scratch
  worktree at the base commit, installed (editable) into a private venv with the
  profile's ``install_cmd``; each run resets it, applies the patch and runs the
  profile's ``test_cmd`` on the host OS. Host results can differ from the
  container's (OS-specific tests),
  so drafts record which runner produced their test lists.

Both return :class:`TestReport`: ``node id -> outcome`` plus failure text.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from taskfoundry.models import RepoProfile
from taskfoundry.stages.gitops import apply_patch, make_worktree, reset_worktree

log = logging.getLogger("taskfoundry")

PASSED, FAILED, ERROR, SKIPPED = "passed", "failed", "error", "skipped"


@dataclass
class TestReport:
    outcomes: dict[str, str] = field(default_factory=dict)
    messages: dict[str, str] = field(default_factory=dict)   # node id -> failure text
    output: str = ""                                          # raw tail, for diagnostics

    def passed(self) -> set[str]:
        return {n for n, o in self.outcomes.items() if o == PASSED}

    def outcome(self, node: str) -> str:
        """Outcome of ``node``; a test absent from the report (e.g. collection error) failed."""
        return self.outcomes.get(node, ERROR)


class TestRunner(Protocol):
    name: str

    def run(self, patch: str, test_files: dict[str, str], targets: list[str]) -> TestReport: ...

    def run_each(self, patch: str, test_files: dict[str, str], nodes: list[str]) -> dict[str, str]:
        """Run every node in its own pytest session; ``node -> outcome``."""
        ...


# --------------------------------------------------------------------------- junit
def nodeid_from_case(classname: str, name: str, file_attr: str | None, root: Path | None) -> str:
    """Rebuild a pytest node id from a junit ``testcase``."""
    parts = classname.split(".") if classname else []
    if not parts and "." in name and "::" not in name:
        return name.replace(".", "/") + ".py"   # module-level collection error
    if file_attr:
        file_path = file_attr.replace("\\", "/")
        module_parts = Path(file_path).with_suffix("").parts
        rest = parts[len(module_parts):]
        return "::".join([file_path, *rest, name])
    # longest prefix of the dotted classname that is a real file wins
    for cut in range(len(parts), 0, -1):
        candidate = "/".join(parts[:cut]) + ".py"
        if root is None or (root / candidate).is_file():
            return "::".join([candidate, *parts[cut:], name])
    return name


def parse_junit(xml_text: str, root: Path | None = None) -> TestReport:
    report = TestReport()
    tree = ET.fromstring(xml_text)
    for case in tree.iter("testcase"):
        node = nodeid_from_case(case.get("classname", ""), case.get("name", ""),
                                case.get("file"), root)
        outcome, message = PASSED, ""
        for child in case:
            if child.tag in ("failure", FAILED):
                outcome = FAILED
            elif child.tag == ERROR:
                outcome = ERROR
            elif child.tag == SKIPPED:
                outcome = SKIPPED
            else:
                continue
            message = ((child.get("message") or "") + "\n" + (child.text or "")).strip()
        # a failing teardown adds a second record; keep the worst outcome
        if report.outcomes.get(node) in (FAILED, ERROR) and outcome == PASSED:
            continue
        report.outcomes[node] = outcome
        if message:
            report.messages[node] = message
    return report


# --------------------------------------------------------------------------- runners
class LocalRunner:
    name = "local"

    def __init__(self, profile: RepoProfile, clone: Path, work_dir: Path,
                 timeout_s: int = 900) -> None:
        self.profile = profile
        self.timeout_s = timeout_s
        self.tree = make_worktree(clone, work_dir / "exec", profile.base_commit)
        # TASKFOUNDRY_LOCAL_PYTHON: use an existing interpreter (with the test deps) and put
        # the source roots on PYTHONPATH instead of building a venv - used by unit tests.
        override = os.environ.get("TASKFOUNDRY_LOCAL_PYTHON")
        self.python = override or self._ensure_env(work_dir / "local-venv")
        self.pythonpath = os.pathsep.join(
            sorted({str((self.tree / src).parent) for src in profile.source_dirs})
        ) if override else ""

    def _ensure_env(self, env_dir: Path) -> str:
        """A private venv with the repo installed (editable) by the profile's ``install_cmd``.

        The editable install points at ``self.tree``, so a patch applied there is
        immediately visible, and package metadata exists as it does in the container.
        """
        bindir, exe = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
        python = env_dir / bindir / exe
        marker = env_dir / ".installed"
        if not marker.is_file():
            log.info("creating local test env %s", env_dir)
            subprocess.run([sys.executable, "-m", "venv", str(env_dir)], check=True,
                           capture_output=True)
            argv = shlex.split(self.profile.install_cmd)
            if argv[0] in ("pip", "pip3"):
                argv = [str(python), "-m", "pip", *argv[1:]]
            proc = subprocess.run(argv, cwd=self.tree, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")
            if proc.returncode != 0:
                raise RuntimeError(f"install_cmd failed in local env:\n{proc.stderr[-3000:]}")
            marker.write_text(self.profile.base_commit, encoding="utf-8")
        return str(python)

    def run(self, patch: str, test_files: dict[str, str], targets: list[str]) -> TestReport:
        reset_worktree(self.tree)
        apply_patch(self.tree, patch)
        for rel, content in test_files.items():
            path = self.tree / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        junit = self.tree / ".taskfoundry-junit.xml"
        junit.unlink(missing_ok=True)
        marker = "__TASKFOUNDRY_TARGETS__"
        argv: list[str] = []
        for arg in shlex.split(self.profile.test_cmd.format(junit=junit.name, targets=marker)):
            argv.extend(targets if arg == marker else [arg])  # node ids may contain spaces
        if argv and argv[0] in ("python", "python3"):
            argv[0] = self.python
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        if self.pythonpath:
            env["PYTHONPATH"] = self.pythonpath
        try:
            proc = subprocess.run(argv, cwd=self.tree, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", env=env,
                                  timeout=self.timeout_s)
            output = proc.stdout + proc.stderr
        except subprocess.TimeoutExpired:
            return TestReport(output=f"test run timed out after {self.timeout_s}s")
        if not junit.is_file():
            return TestReport(output=output[-6000:])
        report = parse_junit(junit.read_text(encoding="utf-8"), self.tree)
        report.output = output[-6000:]
        return report

    def run_each(self, patch: str, test_files: dict[str, str], nodes: list[str]) -> dict[str, str]:
        return {n: self.run(patch, test_files, [n]).outcome(n) for n in nodes}


class DockerRunner:
    """Adapter over Sentinel's Docker fast path (``validation.local.run_detailed``).

    Outcomes come from the container's junit XML; failure text for the repair
    prompt is cut out of the pytest log by test name.
    """

    name = "docker"

    def __init__(self, profile: RepoProfile) -> None:
        from taskfoundry.validation.local import run_detailed

        self.profile = profile
        self._run = run_detailed

    def run_each(self, patch: str, test_files: dict[str, str], nodes: list[str]) -> dict[str, str]:
        """One container, one pytest session per node (Sentinel's target groups)."""
        result: Any = self._run(self.profile, patch, test_files, [[n] for n in nodes])
        return {n: str(group.get(n, ERROR)).lower() for n, group in zip(nodes, result.groups)}

    def run(self, patch: str, test_files: dict[str, str], targets: list[str]) -> TestReport:
        result: Any = self._run(self.profile, patch, test_files, [targets])
        log_text = result.logs[0] if result.logs else ""
        report = TestReport(outcomes={n: str(o).lower() for n, o in result.outcomes.items()},
                            output=log_text[-6000:])
        sections = failure_sections(log_text)
        for node, outcome in report.outcomes.items():
            if outcome in (FAILED, ERROR):
                key = node.split("::", 1)[-1].replace("::", ".")
                text = sections.get(key) or sections.get(key.rsplit(".", 1)[-1])
                if text:
                    report.messages[node] = text
        if not report.outcomes and log_text:       # collection error: nothing ran
            report.messages[targets[0] if targets else ""] = log_text[-4000:]
        return report


_SECTION = re.compile(r"^_{3,} (?:ERROR collecting |ERROR at \w+ of )?(?P<name>\S.*?) _{3,}$",
                      re.MULTILINE)


def failure_sections(log_text: str, limit: int = 3000) -> dict[str, str]:
    """``{test name: failure text}`` from pytest's ``____ name ____`` report sections."""
    matches = list(_SECTION.finditer(log_text))
    sections: dict[str, str] = {}
    for match, nxt in zip(matches, [*matches[1:], None]):
        end = nxt.start() if nxt else len(log_text)
        body = log_text[match.end():end]
        body = body.split("\n=====", 1)[0]          # stop at the summary banner
        sections[match["name"].strip()] = body.strip()[-limit:]
    return sections


def make_runner(kind: str, profile: RepoProfile, clone: Path, work_dir: Path) -> TestRunner:
    """``auto`` prefers Docker (Sentinel's fast path) and falls back to the host."""
    if kind in ("auto", "docker"):
        try:
            return DockerRunner(profile)
        except ImportError as exc:
            if kind == "docker":
                raise
            log.warning("docker fast path unavailable (%s); using local runner", exc)
    return LocalRunner(profile, clone, work_dir)
