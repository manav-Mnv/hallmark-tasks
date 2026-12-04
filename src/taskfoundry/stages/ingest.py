"""Stage 0 - ingest: profile -> pinned clone -> compact "repo map" for prompts.

The repo map is the model's picture of the codebase: public API, every
module's top-level definitions with their one-line docstrings, the test
layout, and recent changelog entries (which teach the project's voice
for describing features). It is built by a per-language mapper so the
rest of the pipeline stays language-agnostic.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from taskfoundry.models import RepoProfile
from taskfoundry.stages.common import Context, read_json, stage, write_json
from taskfoundry.stages.gitops import ensure_clone


@dataclass
class ModuleSummary:
    path: str                                   # repo-relative
    doc: str
    definitions: list[str] = field(default_factory=list)


@dataclass
class RepoMap:
    language: str
    public_api: dict[str, str]                  # name -> defining module
    modules: list[ModuleSummary]
    test_files: dict[str, int]                  # path -> number of test functions
    changes_excerpt: str

    def to_markdown(self, max_chars: int = 60_000) -> str:
        out = ["## Public API (top-level exports)",
               ", ".join(f"{n} ({m})" for n, m in sorted(self.public_api.items())), "",
               "## Source modules"]
        for mod in self.modules:
            out.append(f"### {mod.path}" + (f" — {mod.doc}" if mod.doc else ""))
            out.extend(f"- {d}" for d in mod.definitions)
        out += ["", "## Existing test files (test count)",
                ", ".join(f"{p} ({n})" for p, n in sorted(self.test_files.items())),
                "", "## Recent changelog entries", self.changes_excerpt]
        text = "\n".join(out)
        return text if len(text) <= max_chars else text[:max_chars] + "\n... [truncated]"


Mapper = Callable[[RepoProfile, Path], RepoMap]


# --------------------------------------------------------------------------- python
def _first_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(
        node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) else None
    return doc.strip().splitlines()[0][:140] if doc else ""


def _signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = ast.unparse(fn.args)
    if len(args) > 160:
        args = args[:157] + "..."
    ret = f" -> {ast.unparse(fn.returns)}" if fn.returns else ""
    return f"{fn.name}({args}){ret}"


def _python_definitions(tree: ast.Module) -> list[str]:
    defs: list[str] = []
    for node in tree.body:
        if getattr(node, "name", "").startswith("_"):
            continue  # private helpers cost tokens and are not extension points
        if isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases)
            methods = [n.name for n in node.body
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and (not n.name.startswith("_") or n.name == "__init__")]
            line = f"class {node.name}({bases})"
            if doc := _first_line(node):
                line += f" — {doc}"
            if methods:
                line += f"\n  methods: {', '.join(methods)}"
            defs.append(line)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            line = f"def {_signature(node)}"
            if doc := _first_line(node):
                line += f" — {doc}"
            defs.append(line)
    return defs


def _python_public_api(init: Path, package: str) -> dict[str, str]:
    tree = ast.parse(init.read_text(encoding="utf-8"))
    exported: dict[str, str] = {}
    declared_all: list[str] | None = None
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level >= 1:
            module = f"{package}.{node.module}" if node.module else package
            for alias in node.names:
                name = alias.asname or alias.name
                if not name.startswith("_"):
                    exported[name] = module
        elif isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            try:
                declared_all = list(ast.literal_eval(node.value))
            except ValueError:
                declared_all = None
    if declared_all is not None:
        exported = {n: exported.get(n, package) for n in declared_all}
    return exported


def python_mapper(profile: RepoProfile, repo: Path) -> RepoMap:
    public_api: dict[str, str] = {}
    modules: list[ModuleSummary] = []
    for src in profile.source_dirs:
        root = repo / src
        init = root / "__init__.py"
        if init.is_file():
            public_api.update(_python_public_api(init, root.name))
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            modules.append(ModuleSummary(path=path.relative_to(repo).as_posix(),
                                         doc=_first_line(tree),
                                         definitions=_python_definitions(tree)))
    test_files: dict[str, int] = {}
    for path in sorted((repo / profile.test_dir).rglob("test_*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        test_files[path.relative_to(repo).as_posix()] = text.count("\ndef test_") + text.count(
            "\n    def test_")
    return RepoMap(language="python", public_api=public_api, modules=modules,
                   test_files=test_files, changes_excerpt=changes_excerpt(repo))


def _unsupported(language: str, hint: str) -> Mapper:
    def mapper(profile: RepoProfile, repo: Path) -> RepoMap:
        raise NotImplementedError(f"repo map for {language} is not implemented yet: {hint}")
    return mapper


# Extension point: add a mapper per language. Everything after ingest only
# consumes RepoMap, plus the profile's test_cmd (junit XML) for execution.
MAPPERS: dict[str, Mapper] = {
    "python": python_mapper,
    "typescript": _unsupported(
        "typescript", "read package.json 'exports'/index.ts re-exports for the public API "
        "and list exported declarations per module (e.g. via the TypeScript compiler API)"),
    "cpp": _unsupported(
        "cpp", "list public headers under include/ and their declared classes/functions "
        "(e.g. via ctags or clang -ast-dump=json)"),
}


def changes_excerpt(repo: Path, max_lines: int = 60) -> str:
    for pattern in ("CHANGES*", "CHANGELOG*", "HISTORY*", "NEWS*"):
        for path in sorted(repo.glob(pattern)):
            if path.is_file():
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                return "\n".join(lines[:max_lines])
    return "(no changelog found)"


def build_repo_map(profile: RepoProfile, repo: Path) -> RepoMap:
    try:
        mapper = MAPPERS[profile.language]
    except KeyError:
        raise NotImplementedError(f"no repo mapper for language {profile.language!r}") from None
    return mapper(profile, repo)


# --------------------------------------------------------------------------- stage
def run(ctx: Context) -> RepoMap:
    """Ensure the pinned clone exists and write ``repo_map.json``/``.md``."""
    with stage(ctx, "ingest", repo=ctx.profile.name):
        clone = ensure_clone(ctx.profile, ctx.config.cache_dir)
        ctx.state["clone"] = clone
        repo_map = build_repo_map(ctx.profile, clone)
        write_json(ctx.run_dir / "repo_map.json", asdict(repo_map))
        (ctx.run_dir / "repo_map.md").write_text(repo_map.to_markdown(), encoding="utf-8")
        return repo_map


def load(ctx: Context) -> RepoMap:
    """Reuse a previous ingest if present, otherwise run it."""
    path = ctx.run_dir / "repo_map.json"
    if path.is_file():
        ctx.state["clone"] = ensure_clone(ctx.profile, ctx.config.cache_dir)
        raw = read_json(path)
        raw["modules"] = [ModuleSummary(**m) for m in raw["modules"]]
        return RepoMap(**raw)
    return run(ctx)
