"""Aggregate ValidationResults into the evidence judges read.

``write_report(results, evidence_dir)`` writes

* ``validation_matrix.json`` - machine-readable, one entry per task, plus
  timings/mutation-by-operator pulled from each task's ``summary.json``;
* ``VALIDATION.md``          - one markdown table + per-task notes + the exact
  commands to reproduce.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

from taskfoundry.models import ValidationResult


def _fmt_reward(r: float | None) -> str:
    return "null" if r is None else f"{r:.1f}" if r in (0.0, 1.0) else f"{r:.3f}"


def _summary(result: ValidationResult) -> dict[str, Any]:
    path = result.log_paths.get("summary")
    if path and Path(path).exists():
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def _verdict(result: ValidationResult) -> str:
    return "PASS" if result.passed else "FAIL"


def build_matrix(results: Iterable[ValidationResult]) -> dict[str, Any]:
    rows = []
    for r in results:
        s = _summary(r)
        mutation = s.get("mutation", {})
        rows.append(
            {
                **asdict(r),
                "passed": r.passed,
                "mutation_score": (r.mutation_killed / r.mutation_total) if r.mutation_total else None,
                "mutation_by_operator": mutation.get("by_operator", {}),
                "timings_sec": s.get("timings_sec", {}),
                "harbor": s.get("harbor", {}),
            }
        )
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "n_tasks": len(rows),
        "n_passed": sum(1 for r in rows if r["passed"]),
        "tasks": rows,
    }


def render_markdown(matrix: dict[str, Any], title: str = "Validation evidence") -> str:
    out = [f"# {title}", ""]
    out.append(
        f"Generated {matrix['generated_at']}. {matrix['n_passed']}/{matrix['n_tasks']} "
        "task packages pass every check."
    )
    out += [
        "",
        "| Task | nop | oracle | oracle x3 | mutation killed/total | lint | gates | verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for t in matrix["tasks"]:
        repeats = " / ".join(_fmt_reward(x) for x in t["oracle_repeats"]) or "-"
        mut = (
            f"{t['mutation_killed']}/{t['mutation_total']} ({t['mutation_score']:.0%})"
            if t["mutation_total"] else "-"
        )
        gates = t["gates"]
        n_ok = sum(1 for v in gates.values() if v)
        gate_cell = f"{n_ok}/{len(gates)}" + ("" if n_ok == len(gates) else
                                              " (failed: " + ", ".join(k for k, v in gates.items() if not v) + ")")
        lint = {True: "ok", False: "FAIL", None: "-"}[t["lint_ok"]]
        out.append(
            f"| `{t['task_id']}` | {_fmt_reward(t['nop_reward'])} | {_fmt_reward(t['oracle_reward'])} "
            f"| {repeats} | {mut} | {lint} | {gate_cell} | **{'PASS' if t['passed'] else 'FAIL'}** |"
        )
    out += [
        "",
        "Columns: **nop** = `harbor run -a nop -k 1` (must be 0.0); **oracle** = `harbor run -a oracle` "
        "(must be 1.0); **oracle x3** = three oracle attempts (`-k 3`, flakiness check); **mutation** = "
        "broken variants of the reference patch whose reward is < 1.0 under the task's own tests; "
        "**lint** = `harbor lint --select ALL` (the `shared-verifier` rule is accepted by design: the "
        "verifier must see the repo the agent edited); **gates** = structural + offline checks listed below.",
        "",
        "## Per-task detail",
    ]
    for t in matrix["tasks"]:
        out += ["", f"### `{t['task_id']}`", ""]
        for k, v in t["gates"].items():
            out.append(f"- {'[x]' if v else '[ ]'} `{k}`")
        if t.get("mutation_by_operator"):
            ops = ", ".join(f"{op} {v['killed']}/{v['total']}" for op, v in sorted(t["mutation_by_operator"].items()))
            out.append(f"- mutation by operator: {ops}")
        if t.get("timings_sec"):
            out.append("- timings (s): " + ", ".join(f"{k} {v}" for k, v in t["timings_sec"].items()))
        for note in t["notes"]:
            out.append(f"- note: {note}")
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
) -> tuple[Path, Path]:
    """Write ``validation_matrix.json`` and ``VALIDATION.md`` (optionally
    prefixed with ``stem``, e.g. ``smoke_``). Returns both paths."""
    evidence_dir = Path(evidence_dir)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    matrix = build_matrix(list(results))
    json_path = evidence_dir / f"{stem}validation_matrix.json"
    md_path = evidence_dir / f"{stem}VALIDATION.md"
    with open(json_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(matrix, fh, indent=2)
        fh.write("\n")
    with open(md_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_markdown(matrix, title))
    return json_path, md_path


def load_results(paths: Iterable[Path]) -> list[ValidationResult]:
    """Load ``validation_result.json`` files written by ``validate_task``."""
    out = []
    for p in paths:
        raw = json.loads(Path(p).read_text(encoding="utf-8"))
        out.append(ValidationResult(**raw))
    return out


def main(argv: list[str] | None = None) -> int:
    """``python -m taskfoundry.validation.report <work_dir|validation_result.json>... --out evidence``"""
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
