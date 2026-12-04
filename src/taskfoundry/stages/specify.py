"""Stage 3 - specify: write ``instruction.md`` and prove it matches the tests.

1. The model writes an issue-style task statement from the idea, the final
   patch and the tests.
2. **Spec-test alignment check**, two independent guards:
   * static: every user-visible string a test asserts on must appear verbatim,
     every new public name must be mentioned, and nothing may leak test
     names/files or the existence of a grader;
   * reviewer: a second model call lists what each test asserts and whether the
     statement specifies it.
3. Any finding is fed to a revision call (up to ``max_spec_rounds``).
4. The :class:`TaskDraft` is written to ``runs/<id>/drafts/<task_id>.json``.
"""

from __future__ import annotations

import ast
import logging
import re
from typing import Any

from taskfoundry.llm.parsing import ParseError, extract_json, extract_tagged
from taskfoundry.models import TaskDraft, dump
from taskfoundry.stages import implement
from taskfoundry.stages.common import Context, stage
from taskfoundry.stages.implement import BuildResult, difficulty, format_idea
from taskfoundry.stages.novelty import new_names

log = logging.getLogger("taskfoundry")

_LEAKS = [
    (re.compile(r"\bpytest\b", re.I), "mentions pytest"),
    (re.compile(r"\bhidden tests?\b|\btest (suite|file|case)s?\b|\bunit tests?\b", re.I),
     "mentions tests"),
    (re.compile(r"\b(reference|oracle) (solution|implementation)\b|\bsolution patch\b", re.I),
     "mentions the reference solution"),
]


# --------------------------------------------------------------------------- static checks
def _strings(node: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


_VISIBLE_ATTRS = {"output", "stdout", "stderr", "message", "msg", "value", "args"}


def _is_user_visible(expr: ast.AST) -> bool:
    """Does this expression read what a user sees: CLI output, an exception's text?"""
    for node in ast.walk(expr):
        if isinstance(node, ast.Attribute) and node.attr in _VISIBLE_ATTRS:
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)                 and node.func.id in ("str", "repr"):
            return True
        if isinstance(node, ast.Name) and re.search(r"err|exc|message|output", node.id, re.I):
            return True
    return False


def asserted_literals(test_source: str) -> list[str]:
    """User-visible strings the tests assert on: CLI output / exception text compared in
    ``assert`` statements, and ``pytest.raises(match=...)`` patterns. Plain return values
    are left to the reviewer, since the statement may describe them by rule."""
    found: list[str] = []
    tree = ast.parse(test_source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) and isinstance(node.test, ast.Compare):
            operands = [node.test.left, *node.test.comparators]
            if any(_is_user_visible(op) for op in operands):
                found += _strings(node.test)
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "match" and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, str):
                    found.append(_unregex(kw.value.value))
    out: list[str] = []
    for text in found:
        for line in text.splitlines():
            line = line.strip()
            if len(line) >= 6 and " " in line and re.search(r"[A-Za-z]{3}", line) \
                    and line not in out:
                out.append(line)
    return out


def _unregex(pattern: str) -> str:
    """Best-effort literal text of a ``match=`` regex (``re.escape`` output or simple patterns)."""
    text = pattern.removeprefix("^").removesuffix("$")
    text = re.sub(r"\\(.)", r"\1", text)
    return re.sub(r"\.\*|\.\+", " ", text)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("`", "")).strip()


def static_problems(instruction: str, result: BuildResult) -> list[str]:
    problems: list[str] = []
    body = _norm(instruction)
    for path, source in result.test_files.items():
        for literal in asserted_literals(source):
            if _norm(literal) not in body:
                problems.append(f"The statement must quote this user-visible text verbatim: "
                                f"`{literal}`")
        stem = path.rsplit("/", 1)[-1].removesuffix(".py")
        test_names = re.findall(r"^\s*def (test_\w+)", source, flags=re.MULTILINE)
        for name in [stem, *test_names]:
            if name in instruction:
                problems.append(f"Leak: the statement mentions `{name}`.")
    for pattern, what in _LEAKS:
        if pattern.search(instruction):
            problems.append(f"Leak: the statement {what}.")
    for name in new_names(result.idea):
        if name not in instruction:
            problems.append(f"The new public name `{name}` is never named in the statement.")
    return problems


