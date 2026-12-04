"""Patch parsing / application and mutant generation (no Docker)."""

from __future__ import annotations

import pytest

from taskfoundry.validation import mutation
from taskfoundry.validation.mutation import apply_patch, build_patch, generate_mutants, parse_patch

BASE = {
    "pkg/mod.py": "".join(f"line{i} = {i}\n" for i in range(1, 31)),
}

NEW_MOD = (
    BASE["pkg/mod.py"].replace(
        "line5 = 5\n",
        "line5 = 5\n\n\ndef check(x, flag=True):\n    if x >= 10 and flag:\n        raise ValueError(x)\n    return x == 3\n",
    ).replace(
        "line25 = 25\n",
        "line25 = 25\nhelper(1)\n",
    )
)
NEW_FILE = "def added():\n    return False\n"


@pytest.fixture()
def patch():
    return build_patch(BASE | {"pkg/new.py": None}, {"pkg/mod.py": NEW_MOD, "pkg/new.py": NEW_FILE})


def test_roundtrip(patch):
    files = parse_patch(patch)
    assert [f.path for f in files] == ["pkg/mod.py", "pkg/new.py"]
    assert files[1].old_path is None
    assert len(files[0].hunks) == 2
    assert apply_patch(BASE, patch) == {"pkg/mod.py": NEW_MOD, "pkg/new.py": NEW_FILE}


def test_touched_base_paths(patch):
    assert mutation.touched_base_paths(patch) == ["pkg/mod.py"]


def test_operators_present(patch):
    mutants = generate_mutants(patch, BASE | {"pkg/new.py": None}, max_mutants=100)
    ops = {m.operator for m in mutants}
    assert {"drop-hunk", "flip-compare", "swap-bool", "swap-logic", "int-off-by-one",
            "delete-raise", "delete-call"} <= ops
    drops = [m for m in mutants if m.operator == "drop-hunk"]
    assert len(drops) == 3  # 2 hunks in mod.py + the new file
    assert len({m.patch for m in mutants}) == len(mutants)


def test_mutants_apply_and_differ(patch):
    reference = apply_patch(BASE, patch)
    for m in generate_mutants(patch, BASE | {"pkg/new.py": None}, max_mutants=100):
        result = apply_patch(BASE, m.patch)
        merged = {**{k: v for k, v in BASE.items()}, **result}
        ref_merged = {**BASE, **reference}
        assert merged != ref_merged, m.description
        for path, text in result.items():
            if text is not None:
                compile(text, path, "exec")


def test_flip_compare_targets_added_lines_only(patch):
    mutants = generate_mutants(patch, BASE | {"pkg/new.py": None}, max_mutants=100)
    flips = [m for m in mutants if m.operator == "flip-compare"]
    descs = sorted(m.description for m in flips)
    assert any(">= -> <" in d for d in descs)
    assert any("== -> !=" in d for d in descs)
    # base lines (line1 = 1 ...) are never mutated
    ints = [m for m in mutants if m.operator == "int-off-by-one"]
    assert all("line" in m.description for m in ints)
    assert all("= 5 ->" not in m.description for m in ints)


def test_cap_respected(patch):
    assert len(generate_mutants(patch, BASE | {"pkg/new.py": None}, max_mutants=4)) == 4


def test_context_mismatch_raises(patch):
    with pytest.raises(mutation.PatchParseError):
        apply_patch({"pkg/mod.py": "totally different\n"}, patch)


def test_parses_git_diff_with_index_lines():
    text = (
        "diff --git a/x.py b/x.py\n"
        "index a34ab02..2399bb3 100644\n"
        "--- a/x.py\n"
        "+++ b/x.py\n"
        "@@ -1,2 +1,3 @@ def f():\n"
        " a = 1\n"
        "+b = 2\n"
        " c = 3\n"
    )
    assert apply_patch({"x.py": "a = 1\nc = 3\n"}, text) == {"x.py": "a = 1\nb = 2\nc = 3\n"}
