"""Gates that reject candidate ideas before any money is spent building them.

* shape gate  - well-formed, feature-shaped (not a bug fix), touches real source modules;
* avoid gate  - not one of the profile's crowded/declined themes and not in an area
  under upstream rewrite (``avoid_themes`` / ``avoid_modules`` in the repo profile);
* novelty gate - the idea's new public names do not already exist at the base commit or
  in upstream's default branch, and (if ``gh`` is available) no upstream PR mentions them.

Lookups are memoised in ``runs/<id>/ideas/novelty_cache.json``: upstream
moves, and a replayed run must make the same decisions it made live.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from taskfoundry.models import FeatureIdea, RepoProfile
from taskfoundry.stages.common import read_json, write_json
from taskfoundry.stages.gitops import git

log = logging.getLogger("taskfoundry")

BUGFIX_WORDS = re.compile(
    r"\b(fix(es|ed|ing)?|bug(s|gy)?|regression|crash(es|ing)?|incorrect(ly)?|broken|"
    r"wrong(ly)?|no longer|workaround|typo)\b",
    re.IGNORECASE,
)
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MIN_NAME_LEN = 5


def name_targets(idea: FeatureIdea) -> list[tuple[str, str | None, str]]:
    """``(key, owner, leaf)`` per public name: ``CliRunner.complete(...)`` ->
    ``("CliRunner.complete", "CliRunner", "complete")``; bare names have no owner.

    Qualified names are checked against their owner's definition, so a common
    method word (``complete``) is not mistaken for an existing API.
    """
    targets: list[tuple[str, str | None, str]] = []
    for entry in idea.public_api:
        dotted = entry.split("(")[0].strip().strip("`")
        parts = [p for p in dotted.split(".") if p and p != "click"]
        if not parts or not _IDENT.fullmatch(parts[-1]) or len(parts[-1]) < MIN_NAME_LEN:
            continue
        owner = parts[-2] if len(parts) >= 2 and _IDENT.fullmatch(parts[-2]) else None
        key = f"{owner}.{parts[-1]}" if owner else parts[-1]
        if key not in [t[0] for t in targets]:
            targets.append((key, owner, parts[-1]))
    return targets


def new_names(idea: FeatureIdea) -> list[str]:
    """Leaf identifiers of the idea's new public names (``Option.foo_bar(...)`` -> ``foo_bar``)."""
    names: list[str] = []
    for entry in idea.public_api:
        dotted = entry.split("(")[0].strip().strip("`")
        leaf = dotted.rsplit(".", 1)[-1]
        if _IDENT.fullmatch(leaf) and len(leaf) >= MIN_NAME_LEN and leaf not in names:
            names.append(leaf)
    return names


def shape_problems(idea: FeatureIdea, profile: RepoProfile, repo: Path,
                   known_axes: set[str]) -> list[str]:
    problems: list[str] = []
    text = " ".join([idea.title, idea.user_story, *idea.behaviour])
    if m := BUGFIX_WORDS.search(text):
        problems.append(f"bug-fix shaped (mentions {m.group(0)!r})")
    if idea.category not in known_axes:
        problems.append(f"unknown taxonomy axis {idea.category!r}")
    if len(idea.behaviour) < 3:
        problems.append("fewer than 3 observable behaviours")
    if not new_names(idea):
        problems.append(f"no distinctive new public name (>= {MIN_NAME_LEN} chars)")
    prefixes = tuple(d.rstrip("/") + "/" for d in profile.source_dirs)
    for module in idea.touched_modules:
        if not module.startswith(prefixes):
            problems.append(f"touches {module} outside source dirs")
        elif not (repo / module).is_file():
            problems.append(f"touched module {module} does not exist")
    if not idea.touched_modules:
        problems.append("no touched modules listed")
    return problems


