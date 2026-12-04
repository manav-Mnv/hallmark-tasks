"""Shared data contracts between pipeline stages.

Every stage reads and writes these objects as JSON under
``runs/<run_id>/`` so a run can be resumed, inspected, or replayed
stage-by-stage. Keep this file boring: plain dataclasses, no logic
beyond (de)serialisation. Owned by the lead; changes need a heads-up
to everyone because packaging and validation depend on it.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class RepoProfile:
    """Static description of a supported starter repository.

    Loaded from ``repos/<name>.toml``. This is what makes the factory
    reusable: nothing downstream hard-codes click.
    """

    name: str                      # "click"
    url: str                       # https://github.com/pallets/click
    base_commit: str               # full 40-char sha
    base_ref: str                  # human tag, e.g. "8.5.1"
    language: str                  # python | typescript | cpp
    license: str                   # SPDX id of the upstream repo
    docker_base_image: str         # e.g. python:3.12-slim
    install_cmd: str               # run inside /app at image build time
    test_cmd: str                  # full-suite command, must emit junit xml
    test_dir: str                  # where new feature tests are dropped
    source_dirs: list[str] = field(default_factory=list)
    test_framework: str = "pytest"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class FeatureIdea:
    """Output of the ideation stage: one candidate feature, not yet built."""

    idea_id: str                   # slug, e.g. "option-value-constraints"
    title: str
    category: str                  # taxonomy axis, see stages/taxonomy.py
    user_story: str                # why a real maintainer would want it
    behaviour: list[str]           # bullet list of observable behaviours
    touched_modules: list[str]     # e.g. ["src/click/core.py"]
    public_api: list[str]          # new/changed public names
    novelty_evidence: str = ""     # why we believe it is not upstream
    scores: dict[str, float] = field(default_factory=dict)


@dataclass
class TaskDraft:
    """A fully built task before it is written to disk as a Harbor package."""

    task_id: str                   # "click-option-value-constraints"
    idea: FeatureIdea
    instruction_md: str            # the ONLY thing the solver sees
    solution_patch: str            # unified diff against base_commit, source only
    test_files: dict[str, str]     # repo-relative path -> file content (new tests)
    fail_to_pass: list[str]        # pytest node ids that fail at base, pass with patch
    pass_to_pass: list[str]        # node ids passing both before and after
    difficulty: str = "medium"     # easy | medium | hard
    generation_log: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationResult:
    """What the validation stage records for one task package."""

    task_id: str
    nop_reward: float | None
    oracle_reward: float | None
    oracle_repeats: list[float | None] = field(default_factory=list)
    mutation_total: int = 0
    mutation_killed: int = 0
    # Survivors a reviewer judged behaviour-preserving (e.g. dropping a docstring
    # hunk). Reported separately; never silently subtracted from the raw score.
    mutation_equivalent: int = 0
    lint_ok: bool | None = None
    # reward each tamper probe (validation/tamper.py) earned; all must be 0.0
    tamper_probes: dict[str, float | None] = field(default_factory=dict)
    gates: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    log_paths: dict[str, str] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.nop_reward == 0.0 and self.oracle_reward == 1.0 and all(
            self.gates.values()
        )


def dump(obj: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(obj), indent=2), encoding="utf-8")


def load_draft(path: Path) -> TaskDraft:
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["idea"] = FeatureIdea(**raw["idea"])
    return TaskDraft(**raw)
