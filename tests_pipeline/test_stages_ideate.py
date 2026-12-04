"""Ideation: taxonomy, diversity selection, shape and novelty gates, end-to-end stage."""

from __future__ import annotations

import json
from pathlib import Path

from test_stages_support import make_ctx, mini  # noqa: F401  (fixture)

from taskfoundry.llm import FakeBackend
from taskfoundry.models import FeatureIdea
from taskfoundry.stages import catalogue, diversity, ideate, taxonomy
from taskfoundry.stages.common import read_json
from taskfoundry.stages.gitops import ensure_clone, upstream_ref
from taskfoundry.stages.novelty import (
    NoveltyChecker,
    avoid_problems,
    avoid_prompt_section,
    new_names,
    shape_problems,
)


def idea(idea_id: str, category: str, modules: list[str], text: str, value: float = 3,
         api: list[str] | None = None) -> FeatureIdea:
    return FeatureIdea(idea_id=idea_id, title=text, category=category, user_story="story",
                       behaviour=[text, f"{text} again", f"{text} once more"],
                       touched_modules=modules, public_api=api or [f"{idea_id.replace('-', '_')}_api"],
                       scores={"value": value, "testability": 3})


# ---------------------------------------------------------------- taxonomy & diversity
def test_taxonomy_axes_are_distinct():
    assert len(taxonomy.AXES) == 11
    assert len({a.id for a in taxonomy.AXES}) == 11
    assert taxonomy.axis_distance("param-types", "param-types") == 0
    assert taxonomy.axis_distance("param-types", "env-config") == 0.5      # same family
    assert taxonomy.axis_distance("param-types", "shell-completion") == 1


def test_greedy_selection_prefers_variety_over_near_duplicates():
    ideas = [
        idea("range-a", "param-types", ["src/click/types.py"], "integer range step validation", 5),
        idea("range-b", "param-types", ["src/click/types.py"], "integer range step validation strict", 5),
        idea("range-c", "param-types", ["src/click/types.py"], "integer range step validation clamp", 4),
        idea("help-x", "help-rendering", ["src/click/formatting.py"], "sorted help sections", 3),
        idea("complete-y", "shell-completion", ["src/click/shell_completion.py"], "completion for paths", 3),
    ]
    chosen = diversity.greedy_order(ideas)[:3]
    assert {i.category for i in chosen} == {"param-types", "help-rendering", "shell-completion"}
    assert chosen[0].scores["rank"] == 0 and "min_distance" in chosen[1].scores
    summary = diversity.set_diversity(chosen)
    assert summary["distinct_axes"] == 3 and summary["min_pairwise_distance"] > 0.5


def test_distance_is_symmetric_and_zero_for_identical():
    a = idea("a", "param-types", ["m.py"], "alpha beta")
    b = idea("b", "testing-utilities", ["n.py"], "gamma delta")
    assert diversity.distance(a, a) == 0
    assert diversity.distance(a, b) == diversity.distance(b, a) > 0.8


# ---------------------------------------------------------------- gates
def test_shape_gate_rejects_bug_fixes_and_bad_modules(mini):
    profile, _ = mini
    clone = ensure_clone(profile, Path(mini[1]) / ".cache")
    axes = {a.id for a in taxonomy.AXES}
    good = idea("nice", "param-types", ["src/mini/core.py"], "accept a custom salutation")
    assert shape_problems(good, profile, clone, axes) == []

    fix = idea("fixit", "param-types", ["src/mini/core.py"], "Fix crash when name is empty")
    assert any("bug-fix" in p for p in shape_problems(fix, profile, clone, axes))
    outside = idea("out", "param-types", ["docs/index.rst"], "document things")
    assert any("outside source dirs" in p for p in shape_problems(outside, profile, clone, axes))
    ghost = idea("ghost", "nonsense-axis", ["src/mini/nope.py"], "do things")
    problems = shape_problems(ghost, profile, clone, axes)
    assert any("unknown taxonomy axis" in p for p in problems)
    assert any("does not exist" in p for p in problems)


def test_new_names_takes_distinctive_leaves():
    i = idea("x", "param-types", [], "t", api=["mini.Greeter.salute_with(prefix: str) -> str",
                                               "`exclusive_group`", "ok", "Option.max"])
    assert new_names(i) == ["salute_with", "exclusive_group"]


def test_novelty_gate_checks_base_and_upstream(mini):
    profile, root = mini
    clone = ensure_clone(profile, root / ".cache")
    ref = upstream_ref(clone, profile)
    assert ref is not None
    checker = NoveltyChecker(profile, clone, ref, root / "novelty.json", use_gh=False)

    # An existing name is an extension point (a behaviour change), not a rejection.
    exists = idea("dup", "output-termui", ["src/mini/core.py"], "t", api=["greet"])
    assert checker.check(exists) == []
    assert "behaviour change" in exists.novelty_evidence
    assert "extends existing: `greet`" in exists.novelty_evidence
    upstream = idea("up", "output-termui", ["src/mini/core.py"], "t", api=["shout_loudly"])
    assert any("already exists upstream" in p for p in checker.check(upstream))
    novel = idea("new", "output-termui", ["src/mini/core.py"], "t", api=["whisper_softly"])
    assert checker.check(novel) == []
    assert "absent at base" in novel.novelty_evidence

    # decisions are memoised so a replayed run reaches the same verdicts
    cached = json.loads((root / "novelty.json").read_text())
    assert cached["shout_loudly"]["upstream"] is True


