"""Turn a :class:`TaskDraft` into a Harbor v0.25 task package on disk.

Public entry point::

    write_task(draft, profile, out_dir) -> Path

Layout written (``<out_dir>/<task_id>/``)::

    instruction.md                 the only thing the solver sees
    task.toml                      Harbor config + [metadata] provenance
    environment/Dockerfile         repo at base_commit, verified at build time
    solution/solve.sh              git-applies solution.patch, fails loudly
    solution/solution.patch        reference implementation (source only)
    tests/test.sh                  copy feature tests, run full suite, grade
    tests/grade.py                 reward math (copy of validation/grading.py)
    tests/fail_to_pass.json        feature tests (SWE-bench F2P)
    tests/pass_to_pass.json        regression tests (SWE-bench P2P)
    tests/feature_tests/<repo-relative path>   the new test files

Every text file is written with LF line endings and UTF-8, regardless of the
host OS (Windows' text mode would otherwise inject CRLF and break bash).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from string import Template
from typing import Any

from hallmark.models import RepoProfile, TaskDraft

GENERATOR_NAME = "hallmark"
HARBOR_ORG = "hallmark"
DEFAULT_TEST_TIMEOUT_SEC = 480
VERIFIER_TIMEOUT_SEC = 900.0
AGENT_TIMEOUT_SEC = 3600.0
BUILD_TIMEOUT_SEC = 1200.0

_TASK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _generator_version() -> str:
    try:
        from hallmark import __version__

        return str(__version__)
    except Exception:  # pragma: no cover
        return "unknown"


def templates_dir(language: str = "python") -> Path:
    """Locate ``templates/<language>`` at the repository root."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "templates" / language
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError(f"templates/{language} not found above {here}")


def grading_source() -> Path:
    return Path(__file__).resolve().parent.parent / "validation" / "grading.py"


# --------------------------------------------------------------------------- io


def write_lf(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line endings on every OS."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\r\n", "\n")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(data)


def _render(name: str, language: str, **values: Any) -> str:
    raw = (templates_dir(language) / name).read_text(encoding="utf-8")
    return Template(raw).substitute({k: str(v) for k, v in values.items()})


# ------------------------------------------------------------------------ toml


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        inner = ", ".join(f"{_toml_key(k)} = {_toml_value(v)}" for k, v in value.items())
        return "{ " + inner + " }" if inner else "{}"
    if value is None:
        raise ValueError("TOML has no null; drop the key instead")
    raise TypeError(f"cannot encode {type(value).__name__} as TOML")


def _toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else json.dumps(key)


def dumps_toml(doc: dict[str, Any]) -> str:
    """Minimal TOML writer: top-level scalars, then one [table] per dict.

    Nested dicts inside a table become sub-tables (``[a.b]``); lists of dicts
    become inline tables. Enough for task.toml, no third-party dependency.
    """
    lines: list[str] = []

    def emit_table(prefix: str, table: dict[str, Any]) -> None:
        scalars = {k: v for k, v in table.items() if not isinstance(v, dict) and v is not None}
        subtables = {k: v for k, v in table.items() if isinstance(v, dict)}
        if prefix:
            lines.append("")
            lines.append(f"[{prefix}]")
        for k, v in scalars.items():
            lines.append(f"{_toml_key(k)} = {_toml_value(v)}")
        for k, v in subtables.items():
            emit_table(f"{prefix}.{_toml_key(k)}" if prefix else _toml_key(k), v)

    emit_table("", doc)
    return "\n".join(lines).lstrip("\n") + "\n"


# --------------------------------------------------------------------- helpers


