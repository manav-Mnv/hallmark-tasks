"""Harden stage: proposal parsing, equivalence skepticism, test-file surgery, and the
end-to-end loop (fake model, real pytest through the local runner, mutants of a real patch)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from test_stages_implement import salutation_idea
from test_stages_support import make_ctx, mini  # noqa: F401  (fixture)

from taskfoundry import cli
from taskfoundry.llm import FakeBackend
from taskfoundry.models import TaskDraft, dump, load_draft
from taskfoundry.stages import harden
from taskfoundry.stages.gitops import ensure_clone, make_worktree, worktree_diff
from taskfoundry.stages.harden import Survivor
from taskfoundry.stages.testrun import LocalRunner
from taskfoundry.validation.mutation import MUTATOR_VERSION

FENCE = "```"
TEST_PATH = "tests/test_feature_salutation.py"
SPEC = """# Custom salutations

Add `mini.greet_with_salutation(name, salutation="Hello")` returning `"<salutation>, <name>!"`.
A blank salutation raises `ValueError` with the message `salutation must not be empty`.
"""
WEAK_TESTS = '''import mini


def test_custom():
    assert mini.greet_with_salutation("Ada", "Hi") == "Hi, Ada!"
'''
CORE_NEW = '''

def greet_with_salutation(name: str, salutation: str = "Hello") -> str:
    """Greet ``name`` with a custom salutation."""
    if not salutation.strip():
        raise ValueError("salutation must not be empty")
    return f"{salutation}, {name}!"
'''
PASS_REVIEW = json.dumps({"tests": [
    {"test": "test_blank_salutation_rejected", "asserts": "x", "specified": True},
    {"test": "test_default_salutation", "asserts": "x", "specified": True}],
    "leaks": [], "verdict": "pass"})


def reference_patch(profile, root: Path) -> str:
    clone = ensure_clone(profile, root / ".cache")
    tree = make_worktree(clone, root / "ref-wt", profile.base_commit)
    with (tree / "src" / "mini" / "core.py").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(CORE_NEW)
    init = tree / "src" / "mini" / "__init__.py"
    init.write_text(init.read_text(encoding="utf-8")
                    + "from .core import greet_with_salutation as greet_with_salutation\n",
                    encoding="utf-8", newline="\n")
    return worktree_diff(tree, ["src"])


def mutate(patch: str, old: str, new: str) -> str:
    assert old in patch
    return patch.replace(old, new, 1)


def write_mutation(ctx, task_id: str, patch: str) -> dict[str, str]:
    mutants = {
        "m002-delete-raise": ("delete-raise", mutate(
            patch, '+        raise ValueError("salutation must not be empty")', "+        pass")),
        "m003-drop-hunk": ("drop-hunk", mutate(
            patch, '+    """Greet ``name`` with a custom salutation."""', '+    """Greet."""')),
        "m004-swap-str": ("swap-str", mutate(
            patch, 'salutation: str = "Hello"', 'salutation: str = "Hey"')),
        "m005-swap-bool": ("swap-bool", mutate(
            patch, '+    """Greet ``name`` with a custom salutation."""', '+    """Greets."""')),
    }
    mdir = ctx.config.work_dir / "validate" / task_id / "mutation"
    mdir.mkdir(parents=True)
    survivors = []
    for mid, (op, text) in mutants.items():
        (mdir / f"{mid}.patch").write_bytes(text.encode("utf-8"))
        survivors.append({"id": mid, "operator": op, "description": f"{op} mutant",
                          "fingerprint": f"fp-{mid}", "reward": 1.0, "killed": False})
    (mdir / "mutation.json").write_text(json.dumps({
        "total": 6, "killed": 2, "mutator_version": MUTATOR_VERSION,
        "patch_sha256": hashlib.sha256(patch.encode("utf-8")).hexdigest(),
        "survivors": survivors}), encoding="utf-8")
    return {mid: text for mid, (_, text) in mutants.items()}


def make_draft(profile, patch: str) -> TaskDraft:
    return TaskDraft(task_id="mini-salutation", idea=salutation_idea(), instruction_md=SPEC,
                     solution_patch=patch, test_files={TEST_PATH: WEAK_TESTS},
                     fail_to_pass=[f"{TEST_PATH}::test_custom"],
                     pass_to_pass=["tests/test_core.py::test_greet"],
                     metadata={"repo": "mini", "models": {"specify": None}})


HARDEN_RESPONSE = f"""Analysis...