def avoid_rules(profile: RepoProfile) -> tuple[list[tuple[str, re.Pattern[str]]], list[str]]:
    """Themes (name, regex) and module paths the profile tells ideation to stay away from.

    ``avoid_themes`` entries are either a regex string or ``{name = "...", pattern = "..."}``.
    """
    themes: list[tuple[str, re.Pattern[str]]] = []
    for item in profile.extra.get("avoid_themes", []):
        name, pattern = ((item.get("name", item["pattern"]), item["pattern"])
                         if isinstance(item, dict) else (item, item))
        themes.append((name, re.compile(pattern, re.IGNORECASE)))
    return themes, list(profile.extra.get("avoid_modules", []))


def avoid_problems(idea: FeatureIdea, profile: RepoProfile) -> list[str]:
    themes, modules = avoid_rules(profile)
    text = " ".join([idea.idea_id, idea.title, idea.user_story, *idea.behaviour,
                     *idea.public_api])
    problems = [f"avoided theme: {name}" for name, rx in themes if rx.search(text)]
    problems += [f"touches avoided module {m}" for m in idea.touched_modules if m in modules]
    return problems


def avoid_prompt_section(profile: RepoProfile) -> str:
    themes, modules = avoid_rules(profile)
    if not (themes or modules):
        return ""
    lines = ["Stay away from these themes (crowded, declined upstream, or under rewrite):"]
    lines += [f"- {name}" for name, _ in themes]
    lines += [f"- any change to `{m}`" for m in modules]
    return "\n".join(lines) + "\n\n"


