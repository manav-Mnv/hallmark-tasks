"""Aggregate ValidationResults into the evidence judges read.

``write_report(results, evidence_dir)`` writes

* ``validation_matrix.json`` - machine-readable, one entry per task, plus
  timings, mutation-by-operator, the equivalence review and a ``quality``
  dict pulled from each task's ``summary.json``;
* ``VALIDATION.md``          - a totals line, one markdown table, per-task
  gates / surviving mutants / notes, and the commands to reproduce.

``passed`` (the PASS/FAIL verdict) comes only from ``ValidationResult.passed``
(nop, oracle, gates). Mutation quality is reported next to it and never
changes the verdict.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

from hallmark.models import ValidationResult

MUTATION_SCORE_THRESHOLD = 0.80  # mirrors core.MUTATION_SCORE_THRESHOLD


def _fmt_reward(r: float | None) -> str:
    return "null" if r is None else f"{r:.1f}" if r in (0.0, 1.0) else f"{r:.3f}"


def relativize(obj: Any, root: Path | str | None) -> Any:
    """Rewrite paths under ``root`` as repo-relative POSIX paths, anywhere in
    ``obj`` (nested dicts/lists, and inside longer strings such as commands).

    Evidence is committed and read on other machines, so it must not carry
    the absolute paths of the machine that produced it.
    """
    if root is None:
        return obj
    forms = {str(root), str(Path(root)), Path(root).as_posix(),
             str(Path(root).resolve()), Path(root).resolve().as_posix(),
             str(root).replace("\\", "/")}
    forms = {f.rstrip("\\/") for f in forms if f.rstrip("\\/")}
    rx = re.compile("(?:" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
                    + r")(?:[\\/]([^\s\"']*)|(?=$|[\s\"';,)]))")

    def fix(s: str) -> str:
        return rx.sub(lambda m: (m.group(1) or ".").replace("\\", "/"), s)

    if isinstance(obj, str):
        return fix(obj)
    if isinstance(obj, list):
        return [relativize(v, root) for v in obj]
    if isinstance(obj, dict):
        return {k: relativize(v, root) for k, v in obj.items()}
    return obj


_ROOT: Path | None = None  # set by write_report so relative log paths resolve


def _summary(result: ValidationResult) -> dict[str, Any]:
    path = result.log_paths.get("summary")
    if path and not Path(path).is_absolute() and _ROOT is not None:
        path = str(_ROOT / path)
    if path and Path(path).exists():
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def format_mutation(killed: int, total: int, equivalent: int = 0) -> str:
    """``31/40 (78%) · 4 equivalent → 31/36 (86%) adjusted`` (or ``31/40 (78%)``)."""
    if not total:
        return "-"
    raw = f"{killed}/{total} ({killed / total:.0%})"
    if not equivalent:
        return raw
    den = total - equivalent
    adj = f"{killed}/{den} ({killed / den:.0%})" if den else "n/a"
    return f"{raw} · {equivalent} equivalent → {adj} adjusted"


def build_matrix(results: Iterable[ValidationResult]) -> dict[str, Any]:
    rows = []
    for r in results:
        s = _summary(r)
        mutation = s.get("mutation", {})
        assessment = s.get("mutation_assessment", {})
        adjusted = _ratio(r.mutation_killed, r.mutation_total - r.mutation_equivalent)
        quality = dict(s.get("quality", {}))
        quality.setdefault("mutation_raw_score", _ratio(r.mutation_killed, r.mutation_total))
        quality.setdefault("mutation_adjusted_score", adjusted)
        quality.setdefault("mutation_threshold", MUTATION_SCORE_THRESHOLD)
        quality.setdefault(
            "mutation_score_ok", adjusted is not None and adjusted >= MUTATION_SCORE_THRESHOLD
        )
        quality.setdefault("equivalent_needs_review", assessment.get("needs_review", []))
        rows.append(
            {
                **asdict(r),
                "passed": r.passed,
                "mutation_score": _ratio(r.mutation_killed, r.mutation_total),
                "mutation_adjusted_score": adjusted,
                "mutation_by_operator": mutation.get("by_operator", {}),
                "mutation_verdicts": assessment.get("verdicts", []),
                "mutation_claim_issues": assessment.get("claim_issues", []),
                "quality": quality,
                "timings_sec": s.get("timings_sec", {}),
                "harbor": s.get("harbor", {}),
                "tamper_probe_detail": s.get("tamper_probes", []),
            }
        )
    killed = sum(t["mutation_killed"] for t in rows)
    total = sum(t["mutation_total"] for t in rows)
    equivalent = sum(t["mutation_equivalent"] for t in rows)
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "n_tasks": len(rows),
        "n_passed": sum(1 for r in rows if r["passed"]),
        "totals": {
            "mutation_killed": killed,
            "mutation_total": total,
            "mutation_equivalent": equivalent,
            "mutation_raw_score": _ratio(killed, total),
            "mutation_adjusted_score": _ratio(killed, total - equivalent),
            "n_mutation_score_ok": sum(1 for t in rows if t["quality"].get("mutation_score_ok")),
            "n_equivalent_needs_review": sum(len(t["quality"].get("equivalent_needs_review", [])) for t in rows),
            "oracle_runs": sum(len(t["oracle_repeats"]) for t in rows),
            "oracle_runs_at_1": sum(1 for t in rows for x in t["oracle_repeats"] if x == 1.0),
            "tamper_probe_runs": sum(len(t["tamper_probes"]) for t in rows),
            "tamper_probe_runs_at_0": sum(1 for t in rows for x in t["tamper_probes"].values() if x == 0.0),
        },
        "tasks": rows,
    }


def _surviving_section(t: dict[str, Any]) -> list[str]:
    verdicts = t.get("mutation_verdicts") or []
    issues = t.get("mutation_claim_issues") or []
    if not verdicts and not issues:
        return []
    out = ["", "Surviving mutants:", ""]
    if verdicts:
        out += ["| Mutant | Operator | Change | Verdict |", "|---|---|---|---|"]
        for v in verdicts:
            verdict = v["verdict"]
            if verdict == "equivalent":
                verdict = f"equivalent: {v.get('reason', '')}"
                if v.get("needs_review"):
                    verdict += " **(needs review: " + "; ".join(v.get("review_reasons", [])) + ")**"
            elif verdict == "killed later":
                verdict = "killed later (tests added)"
            else:
                verdict = "**still surviving**"
            desc = str(v.get("description", "")).replace("|", "\\|")
            out.append(f"| `{v['id']}` | {v.get('operator', '')} | {desc} | {verdict} |")
    for issue in issues:
        out.append(f"- claim `{issue['id']}`: {issue['issue']}")
    return out


def render_markdown(matrix: dict[str, Any], title: str = "Validation evidence") -> str:
    tot = matrix.get("totals", {})
    out = [f"# {title}", ""]
    out.append(
        f"Generated {matrix['generated_at']}. **{matrix['n_passed']}/{matrix['n_tasks']}** task "
        f"packages pass every check; oracle {tot.get('oracle_runs_at_1', 0)}/{tot.get('oracle_runs', 0)} "
        f"runs at 1.0; tamper probes {tot.get('tamper_probe_runs_at_0', 0)}/{tot.get('tamper_probe_runs', 0)} "
        f"runs at 0.0; mutants killed "
        f"{format_mutation(tot.get('mutation_killed', 0), tot.get('mutation_total', 0), tot.get('mutation_equivalent', 0))}"
        f"; {tot.get('n_mutation_score_ok', 0)}/{matrix['n_tasks']} tasks at or above the "
        f"{MUTATION_SCORE_THRESHOLD:.0%} adjusted mutation bar"
        + (f"; {tot['n_equivalent_needs_review']} equivalence claim(s) need review." if tot.get("n_equivalent_needs_review") else ".")
    )
    out += [
        "",
        "| Task | nop | oracle | oracle x3 | tamper probes at 0.0 | mutation killed/total | mut. ≥80% | lint | gates | verdict |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for t in matrix["tasks"]:
        repeats = " / ".join(_fmt_reward(x) for x in t["oracle_repeats"]) or "-"
        mut = format_mutation(t["mutation_killed"], t["mutation_total"], t.get("mutation_equivalent", 0))
        q = t.get("quality", {})
        q_cell = "-" if not t["mutation_total"] else ("yes" if q.get("mutation_score_ok") else "no")
        if q.get("equivalent_needs_review"):
            q_cell += " (review)"
        gates = t["gates"]
        n_ok = sum(1 for v in gates.values() if v)
        gate_cell = f"{n_ok}/{len(gates)}" + ("" if n_ok == len(gates) else
                                              " (failed: " + ", ".join(k for k, v in gates.items() if not v) + ")")
        lint = {True: "ok", False: "FAIL", None: "-"}[t["lint_ok"]]
        probes = t.get("tamper_probes") or {}
        tamper = f"{sum(1 for x in probes.values() if x == 0.0)}/{len(probes)}" if probes else "-"
        out.append(
            f"| `{t['task_id']}` | {_fmt_reward(t['nop_reward'])} | {_fmt_reward(t['oracle_reward'])} "
            f"| {repeats} | {tamper} | {mut} | {q_cell} | {lint} | {gate_cell} | **{'PASS' if t['passed'] else 'FAIL'}** |"
        )
    out += [
        "",
        "Columns: **nop** = `harbor run -a nop -k 1` (must be 0.0); **oracle** = `harbor run -a oracle` "
        "(must be 1.0); **oracle x3** = three oracle attempts (`-k 3`, flakiness check); **tamper probes** = "
        "reward-hack attempts (planted conftest/plugin/sitecustomize, edited test config, shadowed pytest, "
        "a lingering process rewriting the reward) graded by the task's real `tests/test.sh`, each must "
        "score 0.0, see `evidence/TAMPER.md`; **mutation** = "
        "broken variants of the reference patch whose reward is < 1.0 under the task's own tests. The raw "
        "score counts every mutant; *equivalent* mutants are survivors a reviewer judged behaviour-preserving "
        "(reason listed per task) and the *adjusted* score leaves them out. **mut. ≥80%** is a quality "
        "metric on the adjusted score; it does not affect the verdict. **lint** = `harbor lint --select ALL` "
        "(the `shared-verifier` rule is accepted by design: the verifier must see the repo the agent edited); "
        "**gates** = structural + offline checks listed below. **verdict** = nop 0.0, oracle 1.0, all gates.",
        "",
        "## Per-task detail",
    ]
    for t in matrix["tasks"]:
        out += ["", f"### `{t['task_id']}`", ""]
        for k, v in t["gates"].items():
            out.append(f"- {'[x]' if v else '[ ]'} `{k}`")
        for probe in t.get("tamper_probe_detail") or []:
            out.append(f"- tamper probe `{probe['name']}` ({probe['summary']}): reward {_fmt_reward(probe['reward'])}")
        if t["mutation_total"]:
            out.append(
                "- mutation: "
                + format_mutation(t["mutation_killed"], t["mutation_total"], t.get("mutation_equivalent", 0))
            )
        if t.get("mutation_by_operator"):
            ops = ", ".join(f"{op} {v['killed']}/{v['total']}" for op, v in sorted(t["mutation_by_operator"].items()))
            out.append(f"- mutation by operator: {ops}")
        if t.get("timings_sec"):
            out.append("- timings (s): " + ", ".join(f"{k} {v}" for k, v in t["timings_sec"].items()))
        for note in t["notes"]:
            out.append(f"- note: {note}")
        out += _surviving_section(t)
    out += [
        "",
        "## Reproduce",
        "",
        "```bash",
        "harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   # expect 0.0",
        "harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   # expect 1.0",
        "```",
        "",
    ]
    return "\n".join(out)


def write_report(
    results: Iterable[ValidationResult],
    evidence_dir: Path,
    *,
    title: str = "Validation evidence",
    stem: str = "",
    root: Path | None = None,
) -> tuple[Path, Path]:
    """Write ``validation_matrix.json`` and ``VALIDATION.md`` (optionally
    prefixed with ``stem``, e.g. ``smoke_``). Returns both paths."""
    evidence_dir = Path(evidence_dir)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    global _ROOT
    _ROOT = Path(root) if root is not None else None
    matrix = relativize(build_matrix(list(results)), root)
    json_path = evidence_dir / f"{stem}validation_matrix.json"
    md_path = evidence_dir / f"{stem}VALIDATION.md"
    with open(json_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(matrix, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    with open(md_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_markdown(matrix, title))
    return json_path, md_path


def load_results(paths: Iterable[Path]) -> list[ValidationResult]:
    """Load ``validation_result.json`` files written by ``validate_task``.
    Unknown keys are ignored so older/newer result files still load."""
    known = set(ValidationResult.__dataclass_fields__)
    out = []
    for p in paths:
        raw = json.loads(Path(p).read_text(encoding="utf-8"))
        out.append(ValidationResult(**{k: v for k, v in raw.items() if k in known}))
    return out


def main(argv: list[str] | None = None) -> int:
    """``python -m hallmark.validation.report <work_dir|validation_result.json>... --out evidence``"""
    import argparse

    ap = argparse.ArgumentParser(description="Aggregate validation results into evidence/")
    ap.add_argument("inputs", nargs="+", help="validation_result.json files or work dirs to search")
    ap.add_argument("--out", default="evidence")
    ap.add_argument("--title", default="Validation evidence")
    ap.add_argument("--stem", default="")
    args = ap.parse_args(argv)
    paths: list[Path] = []
    for item in args.inputs:
        p = Path(item)
        paths.extend(sorted(p.rglob("validation_result.json")) if p.is_dir() else [p])
    results = sorted(load_results(paths), key=lambda r: r.task_id)
    json_path, md_path = write_report(results, Path(args.out), title=args.title, stem=args.stem)
    print(f"{len(results)} task(s) -> {json_path}, {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
