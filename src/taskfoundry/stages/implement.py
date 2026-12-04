"""Stage 2 - implement: idea -> reference patch + hidden tests, proven by execution.

For each idea (in diversity order, reserves stepping in for failures):

1. ask the model for SEARCH/REPLACE source edits and one new test file;
2. apply the edits in a scratch worktree; the patch is ``git diff`` of the
   source dirs (valid by construction) and is re-checked with ``git apply``;
3. **generate -> test -> repair**: run the full suite with the patch and the
   new tests at base, and feed every problem back to the model, for up to
   ``max_repair_rounds`` rounds. Goals:
     * every new test passes with the patch,
     * every new test fails at base,
     * every existing test that passes at base still passes (no regressions);
4. salvage: tests that still violate a goal are removed (AST-level) if enough
   remain; then each remaining test is re-run *individually* at base so a test
   that only failed because of a neighbour is caught;
5. record ``fail_to_pass`` / ``pass_to_pass`` and a per-round log.

Records go to ``runs/<id>/implement/<idea>.json`` whether or not they succeed.
"""

from __future__ import annotations

import ast
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from taskfoundry.llm import CacheMiss
from taskfoundry.llm.parsing import ParseError, extract_tagged
from taskfoundry.models import FeatureIdea, RepoProfile
from taskfoundry.stages import ideate, ingest
from taskfoundry.stages.common import (
    Context,
    normalise_log,
    read_json,
    stage,
    write_json,
)
from taskfoundry.stages.edits import ChangeSet, apply_changes, parse_changes
from taskfoundry.stages.gitops import GitError, git, make_worktree, worktree_diff
from taskfoundry.stages.testrun import PASSED, TestReport, TestRunner, make_runner

log = logging.getLogger("taskfoundry")

SOURCE_BUDGET = 250_000      # chars of module source shown to the model
MIN_TESTS, MAX_TESTS = 6, 12


@dataclass
class Evaluation:
    apply_errors: list[str] = field(default_factory=list)
    new_tests: list[str] = field(default_factory=list)
    failing_new: dict[str, str] = field(default_factory=dict)      # node -> message
    passing_at_base: list[str] = field(default_factory=list)
    regressions: dict[str, str] = field(default_factory=dict)
    collection_error: str = ""
    patched: TestReport | None = None

    def clean(self, min_tests: int) -> bool:
        return not (self.apply_errors or self.failing_new or self.passing_at_base
                    or self.regressions or self.collection_error) and len(self.new_tests) >= min_tests

    def summary(self) -> dict[str, Any]:
        return {"apply_errors": len(self.apply_errors), "new_tests": len(self.new_tests),
                "failing_new": sorted(self.failing_new), "passing_at_base": self.passing_at_base,
                "regressions": sorted(self.regressions)[:50],
                "collection_error": bool(self.collection_error)}


@dataclass
class BuildResult:
    idea: FeatureIdea
    status: str = "failed"                  # ok | failed
    reason: str = ""
    patch: str = ""
    test_files: dict[str, str] = field(default_factory=dict)
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass: list[str] = field(default_factory=list)
    runner: str = ""
    rounds: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- prompt context
def format_idea(idea: FeatureIdea) -> str:
    lines = [f"**{idea.title}** (`{idea.category}`)", "", idea.user_story, "", "Behaviours:"]
    lines += [f"- {b}" for b in idea.behaviour]
    lines += ["", "New / changed public API: " + ", ".join(f"`{n}`" for n in idea.public_api),
              "Likely touched modules: " + ", ".join(idea.touched_modules)]
    return "\n".join(lines)


def source_context(root: Path, modules: list[str], budget: int = SOURCE_BUDGET) -> str:
    parts: list[str] = []
    for module in dict.fromkeys(modules):
        path = root / module
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if len(text) > budget:
            parts.append(f"## {module}\n(omitted: {len(text)} chars exceeds remaining budget)")
            continue
        budget -= len(text)
        parts.append(f"## {module}\n\n```python\n{text}```")
    return "\n\n".join(parts) or "(none)"


def test_samples(profile: RepoProfile, root: Path, idea: FeatureIdea, lines: int = 120) -> str:
    test_root = root / profile.test_dir
    chosen: list[Path] = []
    if (test_root / "conftest.py").is_file():
        chosen.append(test_root / "conftest.py")
    stems = [Path(m).stem.lstrip("_") for m in idea.touched_modules]
    candidates = sorted(test_root.rglob("test_*.py"))
    for stem in stems:
        chosen += [p for p in candidates if stem in p.stem and p not in chosen][:1]
    if len(chosen) < 3 and candidates:
        chosen.append(max(candidates, key=lambda p: p.stat().st_size))
    out = []
    for path in dict.fromkeys(chosen):
        head = path.read_text(encoding="utf-8").splitlines()[:lines]
        out.append(f"## {path.relative_to(root).as_posix()} (first {len(head)} lines)\n\n"
                   "```python\n" + "\n".join(head) + "\n```")
    return "\n\n".join(out)