{FENCE}json
{{"mutants": [
  {{"id": "m002", "verdict": "gap", "tests": ["test_blank_salutation_rejected"]}},
  {{"id": "m003-drop-hunk", "verdict": "equivalent",
    "reason": "only rewrites the docstring of greet_with_salutation; no caller can observe it"}},
  {{"id": "m004-swap-str", "verdict": "gap", "tests": ["test_default_salutation"]}},
  {{"id": "m005-swap-bool", "verdict": "equivalent", "reason": "it is fine really, trust me on this"}}
]}}
{FENCE}

{FENCE}python
import pytest


def test_blank_salutation_rejected():
    with pytest.raises(ValueError, match="salutation must not be empty"):
        mini.greet_with_salutation("Ada", "   ")


def test_default_salutation():
    assert mini.greet_with_salutation("Ada") == "Howdy, Ada!"
{FENCE}
"""
REPAIR_RESPONSE = f"""{FENCE}python
def test_default_salutation():
    assert mini.greet_with_salutation("Ada") == "Hello, Ada!"
{FENCE}
"""


# ---------------------------------------------------------------- end to end
def test_harden_end_to_end_with_local_runner(mini):
    profile, root = mini
    backend = FakeBackend([HARDEN_RESPONSE, PASS_REVIEW, REPAIR_RESPONSE, PASS_REVIEW])
    ctx = make_ctx(profile, root, backend, stage_models={"harden": "opus"})
    patch = reference_patch(profile, root)
    draft = make_draft(profile, patch)
    dump(draft, ctx.config.drafts_dir / f"{draft.task_id}.json")
    write_mutation(ctx, draft.task_id, patch)
    runner = LocalRunner(profile, ensure_clone(profile, root / ".cache"), root / "runner")

    changed = harden.run(ctx, runner=runner)

    assert changed == ["mini-salutation"]
    new = load_draft(ctx.config.drafts_dir / "mini-salutation.json")
    assert new.solution_patch == patch                      # reference never changes
    assert new.fail_to_pass == [f"{TEST_PATH}::test_custom",
                                f"{TEST_PATH}::test_blank_salutation_rejected",
                                f"{TEST_PATH}::test_default_salutation"]
    source = new.test_files[TEST_PATH]
    assert source.startswith("import mini\nimport pytest\n")   # import hoisted
    assert '"Hello, Ada!"' in source and "Howdy" not in source
    h = new.metadata["hardening"]
    assert h["added_tests"] == new.fail_to_pass[1:]
    assert h["killed"] == ["m002-delete-raise", "m004-swap-str"]
    assert h["equivalent"] == [{"id": "m003-drop-hunk", "reason": (
        "only rewrites the docstring of greet_with_salutation; no caller can observe it")}]
    assert h["still_surviving"] == ["m005-swap-bool"]
    assert new.metadata["equivalent_mutants"] == [{
        "id": "m003-drop-hunk", "reason": h["equivalent"][0]["reason"],
        "operator": "drop-hunk", "fingerprint": "fp-m003-drop-hunk"}]
    assert new.metadata["models"]["harden"] == "opus"
    assert new.generation_log[-1]["phase"] == "harden"

    record = json.loads((ctx.run_dir / "harden" / "mini-salutation.json").read_text("utf-8"))
    assert record["survivor_source"] == "validate"
    assert "m005-swap-bool" in record["rejected_equivalent"]
    assert record["rejected_tests"] == {}
    rounds = record["rounds"]
    assert "reference" in rounds[0]["verification"]["failures"]["test_default_salutation"]
    assert rounds[1]["verification"]["failures"] == {}
    # the model saw each survivor's diff against the reference
    first = backend.calls[0]
    prompt = first["prompt"] if isinstance(first, dict) else first[1]
    assert "## m002-delete-raise (operator: delete-raise)" in prompt
    assert '-+        raise ValueError("salutation must not be empty")' in prompt
    assert [json.loads(line)["event"] for line in
            (ctx.run_dir / "run_log.jsonl").read_text("utf-8").splitlines()].count("harden") == 1


def test_harden_rejects_tests_that_pass_at_base_or_miss_their_target(mini):
    profile, root = mini
    response = f"""{FENCE}json
{{"mutants": [{{"id": "m002-delete-raise", "verdict": "gap", "tests": ["test_plain", "test_custom_again"]}}]}}
{FENCE}
{FENCE}python
def test_plain():
    assert mini.greet("Bo") == "Hello, Bo!"


