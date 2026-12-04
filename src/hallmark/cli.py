"""``hallmark`` command line.

    hallmark run       --repo click --count 5 --backend claude-code
    hallmark ideate    --repo click --count 5 --run-id click-demo
    hallmark ideate    --repo click --seed F1 F2 F3 F4 F6   # curated catalogue entries
    hallmark implement --run-id click-demo [--only idea-a idea-b] [--runner local]
    hallmark specify   --run-id click-demo
    hallmark package   --run-id click-demo --out tasks/
    hallmark validate  --run-id click-demo --out tasks/
    hallmark report    --run-id click-demo --out tasks/
    hallmark harden    --run-id click-demo [--only TASK_ID ...]   # then re-package + re-validate

``run`` does ideate -> implement -> specify -> package -> validate -> harden ->
package -> validate -> report; ``--no-harden`` skips the hardening pass.

Every stage reads/writes ``runs/<run_id>/`` so it can be re-run or resumed.
Re-using ``--run-id`` reloads that run's settings; flags given explicitly
override them (e.g. ``--backend replay`` to re-run with no model access).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

from hallmark.config import STAGES, RunConfig, load_profile, new_run_id
from hallmark.llm import BACKENDS
from hallmark.models import ValidationResult, dump, load_draft
from hallmark.stages import harden, ideate, implement, ingest, specify
from hallmark.stages.common import Context, stage, write_json

log = logging.getLogger("hallmark")

COMMANDS = ("ingest", "ideate", "implement", "specify", "package", "validate", "harden",
            "report", "run")
#: model for the harden stage when no --stage-model harden=... is given, per backend
HARDEN_MODELS = {"claude-code": "opus", "anthropic": "claude-opus-5-5"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hallmark", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=COMMANDS)
    p.add_argument("--repo", help="repo profile name (repos/<name>.toml)")
    p.add_argument("--run-id", help="run directory name under runs/ (default: new)")
    p.add_argument("--count", type=int, help="number of tasks to produce (default 5)")
    p.add_argument("--backend", choices=BACKENDS, help="model backend (default claude-code)")
    p.add_argument("--model", help="default model for every stage")
    p.add_argument("--stage-model", action="append", default=[], metavar="STAGE=MODEL",
                   help=f"per-stage model override; stages: {', '.join(STAGES)}")
    p.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    p.add_argument("--max-repair-rounds", type=int)
    p.add_argument("--runner", choices=("auto", "docker", "local"), default="auto",
                   help="test runner for the implement loop")
    p.add_argument("--seed", nargs="+", metavar="ENTRY_ID",
                   help="build exactly these research-catalogue entries, in order (e.g. F1 F2)")
    p.add_argument("--only", nargs="+", metavar="IDEA_ID", help="restrict to these ideas")
    p.add_argument("--no-gh", action="store_true", help="skip GitHub issue/PR novelty search")
    p.add_argument("--no-mutation", action="store_true", help="validate without mutation check")
    p.add_argument("--no-tamper", action="store_true", help="validate without the tamper probes")
    p.add_argument("--harden", action=argparse.BooleanOptionalAction, default=True,
                   help="run: add tests that kill surviving mutants, then re-package and "
                        "re-validate (default on)")
    p.add_argument("--out", help="task package output directory (default tasks/)")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def make_config(args: argparse.Namespace) -> RunConfig:
    explicit: dict[str, Any] = {
        "backend": args.backend, "model": args.model, "effort": args.effort,
        "count": args.count, "max_repair_rounds": args.max_repair_rounds, "out_dir": args.out,
        "seeds": args.seed,
    }
    stage_models = {}
    for item in args.stage_model:
        stage_name, _, model = item.partition("=")
        if stage_name not in STAGES or not model:
            raise SystemExit(f"--stage-model expects STAGE=MODEL with STAGE in {STAGES}")
        stage_models[stage_name] = model

    if args.run_id:
        probe = RunConfig(repo=args.repo or "", run_id=args.run_id)
        if (probe.run_dir / "run_config.json").is_file():
            config = RunConfig.load(probe.run_dir)
            # The saved root is the machine that made the run; a clone elsewhere
            # (a judge re-running it) must read and write its own checkout.
            config.root = probe.root
            for key, value in explicit.items():
                if value is not None:
                    setattr(config, key, value)
            config.stage_models.update(stage_models)
            if args.no_gh:
                config.use_gh = False
            return config
    if not args.repo:
        raise SystemExit("--repo is required for a new run")
    config = RunConfig(repo=args.repo, run_id=args.run_id or new_run_id(args.repo),
                       stage_models=stage_models, use_gh=not args.no_gh,
                       **{k: v for k, v in explicit.items() if v is not None})
    return config


# --------------------------------------------------------------------------- Sentinel hand-off
def _selected(ctx: Context, only: list[str] | None) -> list[Path]:
    paths = sorted(ctx.config.drafts_dir.glob("*.json"))
    return [p for p in paths if not only or p.stem in only]


def _shown(path: Path, root: Path) -> str:
    """Path for log lines: repo-relative when inside the checkout."""
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return str(path)


def package(ctx: Context, only: list[str] | None = None) -> list[Path]:
    from hallmark.packaging import write_task  # Sentinel's module, imported lazily

    out = ctx.config.root_path / ctx.config.out_dir
    written = []
    with stage(ctx, "package"):
        for path in _selected(ctx, only):
            task_dir = write_task(load_draft(path), ctx.profile, out)
            log.info("  packaged %s", _shown(task_dir, ctx.config.root_path))
            written.append(task_dir)
    return written


def validate(ctx: Context, mutation: bool, only: list[str] | None = None,
             tamper: bool = True) -> list[ValidationResult]:
    from hallmark.validation import (
        validate_task,  # Sentinel's module, imported lazily
    )

    out = ctx.config.root_path / ctx.config.out_dir
    results = []
    with stage(ctx, "validate"):
        for path in _selected(ctx, only):
            task_dir = out / path.stem
            result = validate_task(task_dir, ctx.profile, ctx.config.work_dir / "validate",
                                   mutation=mutation, tamper=tamper)
            from hallmark.validation.report import relativize
            result.log_paths = relativize(result.log_paths, ctx.config.root_path)
            result.notes = relativize(result.notes, ctx.config.root_path)
            dump(result, ctx.run_dir / "validation" / f"{path.stem}.json")
            log.info("  %s nop=%s oracle=%s passed=%s", result.task_id, result.nop_reward,
                     result.oracle_reward, result.passed)
            ctx.runlog({"event": "validation", "task_id": result.task_id,
                        "passed": result.passed, "nop": result.nop_reward,
                        "oracle": result.oracle_reward})
            results.append(result)
    return results


def llm_usage(run_log: Path) -> dict:
    """Model usage over the whole run, summed from every ``llm_call`` in the run log.

    Each command invocation (ideate, implement, harden, ...) appends to the same
    log, so this stays correct however the run was split into commands. Cache
    hits carry the recorded call's tokens and cost but spent nothing, so they
    are counted separately and excluded from the totals.
    """
    totals = {"calls": 0, "cached_calls": 0, "input_tokens": 0, "output_tokens": 0,
              "cost_usd": 0.0, "by_stage": {}}
    if not run_log.is_file():
        return totals
    for line in run_log.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("event") != "llm_call":
            continue
        if event.get("cached"):
            totals["cached_calls"] += 1
            continue
        stage = totals["by_stage"].setdefault(event.get("stage", "?"),
                                              {"calls": 0, "cost_usd": 0.0})
        totals["calls"] += 1
        stage["calls"] += 1
        totals["input_tokens"] += int(event.get("input_tokens") or 0)
        totals["output_tokens"] += int(event.get("output_tokens") or 0)
        cost = float(event.get("cost_usd") or 0.0)
        totals["cost_usd"] += cost
        stage["cost_usd"] += cost
    totals["cost_usd"] = round(totals["cost_usd"], 4)
    for stage in totals["by_stage"].values():
        stage["cost_usd"] = round(stage["cost_usd"], 4)
    return totals


def report(ctx: Context) -> None:
    from hallmark.validation.report import (  # Sentinel's module
        load_results,
        write_report,
    )

    write_json(ctx.run_dir / "generation_summary.json", {
        "run_id": ctx.config.run_id, "llm": llm_usage(ctx.run_dir / "run_log.jsonl"),
        "drafts": sorted(p.stem for p in ctx.config.drafts_dir.glob("*.json")),
    })
    results = load_results(sorted((ctx.run_dir / "validation").glob("*.json")))
    json_path, md_path = write_report(results, ctx.config.root_path / "evidence",
                                      root=ctx.config.root_path)
    log.info("  wrote %s and %s", _shown(json_path, ctx.config.root_path),
             _shown(md_path, ctx.config.root_path))


def load_validation(path: Path) -> ValidationResult:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return ValidationResult(**{k: v for k, v in raw.items()
                               if k in ValidationResult.__dataclass_fields__})


# --------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = make_config(args)
    if (args.command == "harden" or (args.command == "run" and args.harden))             and "harden" not in config.stage_models and config.backend in HARDEN_MODELS:
        # persisted, so a replay of this run asks for the same model (same cache keys)
        config.stage_models["harden"] = HARDEN_MODELS[config.backend]
    config.save()
    ctx = Context.create(config, load_profile(config.repo, config.root_path))
    log.info("run %s  repo=%s@%s  backend=%s  model=%s", config.run_id, ctx.profile.name,
             ctx.profile.base_ref, config.backend, config.model or "default")
    command = args.command
    exit_code = 0
    try:
        if command == "ingest":
            ingest.run(ctx)
        if command in ("ideate", "run"):
            ideate.run(ctx)
            ideas_file = ctx.run_dir / "ideas" / "ideas.json"
            if command == "run" and not (ideas_file.exists() and
                                         json.loads(ideas_file.read_text("utf-8")).get("ideas")):
                log.error("no ideas survived the gates; stopping")
                return 3
        if command in ("implement", "run"):
            implement.run(ctx, runner_kind=args.runner, only=args.only)
        if command in ("specify", "run"):
            specify.run(ctx, only=args.only)
            if command == "run" and not any(ctx.config.drafts_dir.glob("*.json")):
                log.error("no task drafts were produced; stopping")
                return 3
        if command in ("package", "run"):
            package(ctx, only=args.only)
        if command in ("validate", "run"):
            results = validate(ctx, mutation=not args.no_mutation, only=args.only,
                               tamper=not args.no_tamper)
            failed = [r.task_id for r in results if not r.passed]
            if failed and not (command == "run" and args.harden):
                log.error("validation failed for: %s", ", ".join(failed))
                exit_code = 1
        if command == "harden" or (command == "run" and args.harden):
            changed = harden.run(ctx, only=args.only)
            log.info("hardened drafts changed: %s", ", ".join(changed) or "none")
            if changed:
                package(ctx, only=changed)
                validate(ctx, mutation=True, only=changed, tamper=not args.no_tamper)
            results = [load_validation(p) for p in sorted((ctx.run_dir / "validation").glob("*.json"))
                       if not args.only or p.stem in args.only]
            failed = [r.task_id for r in results if not r.passed]
            if failed:
                log.error("validation failed for: %s", ", ".join(failed))
                exit_code = 1
        if command in ("report", "run", "harden"):
            report(ctx)
    except ImportError as exc:
        log.error("%s needs a module that is not available yet: %s", command, exc)
        return 2
    finally:
        totals = ctx.runlog.totals
        log.info("llm totals: %d calls (%d cached), %d in / %d out tokens, $%.4f",
                 totals["calls"], totals["cached_calls"], totals["input_tokens"],
                 totals["output_tokens"], totals["cost_usd"])
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
