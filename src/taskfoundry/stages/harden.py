"""Harden: add tests that kill surviving mutants of the reference patch.

Per task draft:

1. Load the survivors of the last validation
   (``runs/<id>/work/validate/<task>/mutation/mutation.json`` plus ``<mutant>.patch``),
   or regenerate them with Sentinel's ``validation.core.run_mutation``.
2. One model call (``harden`` stage) sees the statement, the reference patch, the
   current feature tests and each survivor's diff against the reference. For each
   survivor it returns either ``equivalent`` (with a reason) or ``gap`` plus new tests.
   It may also propose a minimal addition to the statement.
3. New tests must assert only specified behaviour: specify's static check plus the
   reviewer prompt. An instruction addition must not add static problems or leaks.
4. Docker verification (Sentinel's fast path). Each new test must fail at base on its
   own, pass with the reference patch, cause no regression, and fail with at least
   one of its target mutants. Kills are graded with ``validation.grading.compute_reward``
   exactly as the mutation check grades them. Rejected tests get one repair round.
5. The draft gains the accepted tests (``test_files`` / ``fail_to_pass``). The
   reference patch never changes. ``metadata["hardening"]`` records the outcome and
   ``metadata["equivalent_mutants"]`` (list of ``{id, reason, operator, fingerprint}``)
   hands the accepted equivalence claims to packaging. The full record goes to
   ``runs/<id>/harden/<task_id>.json``.

Every model call goes through ``ctx.llm`` and so through the record cache.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from taskfoundry.llm.base import CacheMiss
from taskfoundry.llm.parsing import ParseError, extract_json, extract_tagged, fenced_blocks
from taskfoundry.models import TaskDraft, dump, load_draft
from taskfoundry.stages.common import Context, normalise_log, read_json, stage, write_json
from taskfoundry.stages.implement import BuildResult
from taskfoundry.stages.specify import static_problems
from taskfoundry.stages.testrun import PASSED, TestRunner

log = logging.getLogger("taskfoundry")

#: Operators whose "equivalent" verdict needs an argument for unobservability
#: (the same set Sentinel flags "needs review").
SUSPICIOUS_OPERATORS = frozenset({"flip-compare", "swap-bool", "swap-logic", "delete-raise"})
MIN_REASON_CHARS = 25
MAX_ADDITION_CHARS = 1200
MAX_REPAIR_ROUNDS = 1
MUTANT_WORKERS = 4
_UNOBSERVABLE = re.compile(
    r"unreachable|dead code|never (?:reached|executed|called|run|evaluated|true|false|taken|"
    r"happens|differs?)|cannot (?:be )?(?:reach|observ|happen|differ|change|affect)|"
    r"can ?not (?:be )?(?:reach|observ)|unobservable|no observable|not observable|"
    r"always (?:true|false|equal|the same|overwritten|reassigned|re-?set)|overwritten|"
    r"identical|same (?:result|output|behaviou?r|value|outcome)|short-circuit|"
    r"no (?:caller|code path|path) (?:can|could)|both (?:branches|sides|paths)",
    re.IGNORECASE)


# --------------------------------------------------------------------------- survivors
@dataclass
class Survivor:
    id: str
    operator: str
    description: str
    patch: str                      # the full mutated patch
    fingerprint: str = ""

    def diff(self, reference: str) -> str:
        return "".join(difflib.unified_diff(
            reference.splitlines(keepends=True), self.patch.splitlines(keepends=True),
            "reference.patch", f"{self.id}.patch", n=4))

    def brief(self) -> dict[str, str]:
        return {"id": self.id, "operator": self.operator, "description": self.description,
                "fingerprint": self.fingerprint}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def task_dict(ctx: Context, draft: TaskDraft) -> dict[str, Any]:
    """The task as ``validate_task`` sees it (``load_task``), or the same from the draft."""
    task_dir = ctx.config.root_path / ctx.config.out_dir / draft.task_id
    if (task_dir / "task.toml").is_file():
        from taskfoundry.validation.core import load_task

        return load_task(task_dir)
    return {"patch": draft.solution_patch, "test_files": dict(draft.test_files),
            "fail_to_pass": list(draft.fail_to_pass), "pass_to_pass": list(draft.pass_to_pass),
            "instruction": draft.instruction_md, "config": {}}


def regenerate_mutation(ctx: Context, draft: TaskDraft, out_dir: Path) -> dict[str, Any]:
    from taskfoundry.validation.core import run_mutation

    return run_mutation(ctx.profile, task_dict(ctx, draft), out_dir)


Regenerate = Callable[[Context, TaskDraft, Path], dict[str, Any]]


def stale_reason(summary: dict[str, Any], ctx: Context, draft: TaskDraft) -> str | None:
    """Why a validate-time ``mutation.json`` cannot be trusted, or ``None``.

    Mutant ids are only stable for one ``MUTATOR_VERSION`` and one reference patch,
    so survivors must come from a run with the current mutator on this exact patch
    (Sentinel hashes the packaged ``solution.patch``; the draft's copy is accepted too).
    """
    from taskfoundry.validation.mutation import MUTATOR_VERSION

    if summary.get("mutator_version") != MUTATOR_VERSION:
        return f"mutator_version {summary.get('mutator_version')!r} != {MUTATOR_VERSION!r}"
    shas = {_sha(draft.solution_patch)}
    task_dir = ctx.config.root_path / ctx.config.out_dir / draft.task_id
    packaged = task_dir / "solution" / "solution.patch"
    if packaged.is_file():
        shas.add(hashlib.sha256(packaged.read_bytes()).hexdigest())
    if summary.get("patch_sha256") not in shas:
        return "made for a different reference patch"
    return None


def load_survivors(ctx: Context, draft: TaskDraft, regenerate: Regenerate | None = None
                   ) -> tuple[list[Survivor], str]:
    """Survivors of the last mutation run and where they came from (validate|regenerated)."""
    mdir = ctx.config.work_dir / "validate" / draft.task_id / "mutation"
    summary = read_json(mdir / "mutation.json") if (mdir / "mutation.json").is_file() else None
    source = "validate"
    stale = stale_reason(summary, ctx, draft) if summary is not None else None
    if stale:
        log.info("  %s: validate mutation.json unusable (%s); regenerating", draft.task_id, stale)
        summary = None
    if summary is None:
        mdir = ctx.run_dir / "harden" / "mutation" / draft.task_id
        summary = (regenerate or regenerate_mutation)(ctx, draft, mdir)
        source = "regenerated"
    survivors = []
    for rec in summary.get("survivors", []):
        path = mdir / f"{rec['id']}.patch"
        if not path.is_file():
            log.warning("  %s: survivor %s has no patch file; skipped", draft.task_id, rec["id"])
            continue
        survivors.append(Survivor(rec["id"], rec.get("operator", ""), rec.get("description", ""),
                                  path.read_bytes().decode("utf-8"), rec.get("fingerprint") or ""))
    return survivors, source


def format_survivors(survivors: list[Survivor], reference: str) -> str:
    parts = []
    for s in survivors:
        parts.append(f"## {s.id} (operator: {s.operator})\n\n{s.description}\n\n"
                     f"```diff\n{s.diff(reference)}```")
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- model output
@dataclass
class TestCode:
    """New code parsed from a ```python block."""

    imports: list[str] = field(default_factory=list)
    helpers: dict[str, str] = field(default_factory=dict)    # name -> source
    tests: dict[str, str] = field(default_factory=dict)      # test name -> source
    skipped: list[str] = field(default_factory=list)


def _span_source(lines: list[str], node: ast.stmt) -> str:
    start = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
    return "".join(lines[start - 1:node.end_lineno or node.lineno]).rstrip() + "\n"


def parse_test_code(text: str) -> TestCode:
    blocks = [b for b in fenced_blocks(text) if b.lang in ("python", "py")]
    if not blocks:
        raise ParseError("no ```python block with new tests")
    source = blocks[0].body
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ParseError(f"new tests do not parse: {exc}") from exc
    lines = source.splitlines(keepends=True)
    code = TestCode()
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            code.imports.append(ast.unparse(node))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            target = code.tests if node.name.startswith("test") else code.helpers
            target[node.name] = _span_source(lines, node)
        elif isinstance(node, ast.ClassDef):
            code.skipped.append(f"class {node.name} (only top-level test functions are accepted)")
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            names = [t.id for t in ast.walk(node) if isinstance(t, ast.Name)
                     and isinstance(t.ctx, ast.Store)]
            if names:
                code.helpers[names[0]] = _span_source(lines, node)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue                                   # stray docstring
        else:
            code.skipped.append(ast.unparse(node).splitlines()[0][:80])
    return code


@dataclass
class Proposal:
    verdicts: dict[str, dict[str, Any]]           # mutant id -> verdict entry
    code: TestCode
    addition: str = ""
    problems: list[str] = field(default_factory=list)

    def targets(self, survivor_ids: list[str]) -> dict[str, set[str]]:
        """Test name -> the mutants it is meant to kill (all of them if unclaimed)."""
        out: dict[str, set[str]] = {}
        for mid, entry in self.verdicts.items():
            if entry.get("verdict") == "gap":
                for name in entry.get("tests") or []:
                    out.setdefault(str(name), set()).add(mid)
        return {name: out.get(name, set(survivor_ids)) for name in self.code.tests}


def _match_id(raw: str, ids: list[str]) -> str | None:
    raw = raw.strip()
    if raw in ids:
        return raw
    hits = [i for i in ids if i.split("-", 1)[0] == raw.split("-", 1)[0]]
    return hits[0] if len(hits) == 1 else None


def parse_proposal(text: str, survivor_ids: list[str]) -> Proposal:
    problems: list[str] = []
    try:
        data = extract_json(text)
    except ParseError:
        data, problems = [], ["no verdict JSON in the response"]
    entries = data.get("mutants", []) if isinstance(data, dict) else data
    verdicts: dict[str, dict[str, Any]] = {}
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        mid = _match_id(str(entry.get("id", "")), survivor_ids)
        if mid is None:
            problems.append(f"verdict for unknown mutant {entry.get('id')!r} ignored")
            continue
        verdicts[mid] = entry
    try:
        code = parse_test_code(text)
    except ParseError as exc:
        code = TestCode()
        if any(v.get("verdict") == "gap" for v in verdicts.values()):
            problems.append(str(exc))
    try:
        addition = extract_tagged(text, "instruction_addition").strip()
    except ParseError:
        addition = ""
    return Proposal(verdicts=verdicts, code=code, addition=addition, problems=problems)


def judge_equivalence(survivor: Survivor, entry: dict[str, Any]) -> str | None:
    """``None`` if the equivalence claim is acceptable, else why it is rejected."""
    reason = str(entry.get("reason") or "").strip()
    if len(reason) < MIN_REASON_CHARS:
        return "equivalence claimed without a substantive reason"
    if survivor.operator in SUSPICIOUS_OPERATORS and not _UNOBSERVABLE.search(reason):
        return (f"{survivor.operator} rarely preserves behaviour and the reason does not say "
                "why the change is unobservable")
    return None


# --------------------------------------------------------------------------- test file surgery
def _norm_import(line: str) -> str:
    return ast.unparse(ast.parse(line))


def assemble(original: str, imports: list[str], blocks: list[str]) -> str:
    """``original`` plus new imports (after its last top-level import) and appended blocks."""
    tree = ast.parse(original)
    have = {ast.unparse(n) for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))}
    new: list[str] = []
    for line in imports:
        norm = _norm_import(line)
        if norm not in have and norm not in new:
            new.append(norm)
    lines = original.splitlines(keepends=True)
    if new:
        ends = [n.end_lineno or n.lineno for n in tree.body
                if isinstance(n, (ast.Import, ast.ImportFrom))]
        at = max(ends, default=0)
        lines[at:at] = [f"{line}\n" for line in new]
    text = "".join(lines).rstrip("\n") + "\n"
    for block in blocks:
        text += "\n\n" + block.strip("\n") + "\n"
    return text