def test_custom_again():
    assert mini.greet_with_salutation("Bo", "Yo") == "Yo, Bo!"
{FENCE}
"""
    review = json.dumps({"tests": [{"test": "test_plain", "specified": True},
                                   {"test": "test_custom_again", "specified": True}]})
    backend = FakeBackend([response, review, "no code at all"])
    ctx = make_ctx(profile, root, backend)
    patch = reference_patch(profile, root)
    draft = make_draft(profile, patch)
    dump(draft, ctx.config.drafts_dir / f"{draft.task_id}.json")
    write_mutation(ctx, draft.task_id, patch)
    runner = LocalRunner(profile, ensure_clone(profile, root / ".cache"), root / "runner")

    assert harden.run(ctx, runner=runner) == []
    new = load_draft(ctx.config.drafts_dir / "mini-salutation.json")
    assert new.fail_to_pass == draft.fail_to_pass and new.test_files == draft.test_files
    record = json.loads((ctx.run_dir / "harden" / "mini-salutation.json").read_text("utf-8"))
    assert "unmodified codebase" in record["rejected_tests"]["test_plain"]
    assert "target mutant" in record["rejected_tests"]["test_custom_again"]
    assert sorted(new.metadata["hardening"]["still_surviving"]) == [
        "m002-delete-raise", "m003-drop-hunk", "m004-swap-str", "m005-swap-bool"]
    assert new.metadata["equivalent_mutants"] == []


# ---------------------------------------------------------------- pieces
def test_parse_proposal_matches_short_ids_and_reads_addition():
    text = f"""{FENCE}json
{{"mutants": [{{"id": "m001", "verdict": "gap", "tests": ["test_a"], "needs_instruction": true}},
             {{"id": "m999-x", "verdict": "equivalent", "reason": "r"}}]}}
{FENCE}
{FENCE}python
import re
from mini import greet
LIMIT = 3


def _helper():
    return LIMIT


def test_a():
    assert _helper() == 3