@dataclass
class NoveltyChecker:
    profile: RepoProfile
    clone: Path
    upstream_ref: str | None
    cache_path: Path
    use_gh: bool = True
    _cache: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.cache_path.is_file():
            self._cache = read_json(self.cache_path)
        if self.use_gh and not shutil.which("gh"):
            log.warning("gh CLI not found; skipping upstream issue/PR search")
            self.use_gh = False

    def check(self, idea: FeatureIdea) -> list[str]:
        """Reasons the idea is not novel (empty list = novel). Records evidence on the idea."""
        problems: list[str] = []
        evidence: list[str] = []
        extended: list[str] = []
        fresh = 0
        for name, owner, leaf in name_targets(idea):
            facts = self._lookup(name, owner, leaf)
            if facts["at_base"]:
                # An existing name the feature extends (e.g. a new parameter on
                # `Choice`). Not novel by itself, but not a reason to reject either.
                extended.append(name)
                continue
            fresh += 1
            if facts["upstream"]:
                problems.append(f"`{name}` already exists upstream ({self.upstream_ref})")
            # Only open PRs signal competing work. A merged PR that mentions a name
            # absent at base and upstream refers to something since removed.
            prs = [p for p in facts.get("prs", []) if p["state"] == "open"]
            if prs:
                problems.append(f"`{name}` appears in open upstream PR(s): "
                                + ", ".join(p["url"] for p in prs[:3]))
            evidence.append(
                f"`{name}`: absent at base"
                + (f", absent in {self.upstream_ref}" if self.upstream_ref else "")
                + (f", {len(facts.get('issues', []))} issue / {len(facts.get('prs', []))} PR "
                   "mentions" if facts.get("searched") else ", gh search skipped")
            )
        if not fresh:
            # Changes to existing behaviour are in scope per the participant guide; the
            # names cannot prove novelty, so we lean on the idea's own evidence.
            evidence.append("behaviour change to existing API (no new public names)")
        if extended:
            evidence.append("extends existing: " + ", ".join(f"`{n}`" for n in extended))
        idea.novelty_evidence = "; ".join(evidence)
        return problems

    # ------------------------------------------------------------------ lookups
    def _lookup(self, name: str, owner: str | None = None, leaf: str | None = None) -> dict:
        leaf = leaf or name
        if name not in self._cache:
            facts = {
                "at_base": self._exists(owner, leaf, self.profile.base_commit),
                "upstream": bool(self.upstream_ref)
                and self._exists(owner, leaf, self.upstream_ref),
                "searched": False,
            }
            if self.use_gh:
                facts.update(self._gh(name))
            self._cache[name] = facts
            write_json(self.cache_path, self._cache)
        return self._cache[name]

    def _exists(self, owner: str | None, leaf: str, ref: str | None) -> bool:
        if not ref:
            return False
        if owner is None:
            return self._grep(["-w", "-e", leaf], ref)
        # Find files that define the owner (class or module); the member counts as
        # existing only if one of those files defines it.
        files = self._grep_files([
            "-E", "-e", rf"^\s*class\s+{re.escape(owner)}\b"], ref)
        if not files:
            files = [f for f in self._list_files(ref)
                     if Path(f).stem == owner.lower()]
        if not files:
            return self._grep(["-w", "-e", leaf], ref)
        if self.profile.language == "python":
            return any(self._python_member(ref, f, owner, leaf) for f in files)
        pattern = rf"^\s*(async\s+)?def\s+{re.escape(leaf)}\b|^\s*{re.escape(leaf)}\s*[:=]"
        return self._grep(["-E", "-e", pattern], ref, paths=files)

    def _python_member(self, ref: str, path: str, owner: str, leaf: str) -> bool:
        """Does class ``owner`` in ``path`` define ``leaf`` (method, class attribute,
        ``self.<leaf>`` assignment, or ``__init__`` parameter)? Module owners match
        top-level definitions."""
        proc = git(["show", f"{ref}:{path}"], cwd=self.clone, check=False)
        try:
            tree = ast.parse(proc.stdout)
        except SyntaxError:
            return self._grep(["-w", "-e", leaf], ref, paths=[path])
        scopes = [n for n in ast.walk(tree)
                  if isinstance(n, ast.ClassDef) and n.name == owner]
        if not scopes and Path(path).stem == owner.lower():
            scopes = [tree]
        for scope in scopes:
            for node in ast.walk(scope):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name == leaf:
                        return True
                    if node.name == "__init__" and scope is not tree:
                        args = node.args
                        params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
                        if any(a.arg == leaf for a in params):
                            return True
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for t in targets:
                        if isinstance(t, ast.Name) and t.id == leaf:
                            return True
                        if (isinstance(t, ast.Attribute) and t.attr == leaf
                                and isinstance(t.value, ast.Name) and t.value.id == "self"):
                            return True
        return False

    def _grep(self, args: list[str], ref: str, paths: list[str] | None = None) -> bool:
        proc = git(["grep", "-q", *args, ref, "--", *(paths or self.profile.source_dirs)],
                   cwd=self.clone, check=False)
        return proc.returncode == 0

    def _grep_files(self, args: list[str], ref: str) -> list[str]:
        proc = git(["grep", "-l", *args, ref, "--", *self.profile.source_dirs],
                   cwd=self.clone, check=False)
        # git grep on a ref prints "<ref>:<path>"
        return [line.split(":", 1)[1] for line in proc.stdout.splitlines() if ":" in line]

    def _list_files(self, ref: str) -> list[str]:
        proc = git(["ls-tree", "-r", "--name-only", ref, "--", *self.profile.source_dirs],
                   cwd=self.clone, check=False)
        return proc.stdout.splitlines()

    def _gh(self, name: str) -> dict:
        repo = "/".join(self.profile.url.rstrip("/").split("/")[-2:])
        found: dict[str, list] = {"issues": [], "prs": []}
        for kind in ("issues", "prs"):
            cmd = ["gh", "search", kind, "--repo", repo, f'"{name}"',
                   "--json", "number,title,state,url", "--limit", "5"]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                                      encoding="utf-8")
                rows = json.loads(proc.stdout or "[]") if proc.returncode == 0 else None
            except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
                rows = None
            if rows is None:
                log.warning("gh search failed for %s; continuing without it", name)
                return {"searched": False}
            if kind == "prs":
                for row in rows:
                    row["state"] = row.get("state", "").lower()
            found[kind] = rows
        return {"searched": True, **found}
