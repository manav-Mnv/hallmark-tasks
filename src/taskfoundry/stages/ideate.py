"""Stage 1 - ideate: candidates -> gates -> selection.

Two ways to get candidates, sharing the same gates:

* **open-ended** (any repo): the model proposes ``count x candidates_per_task``
  ideas across the taxonomy, optionally inspired by a research catalogue; a
  second round with rejection feedback runs if too few survive. Survivors are
  ordered by greedy max-min diversity.
* **catalogue-seeded** (``--seed F1 F2 ...``): the named entries of the research
  catalogue are turned into precise :class:`FeatureIdea` s by one model call and
  kept in the given order. Same inputs -> same prompt -> same (cached) answer,
  so a curated selection is reproduced exactly, including under ``replay``.

Gates (see ``novelty.py``): shape (feature-shaped, real modules), avoid
(crowded / declined themes, areas under rewrite), novelty (names absent at
base and upstream, no upstream PR).

Outputs under ``runs/<id>/ideas/``: ``candidates.json``, ``rejected.json``
(with reasons) and ``ideas.json`` (ordered; the first ``count`` are selected,
the rest are reserves used if an implementation fails).
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict
from typing import Any

from taskfoundry.llm.parsing import ParseError, extract_json
from taskfoundry.models import FeatureIdea
from taskfoundry.stages import diversity, ingest, taxonomy
from taskfoundry.stages.catalogue import load_catalogue, select
from taskfoundry.stages.common import Context, read_json, stage, write_json
from taskfoundry.stages.gitops import upstream_ref
from taskfoundry.stages.novelty import (
    NoveltyChecker,
    avoid_problems,
    avoid_prompt_section,
    new_names,
    shape_problems,
)

log = logging.getLogger("taskfoundry")

MAX_ROUNDS = 2
CATALOGUE_CHARS = 40_000


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "idea"


def to_idea(raw: dict[str, Any]) -> FeatureIdea:
    """Build a FeatureIdea from one model-proposed JSON object (lenient about types)."""
    def str_list(value: Any) -> list[str]:
        if isinstance(value, str):
            return [value]
        return [str(v) for v in value or []]

    scores: dict[str, float] = {}
    for key in ("value", "testability"):
        try:
            scores[key] = float(raw.get(key, 3))
        except (TypeError, ValueError):
            scores[key] = 3.0
    idea = FeatureIdea(
        idea_id=slugify(str(raw.get("idea_id") or raw.get("title") or "")),
        title=str(raw.get("title", "")).strip(),
        category=str(raw.get("category", "")).strip(),
        user_story=str(raw.get("user_story", "")).strip(),
        behaviour=str_list(raw.get("behaviour")),
        touched_modules=[m.replace("\\", "/").removeprefix("./")
                         for m in str_list(raw.get("touched_modules"))],
        public_api=str_list(raw.get("public_api")),
        scores=scores,
    )
    if raw.get("catalogue_id"):
        idea.novelty_evidence = f"catalogue {raw['catalogue_id']}"
    return idea


def parse_ideas(text: str) -> list[FeatureIdea]:
    data = extract_json(text)
    if isinstance(data, dict):
        data = data.get("ideas") or data.get("candidates") or [data]
    if not isinstance(data, list):
        raise ParseError("expected a JSON array of ideas")
    return [to_idea(item) for item in data if isinstance(item, dict)]


def catalogue_section(ctx: Context) -> str:
    path = ctx.config.root_path / ctx.config.catalogue
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")[:CATALOGUE_CHARS]
    return ("\n# Research catalogue (seed material)\n\nA teammate surveyed the project's issue "
            "tracker, open PRs and competing work for feature gaps. You may adopt or adapt its "
            "candidates; respect everything it marks as rejected, crowded or risky; every idea "
            "must still be checked against the repository map.\n\n" + text + "\n")


def feedback_section(rejected: list[dict[str, Any]], kept: list[FeatureIdea]) -> str:
    if not rejected:
        return ""
    lines = ["", "# Feedback from a previous round", "",
             "These proposals were rejected; do not repeat them or their mistakes:"]
    lines += [f"- {r['idea']['title']} — {'; '.join(r['reasons'])}" for r in rejected[-20:]]
    if kept:
        lines += ["", "Already accepted (propose different ones):"]
        lines += [f"- [{i.category}] {i.title}" for i in kept]
    return "\n".join(lines) + "\n"


class Gates:
    """Shape -> avoid -> novelty, recording every rejection with its reasons."""

    def __init__(self, ctx: Context, checker: NoveltyChecker) -> None:
        self.ctx = ctx
        self.checker = checker
        self.axes = {a.id for a in taxonomy.AXES}
        self.rejected: list[dict[str, Any]] = []

    def passes(self, idea: FeatureIdea) -> bool:
        clone = self.ctx.state["clone"]
        problems = (shape_problems(idea, self.ctx.profile, clone, self.axes)
                    + avoid_problems(idea, self.ctx.profile))
        if not problems:
            evidence = idea.novelty_evidence
            problems = self.checker.check(idea)
            idea.novelty_evidence = "; ".join(filter(None, [evidence, idea.novelty_evidence]))
        if problems:
            self.rejected.append({"idea": asdict(idea), "reasons": problems})
            log.info("  reject %-40s %s", idea.idea_id, "; ".join(problems))
        return not problems


def open_ended(ctx: Context, gates: Gates, repo_map_md: str) -> tuple[list[FeatureIdea], list[FeatureIdea]]:
    cfg = ctx.config
    candidates: list[FeatureIdea] = []
    survivors: list[FeatureIdea] = []
    wanted = cfg.count * cfg.candidates_per_task
    for round_no in range(MAX_ROUNDS):
        response = ctx.llm.ask(
            "ideate", stage="ideate",
            repo_name=ctx.profile.name, base_ref=ctx.profile.base_ref,
            repo_map=repo_map_md, taxonomy=taxonomy.describe(),
            catalogue=catalogue_section(ctx), avoid=avoid_prompt_section(ctx.profile),
            n_candidates=wanted if round_no == 0 else max(cfg.count * 2, wanted - len(survivors)),
            min_axes=min(len(gates.axes), max(cfg.count, 5)),
            feedback=feedback_section(gates.rejected, survivors),
        )
        seen_ids = {i.idea_id for i in candidates}
        seen_names = {n for i in candidates for n in new_names(i)}
        for idea in parse_ideas(response.text):
            if idea.idea_id in seen_ids or seen_names & set(new_names(idea)):
                continue  # repeated from an earlier round
            seen_ids.add(idea.idea_id)
            seen_names.update(new_names(idea))
            candidates.append(idea)
            if gates.passes(idea):
                survivors.append(idea)
        if len(survivors) >= cfg.count * 2:
            break
    return candidates, diversity.greedy_order(survivors)


def seeded(ctx: Context, gates: Gates, repo_map_md: str) -> tuple[list[FeatureIdea], list[FeatureIdea]]:
    entries = select(load_catalogue(ctx.config.root_path / ctx.config.catalogue), ctx.config.seeds)
    response = ctx.llm.ask(
        "ideate_seed", stage="ideate",
        repo_name=ctx.profile.name, base_ref=ctx.profile.base_ref,
        repo_map=repo_map_md, taxonomy=taxonomy.describe(),
        entries="\n".join(e.as_markdown() for e in entries),
    )
    candidates = parse_ideas(response.text)
    by_seed = {i.novelty_evidence.removeprefix("catalogue "): i for i in candidates}
    ordered = [by_seed.get(e.id) for e in entries]
    if any(i is None for i in ordered):  # model ignored catalogue_id: fall back to order
        ordered = candidates[: len(entries)]
    survivors = [i for i in ordered if i is not None and gates.passes(i)]
    # keep the curated order; diversity scores are still computed for the record
    scored = {i.idea_id: i for i in diversity.greedy_order(list(survivors))}
    return candidates, [scored[i.idea_id] for i in survivors]


def run(ctx: Context) -> list[FeatureIdea]:
    cfg = ctx.config
    repo_map = ingest.load(ctx)
    clone = ctx.state["clone"]
    out = ctx.run_dir / "ideas"
    mode = "seeded" if cfg.seeds else "open-ended"
    with stage(ctx, "ideate", count=cfg.count, mode=mode):
        checker = NoveltyChecker(ctx.profile, clone, upstream_ref(clone, ctx.profile),
                                 out / "novelty_cache.json", use_gh=cfg.use_gh)
        gates = Gates(ctx, checker)
        build = seeded if cfg.seeds else open_ended
        candidates, ordered = build(ctx, gates, repo_map.to_markdown())
        selected = ordered[: cfg.count]
        summary = diversity.set_diversity(selected)
        write_json(out / "candidates.json", [asdict(i) for i in candidates])
        write_json(out / "rejected.json", gates.rejected)
        write_json(out / "ideas.json", {
            "mode": mode, "seeds": cfg.seeds, "selected": [i.idea_id for i in selected],
            "diversity": summary, "ideas": [asdict(i) for i in ordered],
        })
        ctx.runlog({"event": "ideas", "mode": mode, "candidates": len(candidates),
                    "rejected": len(gates.rejected), "survivors": len(ordered), **summary})
        if len(selected) < cfg.count:
            log.warning("only %d ideas survived the gates (wanted %d)", len(selected), cfg.count)
        return ordered


def load(ctx: Context) -> list[FeatureIdea]:
    """Ideas in order (selected first, then reserves); runs ideation if needed."""
    path = ctx.run_dir / "ideas" / "ideas.json"
    if not path.is_file():
        return run(ctx)
    return [FeatureIdea(**raw) for raw in read_json(path)["ideas"]]