def review_problems(review: dict[str, Any]) -> list[str]:
    problems = [f"Unspecified behaviour ({t.get('test', '?')}): {t.get('missing') or t.get('asserts')}"
                for t in review.get("tests", []) if not t.get("specified", False)]
    problems += [f"Leak: {leak}" for leak in review.get("leaks", []) if leak]
    return problems


# --------------------------------------------------------------------------- stage
def specify(ctx: Context, result: BuildResult) -> TaskDraft:
    cfg, profile = ctx.config, ctx.profile
    tests = "\n\n".join(f"# {p}\n{c}" for p, c in result.test_files.items())
    common = {"repo_name": profile.name, "tests": tests}
    response = ctx.llm.ask("specify", stage="specify", base_ref=profile.base_ref,
                           idea=format_idea(result.idea), patch=result.patch, **common)
    instruction = extract_tagged(response.text, "instruction")
    history: list[dict[str, Any]] = []
    problems: list[str] = []
    for round_no in range(cfg.max_spec_rounds + 1):
        problems = static_problems(instruction, result)
        try:
            review = extract_json(ctx.llm.ask("review", stage="review",
                                              instruction=instruction, **common).text)
        except ParseError:
            review = {"tests": [], "leaks": [], "verdict": "unparseable"}
        problems += review_problems(review if isinstance(review, dict) else {})
        history.append({"round": round_no, "problems": problems,
                        "reviewed_tests": len(review.get("tests", [])) if isinstance(review, dict) else 0})
        ctx.runlog({"event": "spec_round", "idea": result.idea.idea_id, "round": round_no,
                    "problems": len(problems)})
        if not problems or round_no == cfg.max_spec_rounds:
            break
        response = ctx.llm.ask("revise", stage="specify", instruction=instruction,
                               problems="\n".join(f"- {p}" for p in problems), **common)
        instruction = extract_tagged(response.text, "instruction")
    if problems:
        log.warning("  %s: %d spec-alignment problems remain", result.idea.idea_id, len(problems))

    return TaskDraft(
        task_id=f"{profile.name}-{result.idea.idea_id}",
        idea=result.idea,
        instruction_md=instruction,
        solution_patch=result.patch,
        test_files=result.test_files,
        fail_to_pass=result.fail_to_pass,
        pass_to_pass=result.pass_to_pass,
        difficulty=difficulty(result.patch),
        generation_log=[*({"phase": "implement", **r} for r in result.rounds),
                        *({"phase": "specify", **h} for h in history)],
        metadata={
            "repo": profile.name, "base_commit": profile.base_commit, "run_id": cfg.run_id,
            "test_runner": result.runner, "implementation_notes": result.notes,
            "spec_alignment": {"ok": not problems, "open_problems": problems},
            "backend": cfg.backend, "models": {s: cfg.model_for(s) for s in
                                               ("ideate", "implement", "repair", "specify", "review")},
        },
    )


def run(ctx: Context, only: list[str] | None = None) -> list[TaskDraft]:
    results = implement.load_ok(ctx)
    if only:
        results = [r for r in results if r.idea.idea_id in only]
    drafts: list[TaskDraft] = []
    with stage(ctx, "specify", tasks=len(results)):
        for result in results[: ctx.config.count]:
            log.info("-- specifying %s", result.idea.idea_id)
            draft = specify(ctx, result)
            dump(draft, ctx.config.drafts_dir / f"{draft.task_id}.json")
            ctx.runlog({"event": "draft", "task_id": draft.task_id,
                        "spec_ok": draft.metadata["spec_alignment"]["ok"],
                        "f2p": len(draft.fail_to_pass), "difficulty": draft.difficulty})
            drafts.append(draft)
    return drafts

