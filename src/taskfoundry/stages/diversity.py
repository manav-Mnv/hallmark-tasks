"""Diversity selection: choose ideas that are as different from each other as possible.

Distance between two ideas mixes three signals:

* taxonomy axis (same axis 0, same family 0.5, otherwise 1),
* touched modules (1 - Jaccard of module sets),
* behaviour text (1 - Jaccard of content-word sets of title + behaviours).

Selection is greedy max-min: seed with the best-rated idea, then repeatedly
add the idea whose *nearest* already-selected idea is farthest away. The
full greedy order is kept, so the ideas after the first N are reserves
in the order that best preserves variety.
"""

from __future__ import annotations

import re

from taskfoundry.models import FeatureIdea
from taskfoundry.stages.taxonomy import axis_distance

WEIGHTS = {"axis": 0.5, "modules": 0.2, "text": 0.3}

_STOP = frozenset(
    "a an and are as be by can for from if in into is it its of on or that the then this "
    "to when where which while with without should must will new value values option "
    "options command user users".split()
)


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9_]+", text.lower()) if w not in _STOP}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def idea_tokens(idea: FeatureIdea) -> set[str]:
    return tokens(" ".join([idea.title, *idea.behaviour]))


def distance(a: FeatureIdea, b: FeatureIdea) -> float:
    return (
        WEIGHTS["axis"] * axis_distance(a.category, b.category)
        + WEIGHTS["modules"] * (1 - jaccard(set(a.touched_modules), set(b.touched_modules)))
        + WEIGHTS["text"] * (1 - jaccard(idea_tokens(a), idea_tokens(b)))
    )


def quality(idea: FeatureIdea) -> float:
    """Model's own value/testability ratings (1-5 each), normalised to 0..1."""
    value = idea.scores.get("value", 3.0)
    testability = idea.scores.get("testability", 3.0)
    return (value + testability - 2) / 8


def greedy_order(ideas: list[FeatureIdea]) -> list[FeatureIdea]:
    """All ideas in max-min diversity order; scores are written onto each idea."""
    remaining = sorted(ideas, key=lambda i: (-quality(i), i.idea_id))
    if not remaining:
        return []
    first = remaining.pop(0)
    first.scores.update(quality=round(quality(first), 3), min_distance=1.0, rank=0)
    ordered = [first]
    while remaining:
        def key(idea: FeatureIdea) -> tuple[float, float, str]:
            nearest = min(distance(idea, chosen) for chosen in ordered)
            # small quality bonus breaks near-ties without overriding diversity
            return (nearest + 0.05 * quality(idea), quality(idea), idea.idea_id)

        best = max(remaining, key=key)
        remaining.remove(best)
        best.scores.update(
            quality=round(quality(best), 3),
            min_distance=round(min(distance(best, c) for c in ordered), 3),
            rank=len(ordered),
        )
        ordered.append(best)
    return ordered


def set_diversity(ideas: list[FeatureIdea]) -> dict[str, float]:
    """Summary numbers for a selected set (reported in the run log)."""
    pairs = [distance(a, b) for i, a in enumerate(ideas) for b in ideas[i + 1:]]
    return {
        "ideas": len(ideas),
        "distinct_axes": len({i.category for i in ideas}),
        "min_pairwise_distance": round(min(pairs), 3) if pairs else 0.0,
        "mean_pairwise_distance": round(sum(pairs) / len(pairs), 3) if pairs else 0.0,
    }