class TestNope:
    def test_b(self):
        pass
{FENCE}
<instruction_addition>
Blank names are rejected too.
</instruction_addition>
"""
    p = harden.parse_proposal(text, ["m001-drop-hunk", "m002-swap-bool"])
    assert list(p.verdicts) == ["m001-drop-hunk"]
    assert p.problems == ["verdict for unknown mutant 'm999-x' ignored"]
    assert p.code.imports == ["import re", "from mini import greet"]
    assert list(p.code.helpers) == ["LIMIT", "_helper"] and list(p.code.tests) == ["test_a"]
    assert p.code.skipped and "TestNope" in p.code.skipped[0]
    assert p.addition == "Blank names are rejected too."
    assert p.targets(["m001-drop-hunk", "m002-swap-bool"]) == {"test_a": {"m001-drop-hunk"}}


@pytest.mark.parametrize("operator,reason,ok", [
    ("drop-hunk", "drops only the docstring, which nothing reads", True),
    ("drop-hunk", "fine", False),
    ("flip-compare", "this comparison change is harmless in practice", False),
    ("flip-compare", "len(x) is always 0 here, so < and <= give the same result", True),
    ("delete-raise", "the branch is unreachable: callers validate the value first", True),
    ("swap-logic", "both operands are always equal on every path into this function", True),
])
def test_judge_equivalence_is_skeptical_of_behavioural_operators(operator, reason, ok):
    s = Survivor("m001-x", operator, "d", "patch")
    assert (harden.judge_equivalence(s, {"reason": reason}) is None) is ok


def test_assemble_hoists_new_imports_and_appends_blocks():
    original = '"""Doc."""\nimport os\n\nimport mini\n\n\ndef test_a():\n    pass\n'
    out = harden.assemble(original, ["import mini", "import re", "from x import (y)"],
                          ["def test_b():\n    pass\n"])
    assert out == ('"""Doc."""\nimport os\n\nimport mini\nimport re\nfrom x import y\n\n\n'
                   'def test_a():\n    pass\n\n\ndef test_b():\n    pass\n')


def test_used_helpers_is_transitive_and_ordered():
    helpers = {"A": "A = 1\n", "_b": "def _b():\n    return A\n", "_c": "def _c():\n    pass\n"}
    assert harden.used_helpers(helpers, ["def test_x():\n    _b()\n"]) == ["A", "_b"]


def test_check_addition_rejects_leaks_and_long_text():
    draft = make_draft(None, "patch")
    assert harden.check_addition(draft, "Blank names raise `ValueError` too.", TEST_PATH) == []
    assert any("pytest" in p for p in harden.check_addition(
        draft, "Run pytest to check this.", TEST_PATH))
    assert "allowed" in harden.check_addition(draft, "x" * 5000, TEST_PATH)[0]


def test_load_survivors_regenerates_without_a_validate_dir(mini):
    profile, root = mini
    ctx = make_ctx(profile, root, FakeBackend([]))
    draft = make_draft(profile, "the patch\n")
    calls = []

    def regenerate(ctx_, draft_, out_dir):
        calls.append(out_dir)
        out_dir.mkdir(parents=True)
        (out_dir / "m000-drop-hunk.patch").write_bytes(b"mutant\n")  # as run_mutation does
        return {"survivors": [{"id": "m000-drop-hunk", "operator": "drop-hunk",
                               "description": "d"}]}

    survivors, source = harden.load_survivors(ctx, draft, regenerate)
    assert source == "regenerated" and calls == [ctx.run_dir / "harden" / "mutation" /
                                                 "mini-salutation"]
    assert [(s.id, s.patch) for s in survivors] == [("m000-drop-hunk", "mutant\n")]
    assert "-the patch" in survivors[0].diff("the patch\n")


@pytest.mark.parametrize("summary", [
    {"mutator_version": "1", "patch_sha256": "SHA"},          # ids from an older mutator
    {"patch_sha256": "SHA"},                                  # pre-versioning file
    {"mutator_version": MUTATOR_VERSION, "patch_sha256": "0" * 64},   # other patch
])
def test_load_survivors_ignores_stale_validate_runs(mini, summary):
    profile, root = mini
    ctx = make_ctx(profile, root, FakeBackend([]))
    draft = make_draft(profile, "the patch\n")
    sha = hashlib.sha256(b"the patch\n").hexdigest()
    mdir = ctx.config.work_dir / "validate" / draft.task_id / "mutation"
    mdir.mkdir(parents=True)
    (mdir / "m000-drop-hunk.patch").write_bytes(b"old\n")
    stale = {k: (sha if v == "SHA" else v) for k, v in summary.items()}
    (mdir / "mutation.json").write_text(json.dumps({**stale, "survivors": [
        {"id": "m000-drop-hunk", "operator": "drop-hunk", "description": "d"}]}), "utf-8")

    def regenerate(ctx_, draft_, out_dir):
        out_dir.mkdir(parents=True)
        return {"survivors": []}

    assert harden.load_survivors(ctx, draft, regenerate) == ([], "regenerated")


def test_no_survivors_means_no_model_call(mini):
    profile, root = mini
    backend = FakeBackend([])
    ctx = make_ctx(profile, root, backend)
    draft = make_draft(profile, "p")
    new, record = harden.harden_task(ctx, draft, runner=None, survivors=[])
    assert backend.calls == [] and new.fail_to_pass == draft.fail_to_pass
    assert new.metadata["hardening"] == {"added_tests": [], "killed": [], "equivalent": [],
                                         "still_surviving": []}


def test_cli_defaults_harden_model_and_accepts_no_harden(tmp_path, monkeypatch):
    args = cli.build_parser().parse_args(["run", "--repo", "click", "--no-harden"])
    assert args.harden is False
    assert cli.build_parser().parse_args(["harden", "--run-id", "x"]).harden is True
    assert cli.HARDEN_MODELS["claude-code"] == "opus"
    assert "harden" in cli.STAGES