def test_path_for(profile: RepoProfile, idea: FeatureIdea) -> str:
    return f"{profile.test_dir.rstrip('/')}/test_feature_{idea.idea_id.replace('-', '_')}.py"


# --------------------------------------------------------------------------- test surgery
def drop_tests(source: str, nodes: list[str]) -> str:
    """Remove the test functions named by pytest node ids (parametrisations drop the whole test)."""
    targets: set[tuple[str, ...]] = set()
    for node in nodes:
        parts = node.split("::")[1:]
        if parts:
            parts[-1] = parts[-1].split("[")[0]
            targets.add(tuple(parts))
    tree = ast.parse(source)
    spans: list[tuple[int, int]] = []

    def span(n: ast.stmt) -> tuple[int, int]:
        start = min([n.lineno, *(d.lineno for d in getattr(n, "decorator_list", []))])
        return start, n.end_lineno or n.lineno

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (node.name,) in targets:
            spans.append(span(node))
        elif isinstance(node, ast.ClassDef):
            methods = [m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and (node.name, m.name) in targets]
            rest = [m for m in node.body if m not in methods]
            if methods and not any(not isinstance(m, ast.Expr) for m in rest):
                spans.append(span(node))          # class would be left empty
            else:
                spans.extend(span(m) for m in methods)
    lines = source.splitlines(keepends=True)
    for start, end in sorted(spans, reverse=True):
        del lines[start - 1:end]
    return re.sub(r"\n{4,}", "\n\n\n", "".join(lines))


