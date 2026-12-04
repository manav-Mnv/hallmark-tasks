"""Run configuration, path layout, and repo-profile loading.

Everything a stage needs to know about *where* things live comes from
here, so stages never build paths by hand.

Layout of one run::

    runs/<run_id>/
      run_config.json        backend, models, counts (replay reads it back)
      run_log.jsonl          one JSON event per stage / LLM call
      llm_cache/<sha>.json   every live LLM response (replay serves these)
      repo_map.json|md       ingest output
      ideas/                 candidates, rejections, final selection
      implement/<idea>.json  per-idea build record (edits, test outcomes)
      drafts/<task>.json     TaskDraft, the hand-off to packaging
      work/                  scratch git worktrees (gitignored)
"""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from hallmark.models import RepoProfile

STAGES = ("ideate", "implement", "repair", "specify", "review", "harden")


def project_root() -> Path:
    """The hallmark checkout: ``$HALLMARK_HOME`` or the nearest parent with ``repos/``."""
    env = os.environ.get("HALLMARK_HOME")
    if env:
        return Path(env).resolve()
    here = Path.cwd().resolve()
    for candidate in (here, *here.parents):
        if (candidate / "repos").is_dir() and (candidate / "pyproject.toml").is_file():
            return candidate
    return Path(__file__).resolve().parents[2]


def load_profile(name_or_path: str, root: Path | None = None) -> RepoProfile:
    """Load ``repos/<name>.toml`` (or an explicit path) into a :class:`RepoProfile`."""
    path = Path(name_or_path)
    if not path.suffix:
        path = (root or project_root()) / "repos" / f"{name_or_path}.toml"
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    known = set(RepoProfile.__dataclass_fields__)
    extra = {k: v for k, v in raw.items() if k not in known}
    data = {k: v for k, v in raw.items() if k in known}
    data["extra"] = {**data.get("extra", {}), **extra}
    profile = RepoProfile(**data)
    if len(profile.base_commit) != 40:
        raise ValueError(f"{path}: base_commit must be a full 40-char sha")
    return profile


def new_run_id(repo: str) -> str:
    return f"{repo}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"


@dataclass
class RunConfig:
    repo: str
    run_id: str
    backend: str = "claude-code"
    model: str | None = None                       # default for every stage
    stage_models: dict[str, str] = field(default_factory=dict)
    effort: str | None = None                      # backend effort hint, if supported
    count: int = 5
    candidates_per_task: int = 3
    max_repair_rounds: int = 4
    max_spec_rounds: int = 2
    min_fail_to_pass: int = 3
    use_gh: bool = True
    seeds: list[str] = field(default_factory=list)   # catalogue entry ids, in order
    catalogue: str = "research/feature_catalogue.md"
    out_dir: str = "tasks"
    root: str = field(default_factory=lambda: str(project_root()))

    # ---- paths -----------------------------------------------------------
    @property
    def root_path(self) -> Path:
        return Path(self.root)

    @property
    def run_dir(self) -> Path:
        return self.root_path / "runs" / self.run_id

    @property
    def cache_dir(self) -> Path:
        """Shared clone cache, reused across runs."""
        return self.root_path / ".cache"

    @property
    def llm_cache_dir(self) -> Path:
        return self.run_dir / "llm_cache"

    @property
    def work_dir(self) -> Path:
        return self.run_dir / "work"

    @property
    def drafts_dir(self) -> Path:
        return self.run_dir / "drafts"

    def model_for(self, stage: str) -> str | None:
        return self.stage_models.get(stage, self.model)

    # ---- persistence -----------------------------------------------------
    def save(self) -> None:
        self.run_dir.mkdir(parents=True, exist_ok=True)
        # The checkout root is machine-specific and is derived again on load,
        # so it is not stored: a cloned run must not point at another machine.
        data = {k: v for k, v in asdict(self).items() if k != "root"}
        (self.run_dir / "run_config.json").write_text(
            json.dumps(data, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, run_dir: Path) -> "RunConfig":
        raw = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8"))
        raw.pop("root", None)  # older runs stored it; <root>/runs/<run_id> says where it is
        fields = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**fields, root=str(Path(run_dir).resolve().parent.parent))
