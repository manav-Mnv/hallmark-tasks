"""Shared fixtures for the stage tests: a tiny two-commit Python repo and a run context.

``mini`` stands in for click: a src-layout package with a public API, a test
suite, a changelog, and an upstream ``main`` that is one commit ahead of
the pinned base (so the novelty gate has something to find).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from taskfoundry.config import RunConfig
from taskfoundry.llm import FakeBackend, LLMClient
from taskfoundry.models import RepoProfile
from taskfoundry.stages.common import Context

CORE = '''"""Greeting helpers."""


def greet(name: str) -> str:
    """Return a friendly greeting."""
    return f"Hello, {name}!"
'''

TESTS = '''from mini import greet


def test_greet():
    assert greet("Ada") == "Hello, Ada!"
'''


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def make_mini_repo(root: Path) -> tuple[Path, str]:
    repo = root / "upstream"
    (repo / "src" / "mini").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "mini" / "__init__.py").write_text(
        '"""Mini package."""\nfrom .core import greet as greet\n', encoding="utf-8")
    (repo / "src" / "mini" / "core.py").write_text(CORE, encoding="utf-8")
    (repo / "tests" / "test_core.py").write_text(TESTS, encoding="utf-8")
    (repo / "CHANGES.md").write_text("## 1.0\n\n- Add `greet`.\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    # upstream moves on after the release we pin
    with (repo / "src" / "mini" / "core.py").open("a", encoding="utf-8") as fh:
        fh.write('\n\ndef shout_loudly(text: str) -> str:\n    return text.upper()\n')
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "upstream")
    return repo, base


@pytest.fixture
def mini(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[RepoProfile, Path]:
    repo, base = make_mini_repo(tmp_path)
    monkeypatch.setenv("TASKFOUNDRY_LOCAL_PYTHON", sys.executable)   # no venv build in tests
    profile = RepoProfile(
        name="mini", url=str(repo), base_commit=base, base_ref="1.0", language="python",
        license="MIT", docker_base_image="python:3.12-slim", install_cmd="pip install -e .",
        test_cmd="python -m pytest -p no:cacheprovider -q --junitxml={junit} {targets}",
        test_dir="tests", source_dirs=["src/mini"],
    )
    return profile, tmp_path


def make_ctx(profile: RepoProfile, root: Path, backend: FakeBackend, **overrides) -> Context:
    config = RunConfig(repo=profile.name, run_id="test-run", backend="fake", root=str(root),
                       use_gh=False, **overrides)
    llm = LLMClient(backend, models=config.model_for)
    return Context.create(config, profile, llm=llm)