# --------------------------------------------------------------------------- evaluation
class Builder:
    """Builds one idea: owns the edit worktree, the runner and the round loop."""

    def __init__(self, ctx: Context, runner: TestRunner, base_full: TestReport,
                 idea: FeatureIdea) -> None:
        self.ctx = ctx
        self.profile = ctx.profile
        self.runner = runner
        self.base_full = base_full
        self.idea = idea
        self.test_path = test_path_for(self.profile, idea)
        clone: Path = ctx.state["clone"]
        self.tree = make_worktree(clone, ctx.config.work_dir / idea.idea_id / "edit",
                                  self.profile.base_commit)
        self.roots = [self.tree, clone, ctx.config.work_dir.resolve()]
        self.tests: dict[str, str] = {}
        self.result = BuildResult(idea=idea, runner=runner.name)

    # -- model I/O ---------------------------------------------------------
    def absorb(self, text: str) -> list[str]:
        """Apply a model response: source edits to the worktree, test file to memory."""
        changes = parse_changes(text)
        test_prefix = self.profile.test_dir.rstrip("/") + "/"
        new_tests = {p: c for p, c in changes.files.items() if p.startswith(test_prefix)}
        source = ChangeSet(edits=changes.edits, diffs=changes.diffs,
                           files={p: c for p, c in changes.files.items() if p not in new_tests})
        errors = apply_changes(self.tree, source, self.profile.source_dirs)
        for path in new_tests:
            if path != self.test_path:
                errors.append(f"test file must be {self.test_path}, got {path} (ignored)")
        if self.test_path in new_tests:
            self.tests = {self.test_path: new_tests[self.test_path]}
        elif not self.tests:
            errors.append(f"no test file block for {self.test_path}")
        try:
            self.result.notes.append(extract_tagged(text, "notes").strip())
        except ParseError:
            pass
        return errors

    def patch(self) -> str:
        diff = worktree_diff(self.tree, self.profile.source_dirs)
        check = git(["apply", "--cached", "--check", "-"], cwd=self.tree, stdin=diff, check=False)
        if diff and check.returncode != 0:
            raise GitError(f"generated patch does not apply to base: {check.stderr[:500]}")
        return diff

    # -- running -----------------------------------------------------------
    def evaluate(self, apply_errors: list[str]) -> Evaluation:
        ev = Evaluation(apply_errors=list(apply_errors))
        if not self.tests:
            return ev
        patch = self.patch()
        patched = self.runner.run(patch, self.tests, [self.profile.test_dir])
        ev.patched = patched
        ev.new_tests = sorted(n for n in patched.outcomes if n.startswith(self.test_path + "::"))
        if not ev.new_tests or self.test_path in patched.outcomes:
            ev.collection_error = (patched.messages.get(self.test_path)
                                   or "the new test file collected no tests\n" + patched.output)
        for node in ev.new_tests:
            if patched.outcome(node) != PASSED:
                ev.failing_new[node] = patched.messages.get(node, patched.outcome(node))
        if not ev.collection_error:  # a collection error aborts the whole session
            for node in sorted(self.base_full.passed()):
                if patched.outcome(node) != PASSED:
                    ev.regressions[node] = patched.messages.get(node, patched.outcome(node))
        if ev.new_tests:
            at_base = self.runner.run("", self.tests, [self.test_path])
            ev.passing_at_base = sorted(n for n in ev.new_tests if at_base.outcome(n) == PASSED)
        return ev

    def problems_text(self, ev: Evaluation) -> str:
        out: list[str] = []
        if ev.apply_errors:
            out.append("## Edits that failed to apply\n" + "\n\n".join(ev.apply_errors))
        if ev.collection_error:
            out.append("## The new test file could not be collected\n" + ev.collection_error)
        if ev.failing_new:
            out.append("## New tests failing WITH your implementation\n" + "\n\n".join(
                f"### {n}\n{m}" for n, m in ev.failing_new.items()))
        if ev.passing_at_base:
            out.append("## New tests that PASS on the unmodified codebase (must fail there)\n"
                       + "\n".join(f"- {n}" for n in ev.passing_at_base))
        if ev.regressions:
            shown = list(ev.regressions.items())[:15]
            out.append(f"## Existing tests broken by your change ({len(ev.regressions)})\n"
                       + "\n\n".join(f"### {n}\n{m}" for n, m in shown))
        if ev.new_tests and len(ev.new_tests) < self.ctx.config.min_fail_to_pass:
            out.append(f"## Too few tests\nOnly {len(ev.new_tests)} tests; write at least "
                       f"{MIN_TESTS}.")
        return normalise_log("\n\n".join(out), self.roots, limit=14_000)

    # -- the loop ----------------------------------------------------------
    def build(self) -> BuildResult:
        cfg, idea = self.ctx.config, self.idea
        response = self.ctx.llm.ask(
            "implement", stage="implement",
            repo_name=self.profile.name, base_ref=self.profile.base_ref,
            idea=format_idea(idea), repo_map=ingest.load(self.ctx).to_markdown(max_chars=30_000),
            sources=source_context(self.tree, idea.touched_modules),
            test_samples=test_samples(self.profile, self.tree, idea),
            source_dirs=", ".join(f"`{d}/`" for d in self.profile.source_dirs),
            test_path=self.test_path, min_tests=MIN_TESTS, max_tests=MAX_TESTS,
        )
        errors = self.absorb(response.text)
        ev = self.evaluate(errors)
        self.record(0, ev)
        for round_no in range(1, cfg.max_repair_rounds + 1):
            if ev.clean(cfg.min_fail_to_pass):
                break
            patch = self.patch()
            response = self.ctx.llm.ask(
                "repair", stage="repair",
                repo_name=self.profile.name, idea=format_idea(idea),
                patch=normalise_log(patch, self.roots, limit=60_000),
                test_path=self.test_path, tests=self.tests.get(self.test_path, "(missing)"),
                sources=source_context(self.tree, [*idea.touched_modules, *_changed(patch)]),
                problems=self.problems_text(ev),
            )
            ev = self.evaluate(self.absorb(response.text))
            self.record(round_no, ev)
        return self.finalise(ev)

    def record(self, round_no: int, ev: Evaluation) -> None:
        summary = {"round": round_no, **ev.summary()}
        self.result.rounds.append(summary)
        self.ctx.runlog({"event": "implement_round", "idea": self.idea.idea_id, **summary})
        log.info("  %s round %d: %d tests, %d failing, %d pass@base, %d regressions%s",
                 self.idea.idea_id, round_no, len(ev.new_tests), len(ev.failing_new),
                 len(ev.passing_at_base), len(ev.regressions),
                 ", apply errors" if ev.apply_errors else "")

    def finalise(self, ev: Evaluation) -> BuildResult:
        res, min_f2p = self.result, self.ctx.config.min_fail_to_pass
        if ev.regressions or ev.collection_error or ev.apply_errors or not self.tests:
            res.reason = ("unapplied edits" if ev.apply_errors or not self.tests
                          else "regressions" if ev.regressions else "collection error")
            return res
        # salvage: drop tests that still violate a goal, then verify individually at base
        bad = sorted(set(ev.failing_new) | set(ev.passing_at_base))
        if not bad and not ev.clean(min_f2p):
            res.reason = f"fewer than {min_f2p} tests"
            return res
        for _ in range(2):
            if bad:
                res.notes.append(f"dropped tests: {', '.join(bad)}")
                self.tests[self.test_path] = drop_tests(self.tests[self.test_path], bad)
                ev = self.evaluate([])
                self.record(len(res.rounds), ev)
                if not ev.clean(min_f2p):
                    res.reason = "still failing after dropping tests"
                    return res
            alone = self.runner.run_each("", self.tests, ev.new_tests)
            lone_passes = [n for n, outcome in alone.items() if outcome == PASSED]
            if not lone_passes:
                break
            bad = lone_passes
        else:
            res.reason = "tests pass at base when run individually"
            return res

        assert ev.patched is not None
        res.status = "ok"
        res.patch = self.patch()
        res.test_files = dict(self.tests)
        res.fail_to_pass = list(ev.new_tests)
        new = set(ev.new_tests)
        res.pass_to_pass = sorted((self.base_full.passed() & ev.patched.passed()) - new)
        return res