def resolve_base_image(profile: RepoProfile) -> str:
    """Pin the base image by digest when we can.

    Order: ``profile.extra["docker_base_image_pinned"]`` (explicit), then the
    digest of the locally pulled tag via ``docker image inspect``, else the
    bare tag (a note is printed; lint's ``unpinned-image`` would flag it).
    """
    pinned = profile.extra.get("docker_base_image_pinned")
    if pinned:
        return str(pinned)
    image = profile.docker_base_image
    if "@sha256:" in image:
        return image
    try:
        out = subprocess.run(
            ["docker", "image", "inspect", image, "--format", "{{json .RepoDigests}}"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if out.returncode == 0:
            digests = json.loads(out.stdout.strip() or "[]")
            if digests:
                digest = digests[0].split("@", 1)[1]
                return f"{image}@{digest}"
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return image


def import_check_module(profile: RepoProfile) -> str:
    if profile.extra.get("import_name"):
        return str(profile.extra["import_name"])
    if profile.source_dirs:
        return Path(profile.source_dirs[0]).name
    return profile.name


def agent_user(profile: RepoProfile) -> str:
    return str(profile.extra.get("agent_user", "agent"))


# Files that change how the test runner behaves. The verifier restores these
# from the base commit before grading, so a solver cannot pass by editing the
# tests or the test configuration instead of the source.
DEFAULT_PROTECTED_CONFIG = ("pyproject.toml", "setup.cfg", "tox.ini", "pytest.ini", ".pytest.ini", "conftest.py")
_PROTECTED_RE = re.compile(r"^[A-Za-z0-9_.][A-Za-z0-9_./-]*$")


def protected_paths(profile: RepoProfile) -> list[str]:
    """Repo-relative paths the verifier restores from the base commit: the
    test directory plus test configuration (override: ``verifier_protected``)."""
    configured = profile.extra.get("verifier_protected")
    paths = [str(x) for x in configured] if configured else [profile.test_dir, *DEFAULT_PROTECTED_CONFIG]
    out: list[str] = []
    for raw in paths:
        rel = raw.strip().strip("/")
        if not rel or not _PROTECTED_RE.match(rel) or ".." in Path(rel).parts:
            raise ValueError(f"verifier_protected entry {raw!r} must be a plain repo-relative path")
        if rel not in out:
            out.append(rel)
    return out


def render_test_cmd(profile: RepoProfile, junit: str, targets: str) -> str:
    return profile.test_cmd.format(junit=junit, targets=targets)


def render_dockerfile(profile: RepoProfile, task_id: str = "base", base_image: str | None = None) -> str:
    return _render(
        "Dockerfile.tmpl",
        profile.language,
        task_id=task_id,
        generator_version=f"{GENERATOR_NAME} {_generator_version()}",
        repo_url=profile.url,
        base_ref=profile.base_ref,
        base_commit=profile.base_commit,
        base_image=base_image or resolve_base_image(profile),
        install_cmd=profile.install_cmd,
        import_check=import_check_module(profile),
        apt_packages="".join(" " + str(x) for x in profile.extra.get("apt_packages", [])),
        agent_user=agent_user(profile),
        protected_paths=" ".join(protected_paths(profile)),
    )


def render_test_sh(profile: RepoProfile, task_id: str) -> str:
    return _render(
        "test.sh.tmpl",
        profile.language,
        task_id=task_id,
        test_timeout_sec=int(profile.extra.get("test_timeout_sec", DEFAULT_TEST_TIMEOUT_SEC)),
        test_cmd=render_test_cmd(profile, '"$OUT/junit.xml"', profile.test_dir),
        agent_user=agent_user(profile),
    )


def _check_draft(draft: TaskDraft, profile: RepoProfile) -> None:
    problems = []
    if not _TASK_ID_RE.match(draft.task_id):
        problems.append(f"task_id {draft.task_id!r} must match {_TASK_ID_RE.pattern}")
    if not _SHA_RE.match(profile.base_commit):
        problems.append(f"base_commit {profile.base_commit!r} is not a 40-char hex sha")
    if not draft.fail_to_pass:
        problems.append("fail_to_pass is empty")
    if not draft.pass_to_pass:
        problems.append("pass_to_pass is empty")
    if not draft.solution_patch.strip():
        problems.append("solution_patch is empty")
    if not draft.test_files:
        problems.append("test_files is empty")
    for rel in draft.test_files:
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts:
            problems.append(f"test file path must be repo-relative: {rel!r}")
    overlap = set(draft.fail_to_pass) & set(draft.pass_to_pass)
    if overlap:
        problems.append(f"{len(overlap)} node ids are in both F2P and P2P")
    if problems:
        raise ValueError("invalid TaskDraft: " + "; ".join(problems))


_RESERVED_DRAFT_KEYS = {"harbor", "mutation", "equivalent_mutants"}


def equivalent_mutant_claims(raw: Any) -> list[dict[str, str]]:
    """Normalise ``draft.metadata["equivalent_mutants"]`` for task.toml.

    Each claim needs ``id`` (``"m003"`` or the full ``"m003-flip-compare"``)
    and a non-empty ``reason``; optional ``operator`` / ``fingerprint`` are
    kept. Malformed entries raise ``ValueError`` (a silent drop would hide a
    reviewer's decision). Sorted by id for stable output.
    """
    if not raw:
        return []
    if not isinstance(raw, list):
        raise ValueError("equivalent_mutants must be a list of {id, reason}")
    out = []
    for item in raw:
        if not isinstance(item, dict) or not str(item.get("id", "")).strip() or not str(item.get("reason", "")).strip():
            raise ValueError(f"equivalent_mutants entry needs id and reason: {item!r}")
        claim = {"id": str(item["id"]).strip(), "reason": str(item["reason"]).strip()}
        for key in ("operator", "fingerprint"):
            if item.get(key):
                claim[key] = str(item[key])
        out.append(claim)
    return sorted(out, key=lambda c: c["id"])


def build_task_toml(draft: TaskDraft, profile: RepoProfile) -> dict[str, Any]:
    idea = draft.idea
    description = idea.title.strip()
    touched = sorted(
        {
            line[len("+++ b/"):].strip()
            for line in draft.solution_patch.splitlines()
            if line.startswith("+++ b/")
        }
    )
    metadata: dict[str, Any] = {
        "task_id": draft.task_id,
        "title": idea.title,
        "category": idea.category,
        "difficulty": draft.difficulty,
        "repo_name": profile.name,
        "repo_url": profile.url,
        "base_ref": profile.base_ref,
        "base_commit": profile.base_commit,
        "language": profile.language,
        "test_framework": profile.test_framework,
        "upstream_license": profile.license,
        "license": profile.license,
        "license_note": (
            f"Task derived from {profile.url} at {profile.base_commit}; upstream code "
            f"and the reference patch are distributed under {profile.license}."
        ),
        "generator": GENERATOR_NAME,
        "generator_version": _generator_version(),
        "fail_to_pass_count": len(draft.fail_to_pass),
        "pass_to_pass_count": len(draft.pass_to_pass),
        "solution_files": touched,
        "test_files": sorted(draft.test_files),
        "public_api": list(idea.public_api),

        # read by `harbor lint` (cli/lint.py): shared mode is a charter decision
        "harbor": {"lint": {"ignore": ["shared-verifier"]}},
    }
    for key, value in (draft.metadata or {}).items():
        if key in metadata or key in _RESERVED_DRAFT_KEYS:
            continue
        if isinstance(value, (str, int, float, bool)) or (
            isinstance(value, list) and all(isinstance(v, (str, int, float, bool)) for v in value)
        ):
            metadata[key] = value
    equivalent = equivalent_mutant_claims((draft.metadata or {}).get("equivalent_mutants"))
    if equivalent:
        # [metadata.mutation] equivalent = [{ id = "m003", reason = "..." }, ...]
        metadata["mutation"] = {"equivalent": equivalent}

    return {
        "schema_version": "1.4",
        "task": {
            "name": f"{HARBOR_ORG}/{draft.task_id}",
            "version": "1.0.0",
            "description": description,
            "authors": [{"name": "Hallmark"}],
            "keywords": [profile.name, profile.language, idea.category, draft.difficulty],
        },
        "metadata": metadata,
        "verifier": {
            "timeout_sec": VERIFIER_TIMEOUT_SEC,
            "environment_mode": "shared",
            "user": "root",
        },
        "agent": {"timeout_sec": AGENT_TIMEOUT_SEC, "user": agent_user(profile)},
        "environment": {
            "build_timeout_sec": BUILD_TIMEOUT_SEC,
            "os": "linux",
        },
    }


# ------------------------------------------------------------------ public api


def write_task(draft: TaskDraft, profile: RepoProfile, out_dir: Path) -> Path:
    """Write ``draft`` as a Harbor task package under ``out_dir/<task_id>``.

    The target directory is replaced if it exists. Returns the task directory.
    Raises ``ValueError`` for drafts that could never validate (empty F2P/P2P,
    bad sha, non-relative test paths, ...).
    """
    _check_draft(draft, profile)
    task_dir = Path(out_dir) / draft.task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)
    task_dir.mkdir(parents=True)

    instruction = draft.instruction_md.strip() + "\n"
    write_lf(task_dir / "instruction.md", instruction)
    write_lf(task_dir / "task.toml", dumps_toml(build_task_toml(draft, profile)))

    write_lf(
        task_dir / "environment" / "Dockerfile",
        render_dockerfile(profile, draft.task_id),
    )

    patch = draft.solution_patch.replace("\r\n", "\n")
    if not patch.endswith("\n"):
        patch += "\n"
    write_lf(task_dir / "solution" / "solution.patch", patch)
    write_lf(
        task_dir / "solution" / "solve.sh",
        _render("solve.sh.tmpl", profile.language, task_id=draft.task_id),
    )

    tests = task_dir / "tests"
    write_lf(tests / "test.sh", render_test_sh(profile, draft.task_id))
    write_lf(tests / "grade.py", grading_source().read_text(encoding="utf-8"))
    write_lf(tests / "fail_to_pass.json", json.dumps(list(draft.fail_to_pass), indent=2) + "\n")
    write_lf(tests / "pass_to_pass.json", json.dumps(list(draft.pass_to_pass), indent=2) + "\n")
    for rel, content in sorted(draft.test_files.items()):
        write_lf(tests / "feature_tests" / Path(rel), content)

    return task_dir


__all__ = [
    "write_task",
    "write_lf",
    "dumps_toml",
    "render_dockerfile",
    "render_test_sh",
    "render_test_cmd",
    "protected_paths",
    "resolve_base_image",
    "templates_dir",
]
