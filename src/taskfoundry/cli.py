"""``taskfoundry`` command line.

    taskfoundry run       --repo click --count 5 --backend claude-code
    taskfoundry ideate    --repo click --count 5 --run-id click-demo
    taskfoundry ideate    --repo click --seed F1 F2 F3 F4 F6   # curated catalogue entries
    taskfoundry implement --run-id click-demo [--only idea-a idea-b] [--runner local]
    taskfoundry specify   --run-id click-demo
    taskfoundry package   --run-id click-demo --out tasks/
    taskfoundry validate  --run-id click-demo --out tasks/
    taskfoundry report    --run-id click-demo --out tasks/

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

from taskfoundry.config import STAGES, RunConfig, load_profile, new_run_id
from taskfoundry.llm import BACKENDS
from taskfoundry.models import ValidationResult, dump, load_draft
from taskfoundry.stages import ideate, implement, ingest, specify
from taskfoundry.stages.common import Context, stage, write_json

log = logging.getLogger("taskfoundry")

COMMANDS = ("ingest", "ideate", "implement", "specify", "package", "validate", "report", "run")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="taskfoundry", description=__doc__,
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
def package(ctx: Context) -> list[Path]:
    from taskfoundry.packaging import write_task  # Sentinel's module, imported lazily

    out = ctx.config.root_path / ctx.config.out_dir
    written = []
    with stage(ctx, "package"):
        for path in sorted(ctx.config.drafts_dir.glob("*.json")):
            task_dir = write_task(load_draft(path), ctx.profile, out)
            log.info("  packaged %s", task_dir)
            written.append(task_dir)
    return written


def validate(ctx: Context, mutation: bool) -> list[ValidationResult]:
    from taskfoundry.validation import (
        validate_task,  # Sentinel's module, imported lazily
    )

    out = ctx.config.root_path / ctx.config.out_dir
    results = []
    with stage(ctx, "validate"):
        for path in sorted(ctx.config.drafts_dir.glob("*.json")):
            task_dir = out / path.stem
            result = validate_task(task_dir, ctx.profile, ctx.config.work_dir / "validate",
                                   mutation=mutation)
            dump(result, ctx.run_dir / "validation" / f"{path.stem}.json")
            log.info("  %s nop=%s oracle=%s passed=%s", result.task_id, result.nop_reward,
                     result.oracle_reward, result.passed)
            ctx.runlog({"event": "validation", "task_id": result.task_id,
                        "passed": result.passed, "nop": result.nop_reward,
                        "oracle": result.oracle_reward})
            results.append(result)
    return results


def report(ctx: Context) -> None:
    from taskfoundry.validation.report import (  # Sentinel's module
        load_results,
        write_report,
    )

    write_json(ctx.run_dir / "generation_summary.json", {
        "run_id": ctx.config.run_id, "llm": ctx.runlog.totals,
        "drafts": sorted(p.stem for p in ctx.config.drafts_dir.glob("*.json")),
    })
    results = load_results(sorted((ctx.run_dir / "validation").glob("*.json")))
    json_path, md_path = write_report(results, ctx.config.root_path / "evidence")
    log.info("  wrote %s and %s", json_path, md_path)


# --------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    config = make_config(args)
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
            package(ctx)
        if command in ("validate", "run"):
            results = validate(ctx, mutation=not args.no_mutation)
            failed = [r.task_id for r in results if not r.passed]
            if failed:
                log.error("validation failed for: %s", ", ".join(failed))
                exit_code = 1
        if command in ("report", "run"):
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