# ---------------------------------------------------------------- end to end (fake model)
def test_ideate_stage_end_to_end(mini):
    profile, root = mini
    proposals = [
        {"idea_id": "salutation", "title": "Custom salutation", "category": "param-types",
         "user_story": "Users want other greetings.", "behaviour": ["a", "b", "c"],
         "touched_modules": ["src/mini/core.py"], "public_api": ["greet_with_salutation"],
         "value": 4, "testability": 5},
        {"idea_id": "loud", "title": "Loud mode", "category": "output-termui",
         "user_story": "s", "behaviour": ["a", "b", "c"], "touched_modules": ["src/mini/core.py"],
         "public_api": ["shout_loudly"], "value": 5, "testability": 5},          # upstream
        {"idea_id": "fix-empty", "title": "Fix empty names", "category": "error-reporting",
         "user_story": "s", "behaviour": ["a", "b", "c"], "touched_modules": ["src/mini/core.py"],
         "public_api": ["validate_name"], "value": 3, "testability": 3},        # bug fix
        {"idea_id": "farewell", "title": "Farewell helper", "category": "command-dispatch",
         "user_story": "s", "behaviour": ["say bye", "b", "c"],
         "touched_modules": ["src/mini/core.py"], "public_api": ["farewell_message"],
         "value": 3, "testability": 4},
    ]
    backend = FakeBackend(lambda system, prompt: "```json\n" + json.dumps(proposals) + "\n```")
    ctx = make_ctx(profile, root, backend, count=2, candidates_per_task=2)
    ordered = ideate.run(ctx)

    assert [i.idea_id for i in ordered] == ["salutation", "farewell"]
    saved = read_json(ctx.run_dir / "ideas" / "ideas.json")
    assert saved["selected"] == ["salutation", "farewell"]
    rejected = {r["idea"]["idea_id"]: r["reasons"] for r in read_json(ctx.run_dir / "ideas" / "rejected.json")}
    assert set(rejected) >= {"loud", "fix-empty"}
    # the prompt is grounded in the repo map and the taxonomy
    prompt = backend.calls[0]["prompt"]
    assert "src/mini/core.py" in prompt and "`param-types`" in prompt
    # a second round was requested with feedback because too few ideas survived
    assert len(backend.calls) == 2 and "rejected" in backend.calls[1]["prompt"]
    assert ideate.load(ctx)[0].idea_id == "salutation"


# ---------------------------------------------------------------- catalogue-seeded path
CATALOGUE = """# Feature catalogue

## F1. Custom salutation

**Axis:** types. Behaviours: greet with any salutation.

---

## F2. Option groups in help

Crowded.

---

## F3. Farewell helper

Say goodbye.

## Ranking
ignored
"""


def test_parse_catalogue_entries():
    entries = catalogue.parse_catalogue(CATALOGUE)
    assert list(entries) == ["F1", "F2", "F3"]
    assert entries["F1"].title == "Custom salutation"
    assert "greet with any salutation" in entries["F1"].body and "F2" not in entries["F1"].body
    assert "Ranking" not in entries["F3"].body
    assert [e.id for e in catalogue.select(entries, ["F3", "F1"])] == ["F3", "F1"]


def test_avoid_gate_uses_profile_themes_and_modules(mini):
    profile, _ = mini
    profile.extra = {"avoid_themes": [{"name": "option groups", "pattern": r"option[ _-]?groups?"},
                                      r"did[ _-]?you[ _-]?mean"],
                     "avoid_modules": ["src/mini/parser.py"]}
    grouped = idea("grp", "help-rendering", ["src/mini/parser.py"], "Option groups in help")
    assert avoid_problems(grouped, profile) == [
        "avoided theme: option groups", "touches avoided module src/mini/parser.py"]
    assert avoid_problems(idea("ok", "param-types", ["src/mini/core.py"], "salute"), profile) == []
    assert "option groups" in avoid_prompt_section(profile)


def test_seeded_ideation_keeps_curated_order(mini):
    profile, root = mini
    (root / "research").mkdir()
    (root / "research" / "feature_catalogue.md").write_text(CATALOGUE, encoding="utf-8")
    answer = [  # deliberately out of order: catalogue_id decides
        {"catalogue_id": "F3", "idea_id": "farewell", "title": "Farewell helper",
         "category": "command-dispatch", "user_story": "s", "behaviour": ["a", "b", "c"],
         "touched_modules": ["src/mini/core.py"], "public_api": ["farewell_message"]},
        {"catalogue_id": "F1", "idea_id": "salutation", "title": "Custom salutation",
         "category": "param-types", "user_story": "s", "behaviour": ["a", "b", "c"],
         "touched_modules": ["src/mini/core.py"], "public_api": ["greet_with_salutation"]},
    ]
    backend = FakeBackend([json.dumps(answer)])
    ctx = make_ctx(profile, root, backend, count=2, seeds=["F1", "F3"])
    ordered = ideate.run(ctx)
    assert [i.idea_id for i in ordered] == ["salutation", "farewell"]
    assert ordered[0].novelty_evidence.startswith("catalogue F1; ")
    prompt = backend.calls[0]["prompt"]
    assert "## F1. Custom salutation" in prompt and "## F3. Farewell helper" in prompt
    assert "Option groups" not in prompt                      # unselected entries stay out
    saved = read_json(ctx.run_dir / "ideas" / "ideas.json")
    assert saved["mode"] == "seeded" and saved["selected"] == ["salutation", "farewell"]
