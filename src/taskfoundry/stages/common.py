"""Shared plumbing for stages: run log, stage timing, JSON I/O, log normalisation."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from taskfoundry.config import RunConfig
from taskfoundry.llm import LLMClient, make_backend
from taskfoundry.models import RepoProfile

log = logging.getLogger("taskfoundry")


class RunLog:
    """Append-only ``run_log.jsonl`` plus running token/cost totals."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.totals = {"calls": 0, "cached_calls": 0, "input_tokens": 0,
                       "output_tokens": 0, "cost_usd": 0.0}

    def __call__(self, event: dict[str, Any]) -> None:
        event = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
        if event.get("event") == "llm_call":
            self.totals["calls"] += 1
            self.totals["cached_calls"] += int(bool(event.get("cached")))
            if not event.get("cached"):
                self.totals["input_tokens"] += event.get("input_tokens") or 0
                self.totals["output_tokens"] += event.get("output_tokens") or 0
                self.totals["cost_usd"] += event.get("cost_usd") or 0.0
            log.info("  llm %-9s %-14s %s in=%s out=%s $%s%s", event["stage"], event["template"],
                     event["model"], event["input_tokens"], event["output_tokens"],
                     _money(event.get("cost_usd")), " (cached)" if event["cached"] else "")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def _money(value: float | None) -> str:
    return "?" if value is None else f"{value:.4f}"


@dataclass
class Context:
    """Everything a stage needs; built once per CLI invocation."""

    config: RunConfig
    profile: RepoProfile
    llm: LLMClient
    runlog: RunLog
    state: dict[str, Any] = field(default_factory=dict)

    @property
    def run_dir(self) -> Path:
        return self.config.run_dir

    @classmethod
    def create(cls, config: RunConfig, profile: RepoProfile, llm: LLMClient | None = None
               ) -> "Context":
        runlog = RunLog(config.run_dir / "run_log.jsonl")
        if llm is None:
            backend = make_backend(config.backend, config.llm_cache_dir)
            llm = LLMClient(backend, models=config.model_for, effort=config.effort, log=runlog)
        else:
            llm.log = runlog
        return cls(config=config, profile=profile, llm=llm, runlog=runlog)


@contextmanager
def stage(ctx: Context, name: str, **fields: Any) -> Iterator[None]:
    """Time a stage and record start/end (or failure) in the run log."""
    log.info("== %s %s", name, " ".join(f"{k}={v}" for k, v in fields.items()))
    ctx.runlog({"event": "stage_start", "stage": name, **fields})
    start = time.monotonic()
    try:
        yield
    except BaseException as exc:
        ctx.runlog({"event": "stage_failed", "stage": name, "error": repr(exc),
                    "duration_s": round(time.monotonic() - start, 2), **fields})
        raise
    duration = round(time.monotonic() - start, 2)
    ctx.runlog({"event": "stage_end", "stage": name, "duration_s": duration,
                "llm_totals": dict(ctx.runlog.totals), **fields})
    log.info("== %s done in %.1fs (llm calls=%d, $%.4f)", name, duration,
             ctx.runlog.totals["calls"], ctx.runlog.totals["cost_usd"])


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


_TIMING = re.compile(r"\b\d+(\.\d+)?\s?(s|ms|sec|seconds)\b")
_ADDR = re.compile(r"0x[0-9a-fA-F]{6,}")


def normalise_log(text: str, roots: list[Path], limit: int = 6000) -> str:
    """Make tool output deterministic and prompt-sized.

    Absolute paths, durations and object addresses vary between machines;
    stripping them keeps prompts byte-identical so replay hits the cache.
    """
    for root in roots:
        for form in {str(root), root.as_posix(), str(root).replace("\\", "\\\\")}:
            text = text.replace(form, "<repo>")
    text = _TIMING.sub("<t>", _ADDR.sub("0x…", text))
    if len(text) > limit:
        head, tail = text[: limit // 3], text[-(2 * limit) // 3:]
        text = f"{head}\n... [{len(text) - limit} chars elided] ...\n{tail}"
    return text