def _changed(patch: str) -> list[str]:
    return re.findall(r"^\+\+\+ b/(\S+)", patch, flags=re.MULTILINE)


def difficulty(patch: str) -> str:
    changed = sum(1 for line in patch.splitlines()
                  if line[:1] in "+-" and not line.startswith(("+++", "---")))
    return "easy" if changed < 40 else "medium" if changed < 150 else "hard"


# --------------------------------------------------------------------------- stage
def base_report(ctx: Context, runner: TestRunner) -> TestReport:
    """Full-suite outcomes at the base commit, computed once per run."""
    path = ctx.run_dir / "implement" / f"base_outcomes.{runner.name}.json"
    if path.is_file():
        return TestReport(outcomes=read_json(path))
    report = runner.run("", {}, [ctx.profile.test_dir])
    if not report.passed():
        raise RuntimeError("no tests pass at base; check the profile's test_cmd:\n"
                           + report.output[-3000:])
    write_json(path, report.outcomes)
    return report


def run(ctx: Context, *, runner_kind: str = "auto", only: list[str] | None = None
        ) -> list[BuildResult]:
    cfg = ctx.config
    ideas = ideate.load(ctx)
    ingest.load(ctx)
    if only:
        ideas = [i for i in ideas if i.idea_id in only]
    out = ctx.run_dir / "implement"
    results: list[BuildResult] = []
    with stage(ctx, "implement", ideas=len(ideas)):
        runner = make_runner(runner_kind, ctx.profile, ctx.state["clone"], cfg.work_dir)
        base = base_report(ctx, runner)
        for idea in ideas:
            if sum(r.status == "ok" for r in results) >= cfg.count:
                break
            record = out / f"{idea.idea_id}.json"
            if record.is_file() and read_json(record).get("status") == "ok":
                results.append(load_result(record))
                continue
            log.info("-- implementing %s [%s]", idea.idea_id, idea.category)
            try:
                result = Builder(ctx, runner, base, idea).build()
            except CacheMiss:
                raise  # replay diverged: stop rather than silently skip ideas
            except Exception as exc:  # one bad idea must not stop the factory
                log.exception("build of %s crashed", idea.idea_id)
                result = BuildResult(idea=idea, reason=f"crash: {exc!r}", runner=runner.name)
            if result.status == "ok":
                result.idea.scores["patch_lines"] = float(len(result.patch.splitlines()))
            write_json(record, asdict(result))
            ctx.runlog({"event": "implement_result", "idea": idea.idea_id,
                        "status": result.status, "reason": result.reason,
                        "f2p": len(result.fail_to_pass), "p2p": len(result.pass_to_pass)})
            results.append(result)
    return results


def load_result(path: Path) -> BuildResult:
    raw = read_json(path)
    raw["idea"] = FeatureIdea(**raw["idea"])
    return BuildResult(**raw)


def load_ok(ctx: Context) -> list[BuildResult]:
    """Successful build records of this run, in idea order."""
    out = ctx.run_dir / "implement"
    order = {i.idea_id: n for n, i in enumerate(ideate.load(ctx))}
    results = [load_result(p) for p in out.glob("*.json") if not p.name.startswith("base_")]
    return sorted((r for r in results if r.status == "ok"),
                  key=lambda r: order.get(r.idea.idea_id, 1 << 30))

