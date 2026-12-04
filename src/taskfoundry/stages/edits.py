"""Parse and apply the model's code changes.

Models are unreliable at writing unified diffs by hand (hunk counts,
context drift), so the implement prompt asks for SEARCH/REPLACE edit
blocks and whole new files; the shipped ``solution_patch`` is then
produced by ``git diff`` and is valid by construction. A hand-written
```` ```diff ```` block is still accepted as a fallback (applied with
``git apply --recount``).

Accepted fenced blocks::

    ```edit path=src/pkg/core.py
    <<<<<<< SEARCH
    exact existing lines
    =======
    replacement lines
    >>>>>>> REPLACE
    ```

    ```python path=tests/test_feature_x.py
    <entire file content>
    ```

    ```diff
    <unified diff>
    ```
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from taskfoundry.llm.parsing import fenced_blocks
from taskfoundry.stages.gitops import diff_paths, git

_EDIT = re.compile(
    r"^<{5,9} SEARCH[^\n]*\n(?P<search>.*?)^={5,9}[ \t]*\n(?P<replace>.*?)^>{5,9} REPLACE[^\n]*$",
    re.DOTALL | re.MULTILINE,
)


@dataclass
class Edit:
    path: str
    search: str
    replace: str


@dataclass
class ChangeSet:
    edits: list[Edit] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)    # whole-file writes
    diffs: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.edits or self.files or self.diffs)


def parse_changes(text: str) -> ChangeSet:
    changes = ChangeSet()
    for block in fenced_blocks(text):
        path = block.attrs.get("path") or block.attrs.get("file")
        if block.lang == "edit" and path:
            for m in _EDIT.finditer(block.body):
                changes.edits.append(Edit(path=_clean(path), search=m["search"],
                                          replace=m["replace"]))
        elif block.lang in ("diff", "patch") and "@@" in block.body:
            changes.diffs.append(block.body)
        elif path:
            changes.files[_clean(path)] = block.body
    return changes


def _clean(path: str) -> str:
    return path.strip().strip("`'\"").replace("\\", "/").removeprefix("./")


def unsafe_path(path: str, allowed_dirs: list[str]) -> str | None:
    """Why ``path`` may not be written, or ``None`` if it is fine."""
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts:
        return f"{path}: must be a repo-relative path without '..'"
    if not any(path.startswith(d.rstrip("/") + "/") for d in allowed_dirs):
        return f"{path}: only files under {', '.join(allowed_dirs)} may be changed"
    return None


def _locate(content: str, search: str) -> tuple[int, int] | str:
    """Span of ``search`` in ``content``; falls back to trailing-whitespace-insensitive lines."""
    count = content.count(search)
    if count == 1:
        start = content.index(search)
        return start, start + len(search)
    if count > 1:
        return f"SEARCH text occurs {count} times; include more context to make it unique"
    # tolerant pass: compare lines with trailing whitespace stripped
    lines = content.splitlines(keepends=True)
    needle = [ln.rstrip() for ln in search.splitlines()]
    while needle and not needle[-1]:
        needle.pop()
    if not needle:
        return "empty SEARCH text"
    hits = [i for i in range(len(lines) - len(needle) + 1)
            if [ln.rstrip() for ln in lines[i:i + len(needle)]] == needle]
    if len(hits) == 1:
        start = sum(len(ln) for ln in lines[: hits[0]])
        end = start + sum(len(ln) for ln in lines[hits[0]: hits[0] + len(needle)])
        return start, end
    if hits:
        return f"SEARCH text occurs {len(hits)} times; include more context to make it unique"
    first = needle[0].strip()
    near = [i + 1 for i, ln in enumerate(lines) if first and first in ln][:3]
    hint = f" (its first line appears near line(s) {near})" if near else ""
    return f"SEARCH text not found verbatim{hint}; copy it exactly from the current file"


def apply_changes(root: Path, changes: ChangeSet, allowed_dirs: list[str]) -> list[str]:
    """Apply a change set to a working tree; return human-readable errors (empty = success)."""
    errors: list[str] = []
    for path, content in changes.files.items():
        if problem := unsafe_path(path, allowed_dirs):
            errors.append(problem)
            continue
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
    for edit in changes.edits:
        if problem := unsafe_path(edit.path, allowed_dirs):
            errors.append(problem)
            continue
        target = root / edit.path
        if not edit.search.strip():
            if target.exists():
                errors.append(f"{edit.path}: empty SEARCH is only allowed for new files")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(edit.replace, encoding="utf-8", newline="\n")
            continue
        if not target.is_file():
            errors.append(f"{edit.path}: file does not exist")
            continue
        content = target.read_text(encoding="utf-8")
        span = _locate(content, edit.search)
        if isinstance(span, str):
            errors.append(f"{edit.path}: {span}\n--- SEARCH ---\n{edit.search[:600]}")
            continue
        start, end = span
        target.write_text(content[:start] + edit.replace + content[end:], encoding="utf-8",
                          newline="\n")
    for diff in changes.diffs:
        bad = [p for p in diff_paths(diff) if unsafe_path(p, allowed_dirs)]
        if bad:
            errors.append(f"diff block touches disallowed paths: {', '.join(bad)}")
            continue
        proc = git(["apply", "--recount", "--whitespace=nowarn", "-"], cwd=root, stdin=diff,
                   check=False)
        if proc.returncode != 0:
            errors.append(f"diff block did not apply: {proc.stderr.strip()[:800]}")
    return errors