def top_level_names(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            names.update(t.id for t in ast.walk(node) if isinstance(t, ast.Name)
                         and isinstance(t.ctx, ast.Store))
    return names


def used_helpers(helpers: dict[str, str], tests: list[str]) -> list[str]:
    """Helpers referenced (transitively) by ``tests``, in definition order."""
    used: set[str] = set()
    frontier = list(tests)
    while frontier:
        text = frontier.pop()
        for name, source in helpers.items():
            if name not in used and re.search(rf"\b{re.escape(name)}\b", text):
                used.add(name)
                frontier.append(source)
    return [name for name in helpers if name in used]


# --------------------------------------------------------------------------- alignment
def alignment_problems(ctx: Context, draft: TaskDraft, instruction: str, path: str,
                       tests: dict[str, str]) -> tuple[dict[str, list[str]], dict[str, Any]]:
    """Specify's static check per test plus one reviewer call. Returns problems per test."""
    def static(source: str) -> list[str]:
        return static_problems(instruction, BuildResult(idea=draft.idea,
                                                        test_files={path: source}))

    baseline = set(static(""))
    problems = {name: [p for p in static(src) if p not in baseline] for name, src in tests.items()}
    to_review = {name: src for name, src in tests.items() if not problems[name]}
    review: dict[str, Any] = {}
    if to_review:
        text = f"# {path} (new tests only; the file's existing fixtures are in scope)\n\n"
        text += "\n\n".join(to_review.values())
        try:
            raw = extract_json(ctx.llm.ask("review", stage="review", repo_name=ctx.profile.name,
                                           instruction=instruction, tests=text).text)
            review = raw if isinstance(raw, dict) else {}
        except ParseError:
            review = {}
        entries = [t for t in review.get("tests", []) if isinstance(t, dict)]
        for name in to_review:
            mine = [t for t in entries if re.search(rf"\b{re.escape(name)}\b", str(t.get("test")))]
            if not review:
                problems[name].append("the reviewer output could not be parsed")
            elif not mine:
                problems[name].append("the reviewer did not assess this test")
            for entry in mine:
                if not entry.get("specified", False):
                    problems[name].append("asserts behaviour the statement does not specify: "
                                          f"{entry.get('missing') or entry.get('asserts')}")
    return problems, review


def check_addition(draft: TaskDraft, addition: str, path: str) -> list[str]:
    """Problems with an instruction addition on its own (length, leaks, test names)."""
    if len(addition) > MAX_ADDITION_CHARS:
        return [f"addition is {len(addition)} chars; at most {MAX_ADDITION_CHARS} allowed"]
    original = draft.instruction_md
    extended = original.rstrip("\n") + "\n\n" + addition.strip() + "\n"
    stub = {path: draft.test_files.get(path, "")}
    before = set(static_problems(original, BuildResult(idea=draft.idea, test_files=stub)))
    after = static_problems(extended, BuildResult(idea=draft.idea, test_files=stub))
    return [p for p in after if p not in before]


# --------------------------------------------------------------------------- verification
@dataclass
class Verification:
    nodes: dict[str, list[str]]                              # test name -> node ids
    failures: dict[str, str]                                 # test name -> why rejected
    kills: dict[str, list[str]]                              # test name -> mutants it kills
    mutant_outcomes: dict[str, dict[str, str] | None]        # None: the run errored
    mutant_errors: dict[str, str]
    regressions: list[str]

    @property
    def accepted(self) -> list[str]:
        return [name for name in self.nodes if name not in self.failures]


def _nodes_for(outcomes: dict[str, str], path: str, name: str) -> list[str]:
    stem = f"{path}::{name}"
    return sorted(n for n in outcomes if n == stem or n.startswith(stem + "["))


def verify(ctx: Context, draft: TaskDraft, runner: TestRunner, path: str, source: str,
           targets: dict[str, set[str]], survivors: list[Survivor]) -> Verification:
    """Run the candidate test file at base, with the reference and with every survivor."""
    files = {**draft.test_files, path: source}
    suite = [ctx.profile.test_dir]
    ref = runner.run(draft.solution_patch, files, suite)
    regressions = sorted(n for n in [*draft.fail_to_pass, *draft.pass_to_pass]
                         if ref.outcome(n) != PASSED)
    nodes = {name: _nodes_for(ref.outcomes, path, name) for name in targets}
    every = [n for name in targets for n in nodes[name]]
    base_each = runner.run_each("", files, every) if every else {}
    ref_each = runner.run_each(draft.solution_patch, files, every) if every else {}

    errors: dict[str, str] = {}

    def run_mutant(s: Survivor) -> tuple[str, dict[str, str] | None]:
        try:
            return s.id, runner.run(s.patch, files, suite).outcomes
        except Exception as exc:                       # docker trouble, patch rejected
            errors[s.id] = f"{type(exc).__name__}: {exc}"[-500:]
            return s.id, None

    # containers are independent; the local runner shares one worktree
    workers = MUTANT_WORKERS if getattr(runner, "name", "") == "docker" else 1
    with ThreadPoolExecutor(max_workers=workers) as pool:
        mutant_outcomes = dict(pool.map(run_mutant, survivors))

    roots = [Path(ctx.profile.extra.get("workdir", "/app"))]
    failures: dict[str, str] = {}
    kills: dict[str, list[str]] = {}
    for name, ids in nodes.items():
        kills[name] = sorted(m for m, out in mutant_outcomes.items()
                             if out is not None and ids and any(out.get(n) != PASSED for n in ids))
        if not ids:
            tail = normalise_log(ref.output or "", roots, 1500)
            failures[name] = f"was not collected (syntax, import or fixture error?)\n{tail}"
        elif regressions:
            failures[name] = ("the new tests broke existing tests: "
                              + ", ".join(regressions[:8]))
        elif any(base_each.get(n) == PASSED for n in ids):
            failures[name] = "passes on the unmodified codebase, so it does not test the feature"
        elif any(ref_each.get(n) != PASSED or ref.outcome(n) != PASSED for n in ids):
            message = "\n".join(ref.messages.get(n, "") for n in ids).strip()
            failures[name] = ("fails with the reference implementation"
                              + (f":\n{normalise_log(message, roots, 2000)}" if message else ""))
        elif not set(kills[name]) & targets[name]:
            failures[name] = ("still passes with its target mutant(s) applied: "
                              + ", ".join(sorted(targets[name])))
    return Verification(nodes=nodes, failures=failures, kills=kills,
                        mutant_outcomes=mutant_outcomes, mutant_errors=errors,
                        regressions=regressions)


# --------------------------------------------------------------------------- per task
def test_path(draft: TaskDraft) -> str:
    """The feature test file new tests are appended to (the first, by name)."""
    if not draft.test_files:
        raise ValueError(f"{draft.task_id}: draft has no test files")
    return sorted(draft.test_files)[0]


class Hardener:
    """Hardens one draft. Holds the evolving candidate set across the (≤2) rounds."""

    def __init__(self, ctx: Context, draft: TaskDraft, runner: TestRunner,
                 survivors: list[Survivor]) -> None:
        self.ctx, self.draft, self.runner = ctx, draft, runner
        self.path = test_path(draft)
        self.original = draft.test_files[self.path]
        self.taken = top_level_names(self.original)
        self.survivors = survivors
        self.instruction = draft.instruction_md
        self.imports: list[str] = []
        self.helpers: dict[str, str] = {}
        self.tests: dict[str, str] = {}                  # candidates still in play
        self.targets: dict[str, set[str]] = {}
        self.rejected: dict[str, str] = {}               # test name -> final reason
        self.rounds: list[dict[str, Any]] = []

    # ---- candidate bookkeeping --------------------------------------------------------
    def absorb(self, code: TestCode, targets: dict[str, set[str]]) -> dict[str, str]:
        """Take new tests in; returns tests refused outright (name clashes)."""
        refused: dict[str, str] = {}
        self.imports += [i for i in code.imports if i not in self.imports]
        for name, src in code.helpers.items():
            if name in self.taken:
                refused[f"helper {name}"] = "clashes with a name already in the test file"
            else:
                self.helpers[name] = src
        for name, src in code.tests.items():
            if name in self.taken:
                refused[name] = "clashes with a name already in the test file"
                continue
            self.tests[name] = src
            self.targets[name] = targets.get(name, set()) or {s.id for s in self.survivors}
        return refused

    def source(self, names: list[str]) -> str:
        bodies = [self.tests[n] for n in names]
        helpers = [self.helpers[h] for h in used_helpers(self.helpers, bodies)]
        try:
            return assemble(self.original, self.imports, [*helpers, *bodies])
        except SyntaxError:
            return assemble(self.original, [], [*helpers, *bodies])

    # ---- one round ----------------------------------------------------------------------
    def check(self, names: list[str], instruction: str) -> tuple[list[str], dict[str, str],
                                                                  dict[str, Any]]:
        problems, review = alignment_problems(self.ctx, self.draft, instruction, self.path,
                                              {n: self.tests[n] for n in names})
        failed = {n: "; ".join(p) for n, p in problems.items() if p}
        return [n for n in names if n not in failed], failed, review

    def run_round(self, round_no: int, names: list[str], fixed: list[str]
                  ) -> tuple[Verification | None, dict[str, str]]:
        """Align ``names`` (already-verified tests are skipped) then verify all of them."""
        to_check = [n for n in names if n not in fixed]
        aligned, misaligned, review = self.check(to_check, self.instruction) if to_check \
            else ([], {}, {})
        candidates = [n for n in names if n in fixed or n in aligned]
        verification = None
        if candidates:
            verification = verify(self.ctx, self.draft, self.runner, self.path,
                                  self.source(candidates),
                                  {n: self.targets[n] for n in candidates}, self.survivors)
        failures = {**misaligned, **(verification.failures if verification else {})}
        self.rounds.append({
            "round": round_no, "candidates": names, "alignment_failures": misaligned,
            "review_verdict": review.get("verdict") if review else None,
            "verification": None if verification is None else {
                "nodes": verification.nodes, "failures": verification.failures,
                "kills": verification.kills, "regressions": verification.regressions,
                "mutant_errors": verification.mutant_errors,
                "mutant_status": {m: ("error" if o is None else "ran")
                                  for m, o in verification.mutant_outcomes.items()},
            },
        })
        return verification, failures

    def repair(self, failures: dict[str, str], accepted: list[str]) -> list[str]:
        targeted = {m for n in failures if n in self.targets for m in self.targets[n]}
        lines = [f"## {name}\n\nTargets: {', '.join(sorted(self.targets.get(name, ())))}\n\n"
                 f"Rejected because it {reason}\n\n```python\n{self.tests.get(name, '')}```"
                 for name, reason in failures.items() if name in self.tests]
        response = self.ctx.llm.ask(
            "harden_repair", stage="harden", repo_name=self.ctx.profile.name,
            instruction=self.instruction, patch=self.draft.solution_patch, test_path=self.path,
            tests=self.source(accepted),
            survivors=format_survivors([s for s in self.survivors if s.id in targeted],
                                       self.draft.solution_patch),
            failures="\n\n".join(lines))
        try:
            code = parse_test_code(response.text)
        except ParseError as exc:
            self.rounds.append({"round": "repair-parse", "error": str(exc)})
            return []
        union = targeted or {s.id for s in self.survivors}
        for name in failures:
            self.tests.pop(name, None)
        targets = {n: (self.targets.get(n) or union) for n in code.tests}
        refused = self.absorb(code, targets)
        self.rejected.update(refused)
        return [n for n in code.tests if n not in refused]


def harden_task(ctx: Context, draft: TaskDraft, runner: TestRunner, survivors: list[Survivor],
                source: str = "validate") -> tuple[TaskDraft, dict[str, Any]]:
    """Harden one draft; returns the updated draft and the full record."""
    prior = draft.metadata.get("hardening") or {}
    prior_claims = {c["id"]: c for c in draft.metadata.get("equivalent_mutants") or []
                    if isinstance(c, dict) and c.get("id")}
    kept_claims: list[dict[str, Any]] = []
    todo: list[Survivor] = []
    for s in survivors:
        claim = prior_claims.get(s.id)
        if claim and claim.get("fingerprint", "") == s.fingerprint:
            kept_claims.append(claim)
        else:
            todo.append(s)
    record: dict[str, Any] = {
        "task_id": draft.task_id, "survivor_source": source,
        "survivors": [s.brief() for s in survivors],
        "carried_equivalent": [c["id"] for c in kept_claims],
    }
    if not todo:
        record["note"] = "no new survivors to harden"
        result = _summary(prior, [], [], kept_claims, [], [])
        return _updated(ctx, draft, draft.test_files[test_path(draft)] if draft.test_files else "",
                        [], draft.instruction_md, result, record), record

    h = Hardener(ctx, draft, runner, todo)
    ids = [s.id for s in todo]
    response = ctx.llm.ask("harden", stage="harden", repo_name=ctx.profile.name,
                           instruction=draft.instruction_md, patch=draft.solution_patch,
                           test_path=h.path, tests=h.original,
                           survivors=format_survivors(todo, draft.solution_patch))
    proposal = parse_proposal(response.text, ids)
    record["model"] = {"verdicts": proposal.verdicts, "problems": proposal.problems,
                       "skipped_code": proposal.code.skipped, "addition": proposal.addition}

    # ---- equivalence claims (re-checked against the new tests below)
    claims: dict[str, str] = {}
    rejected_claims: dict[str, str] = {}
    by_id = {s.id: s for s in todo}
    for mid, entry in proposal.verdicts.items():
        if entry.get("verdict") == "equivalent":
            why = judge_equivalence(by_id[mid], entry)
            if why:
                rejected_claims[mid] = why
            else:
                claims[mid] = str(entry["reason"]).strip()

    # ---- instruction addition
    reliant = {n for mid, e in proposal.verdicts.items() if e.get("needs_instruction")
               for n in e.get("tests") or []}
    addition = proposal.addition
    addition_problems = check_addition(draft, addition, h.path) if addition else []
    if addition and not addition_problems:
        h.instruction = draft.instruction_md.rstrip("\n") + "\n\n" + addition.strip() + "\n"
    refused = h.absorb(proposal.code, proposal.targets(ids))
    h.rejected.update(refused)
    if addition_problems:
        for name in [n for n in h.tests if n in reliant]:
            h.rejected[name] = "relies on a rejected instruction addition"
            h.tests.pop(name)

    # ---- round 1 (+ at most one repair round)
    names = list(h.tests)
    verification, failures = h.run_round(1, names, fixed=[]) if names else (None, {})
    accepted = [n for n in names if n not in failures]
    for round_no in range(2, 2 + MAX_REPAIR_ROUNDS):
        repairable = {n: r for n, r in failures.items() if n in h.tests}
        if not repairable:
            break
        repaired = h.repair(repairable, accepted)
        if not repaired:
            for n, r in repairable.items():
                h.rejected[n] = r
            break
        names = [*accepted, *repaired]
        verification, failures = h.run_round(round_no, names, fixed=accepted)
        for n in repairable:
            if n not in repaired:
                h.rejected[n] = repairable[n]
        accepted = [n for n in names if n not in failures]
    for n, r in failures.items():
        h.rejected.setdefault(n, r)

    # ---- the addition passed its checks and the accepted tests were reviewed against
    # it; keep it whenever a test was accepted, drop it otherwise
    instruction = draft.instruction_md
    if h.instruction != draft.instruction_md:
        if accepted:
            instruction = h.instruction
        else:
            addition_problems = ["no new test was accepted"]

    # ---- final kill status, graded the way the mutation check grades
    from taskfoundry.validation.grading import compute_reward

    added_nodes = [node for n in accepted for node in verification.nodes[n]] if accepted \
        and verification else []
    f2p = [*draft.fail_to_pass, *added_nodes]
    killed, surviving, errored = [], [], []
    for s in todo:
        outcomes = verification.mutant_outcomes.get(s.id) if verification and accepted else None
        if verification and accepted and s.id in verification.mutant_errors:
            errored.append(s.id)
            surviving.append(s.id)
            continue
        if accepted and compute_reward(outcomes or None, f2p, draft.pass_to_pass)[0] < 1.0:
            killed.append(s.id)
        else:
            surviving.append(s.id)
    equivalent = []
    for mid in surviving:
        if mid in claims:
            equivalent.append({"id": mid, "reason": claims[mid], "operator": by_id[mid].operator,
                               **({"fingerprint": by_id[mid].fingerprint}
                                  if by_id[mid].fingerprint else {})})
    for mid in killed:
        if mid in claims:
            rejected_claims[mid] = "claimed equivalent but a new test kills it"
    still = [m for m in surviving if m not in claims]

    record.update({
        "rounds": h.rounds,
        "instruction_addition": {"text": addition, "accepted": instruction != draft.instruction_md,
                                 "problems": addition_problems},
        "accepted_tests": {n: {"nodes": verification.nodes[n], "kills": verification.kills[n],
                               "targets": sorted(h.targets[n])} for n in accepted}
        if verification else {},
        "rejected_tests": h.rejected,
        "rejected_equivalent": rejected_claims,
        "mutant_errors": errored,
    })
    result = _summary(prior, added_nodes, killed, [*kept_claims, *equivalent], still,
                      [n for n in accepted])
    result["instruction_changed"] = instruction != draft.instruction_md or bool(
        prior.get("instruction_changed"))
    source_text = h.source(accepted) if accepted else h.original
    return _updated(ctx, draft, source_text, added_nodes, instruction, result, record), record


def _summary(prior: dict[str, Any], added: list[str], killed: list[str],
             equivalent: list[dict[str, Any]], still: list[str], tests: list[str]
             ) -> dict[str, Any]:
    return {
        "added_tests": [*prior.get("added_tests", []), *added],
        "killed": sorted({*prior.get("killed", []), *killed}),
        "equivalent": [{"id": c["id"], "reason": c["reason"]} for c in equivalent],
        "still_surviving": sorted(still),
        "_equivalent_full": equivalent,
    }


def _updated(ctx: Context, draft: TaskDraft, source: str, added: list[str], instruction: str,
             result: dict[str, Any], record: dict[str, Any]) -> TaskDraft:
    equivalent = result.pop("_equivalent_full")
    test_files = dict(draft.test_files)
    if added:
        test_files[test_path(draft)] = source
    metadata = {**draft.metadata, "hardening": result,
                "equivalent_mutants": sorted(equivalent, key=lambda c: c["id"])}
    metadata["models"] = {**metadata.get("models", {}), "harden": ctx.config.model_for("harden")}
    record["result"] = result
    return TaskDraft(
        task_id=draft.task_id, idea=draft.idea, instruction_md=instruction,
        solution_patch=draft.solution_patch, test_files=test_files,
        fail_to_pass=[*draft.fail_to_pass, *[n for n in added if n not in draft.fail_to_pass]],
        pass_to_pass=list(draft.pass_to_pass), difficulty=draft.difficulty,
        generation_log=[*draft.generation_log,
                        {"phase": "harden", "added": added, "killed": result["killed"],
                         "equivalent": [c["id"] for c in result["equivalent"]],
                         "still_surviving": result["still_surviving"]}],
        metadata=metadata,
    )


# --------------------------------------------------------------------------- stage
def run(ctx: Context, *, only: list[str] | None = None, runner: TestRunner | None = None,
        regenerate: Regenerate | None = None) -> list[str]:
    """Harden every draft (or those whose task id / idea id is in ``only``).

    Returns the task ids whose draft changed.
    """
    paths = sorted(ctx.config.drafts_dir.glob("*.json"))
    drafts = [load_draft(p) for p in paths]
    if only:
        drafts = [d for d in drafts if d.task_id in only or d.idea.idea_id in only]
    if runner is None:
        from taskfoundry.stages.testrun import DockerRunner

        runner = DockerRunner(ctx.profile)
    changed: list[str] = []
    with stage(ctx, "harden", tasks=len(drafts)):
        for draft in drafts:
            log.info("-- hardening %s", draft.task_id)
            try:
                survivors, source = load_survivors(ctx, draft, regenerate)
                new, record = harden_task(ctx, draft, runner, survivors, source)
            except CacheMiss:
                raise
            except Exception as exc:                   # one bad task must not stop the rest
                log.exception("  %s: hardening failed", draft.task_id)
                write_json(ctx.run_dir / "harden" / f"{draft.task_id}.json",
                           {"task_id": draft.task_id, "error": f"{type(exc).__name__}: {exc}"})
                ctx.runlog({"event": "harden", "task_id": draft.task_id, "error": str(exc)})
                continue
            write_json(ctx.run_dir / "harden" / f"{draft.task_id}.json", record)
            dump(new, ctx.config.drafts_dir / f"{draft.task_id}.json")
            res = new.metadata["hardening"]
            if (new.fail_to_pass != draft.fail_to_pass
                    or new.instruction_md != draft.instruction_md
                    or (new.metadata.get("equivalent_mutants") or [])
                    != (draft.metadata.get("equivalent_mutants") or [])):
                changed.append(draft.task_id)
            log.info("  %s: survivors=%d killed=%d equivalent=%d still=%d added_tests=%d",
                     draft.task_id, len(survivors), len(res["killed"]), len(res["equivalent"]),
                     len(res["still_surviving"]), len(new.fail_to_pass) - len(draft.fail_to_pass))
            ctx.runlog({"event": "harden", "task_id": draft.task_id, "survivors": len(survivors),
                        "killed": res["killed"], "equivalent": [c["id"] for c in res["equivalent"]],
                        "still_surviving": res["still_surviving"],
                        "added_tests": len(new.fail_to_pass) - len(draft.fail_to_pass)})
    return changed
