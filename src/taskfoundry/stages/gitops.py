"""Thin, explicit git helpers: cached clones, scratch worktrees, patch checks."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from taskfoundry.models import RepoProfile

log = logging.getLogger("taskfoundry")


class GitError(RuntimeError):
    pass


def git(args: list[str], cwd: Path, *, stdin: str | None = None, timeout: int = 300,
        check: bool = True) -> subprocess.CompletedProcess[str]:
    # bytes in/out: text-mode pipes on Windows would turn a patch's LF into CRLF
    raw = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "advice.detachedHead=false", *args],
        cwd=cwd, input=stdin.encode("utf-8") if stdin is not None else None,
        capture_output=True, timeout=timeout,
    )
    proc = subprocess.CompletedProcess(
        raw.args, raw.returncode, raw.stdout.decode("utf-8", "replace"),
        raw.stderr.decode("utf-8", "replace"),
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()[:2000]}")
    return proc


def clone_source(profile: RepoProfile) -> str:
    """Where to clone from: a local mirror if configured (fast, offline), else the URL."""
    suffix = re.sub(r"\W", "_", profile.name).upper()
    env_name = f"TASKFOUNDRY_CLONE_FROM_{suffix}"
    return os.environ.get(env_name) or os.environ.get("TASKFOUNDRY_CLONE_FROM") or profile.url


def ensure_clone(profile: RepoProfile, cache_dir: Path) -> Path:
    """A clone of the repo checked out (detached) at ``profile.base_commit``."""
    path = cache_dir / "repos" / profile.name
    if not (path / ".git").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        source = clone_source(profile)
        log.info("cloning %s -> %s", source, path)
        git(["clone", "-q", "--no-checkout", source, str(path)], cwd=path.parent, timeout=1800)
        git(["config", "core.autocrlf", "false"], cwd=path)
    if git(["cat-file", "-e", f"{profile.base_commit}^{{commit}}"], cwd=path,
           check=False).returncode != 0:
        git(["fetch", "-q", "origin", profile.base_commit], cwd=path, timeout=600)
    # Always force the checkout. After `clone --no-checkout` from a mirror whose
    # HEAD is already the base commit, HEAD matches but the working tree is empty,
    # so comparing HEAD alone is not enough.
    git(["checkout", "-q", "--force", "--detach", profile.base_commit], cwd=path)
    if git(["status", "--porcelain", "--untracked-files=no"], cwd=path).stdout.strip():
        raise RuntimeError(f"cached clone at {path} is not clean at {profile.base_commit}")
    return path


def upstream_ref(clone: Path, profile: RepoProfile) -> str | None:
    """Fetch the upstream default branch into a private ref; fall back to what we have.

    Returns a ref name usable with ``git grep``, or ``None`` if nothing is available.
    """
    branch = str(profile.extra.get("upstream_branch", "main"))
    ref = f"refs/taskfoundry/upstream-{branch}"
    fetched = git(["fetch", "-q", profile.url, f"+refs/heads/{branch}:{ref}"],
                  cwd=clone, timeout=300, check=False)
    if fetched.returncode == 0:
        return ref
    log.warning("could not fetch upstream %s (%s); using local refs", branch,
                fetched.stderr.strip()[:200])
    for candidate in (ref, f"refs/remotes/origin/{branch}"):
        if git(["rev-parse", "--verify", "-q", candidate], cwd=clone, check=False).returncode == 0:
            return candidate
    return None


def make_worktree(clone: Path, path: Path, commit: str) -> Path:
    """Fresh detached worktree at ``commit`` (replaces any previous one at ``path``)."""
    if path.exists():
        git(["worktree", "remove", "--force", str(path)], cwd=clone, check=False)
        shutil.rmtree(path, ignore_errors=True)
    git(["worktree", "prune"], cwd=clone, check=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    git(["worktree", "add", "-q", "--detach", str(path), commit], cwd=clone)
    return path


def reset_worktree(path: Path) -> None:
    git(["reset", "-q", "--hard"], cwd=path)
    git(["clean", "-q", "-fd"], cwd=path)


def apply_check(path: Path, patch: str) -> str | None:
    """``None`` if ``patch`` applies cleanly to the worktree, else git's error text."""
    if not patch.strip():
        return None
    proc = git(["apply", "--check", "--whitespace=nowarn", "-"], cwd=path, stdin=patch,
               check=False)
    return None if proc.returncode == 0 else proc.stderr.strip()


def apply_patch(path: Path, patch: str) -> None:
    if patch.strip():
        git(["apply", "--whitespace=nowarn", "-"], cwd=path, stdin=patch)


def worktree_diff(path: Path, pathspecs: list[str]) -> str:
    """Unified diff (incl. new files) of the worktree against HEAD, limited to ``pathspecs``."""
    git(["add", "-A", "--", *pathspecs], cwd=path)
    diff = git(["diff", "--cached", "--no-color", "--no-ext-diff", "HEAD", "--", *pathspecs],
               cwd=path).stdout
    git(["reset", "-q"], cwd=path)
    return diff


_DIFF_PATH = re.compile(r"^(?:\+\+\+ b/|--- a/)(?P<path>\S+)", re.MULTILINE)


def diff_paths(patch: str) -> list[str]:
    """Repo-relative paths a unified diff touches (old or new side)."""
    paths = {m["path"] for m in _DIFF_PATH.finditer(patch) if m["path"] != "/dev/null"}
    paths |= set(re.findall(r"^diff --git a/(\S+) b/\S+", patch, flags=re.MULTILINE))
    return sorted(paths)


def paths_outside(paths: list[str], allowed_dirs: list[str]) -> list[str]:
    """Paths not under any of ``allowed_dirs``."""
    prefixes = [d.rstrip("/") + "/" for d in allowed_dirs]
    return [p for p in paths if not any(p.startswith(pre) for pre in prefixes)]
