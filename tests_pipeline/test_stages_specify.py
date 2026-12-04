"""Specify stage: asserted-literal extraction, leak checks, review/revise loop, draft output."""

from __future__ import annotations

import json
from dataclasses import asdict

from test_stages_implement import GOOD_TESTS, TEST_PATH, salutation_idea
from test_stages_support import make_ctx, mini  # noqa: F401  (fixture)

from taskfoundry.llm import FakeBackend
from taskfoundry.models import load_draft
from taskfoundry.stages import specify
from taskfoundry.stages.common import write_json
from taskfoundry.stages.implement import BuildResult

GOOD_SPEC = """# Custom salutations

Add `mini.greet_with_salutation(name, salutation="Hello")` returning `"<salutation>, <name>!"`.
A blank salutation raises `ValueError` with the message `salutation must not be empty`.
"""
VAGUE_SPEC = "# Custom salutations\n\nAdd `greet_with_salutation`; reject bad input.\n"
PASS_REVIEW = json.dumps({"tests": [{"test": "test_custom", "asserts": "x", "specified": True}],
                          "leaks": [], "verdict": "pass"})


def built() -> BuildResult:
    return BuildResult(idea=salutation_idea(), status="ok", patch="+x\n" * 30,
                       test_files={TEST_PATH: GOOD_TESTS},
                       fail_to_pass=[f"{TEST_PATH}::test_custom"],
                       pass_to_pass=["tests/test_core.py::test_greet"], runner="local")


def test_asserted_literals_finds_user_visible_strings():
    source = '''
import re, pytest
def test_x(result):
    assert result.output == "Error: Invalid value for '--n'.\\nUsage: hint"
    assert "ok" in result.output
    with pytest.raises(ValueError, match=re.escape("bad thing happened.")):
        pass
    with pytest.raises(ValueError, match=r"^must be positive \\(got -1\\)$"):
        pass
'''
    assert specify.asserted_literals(source) == [
        "Error: Invalid value for '--n'.", "Usage: hint", "must be positive (got -1)"]


def test_static_problems_flag_missing_literals_leaks_and_names():
    result = built()
    assert specify.static_problems(GOOD_SPEC, result) == []
    problems = specify.static_problems(
        VAGUE_SPEC.replace("`greet_with_salutation`", "it") + "\nRun pytest on test_custom.\n",
        result)
    text = "\n".join(problems)
    assert "salutation must not be empty" in text
    assert "mentions pytest" in text and "`test_custom`" in text
    assert "`greet_with_salutation` is never named" in text


def test_review_problems_from_reviewer_json():
    review = {"tests": [{"test": "t1", "specified": True},
                        {"test": "t2", "specified": False, "missing": "default value"}],
              "leaks": ["mentions the grader"]}
    assert specify.review_problems(review) == [
        "Unspecified behaviour (t2): default value", "Leak: mentions the grader"]


def test_specify_revises_until_aligned_and_writes_draft(mini):
    profile, root = mini
    script = [
        f"<instruction>\n{VAGUE_SPEC}</instruction>",   # specify
        PASS_REVIEW,                                    # reviewer misses it; static check doesn't
        f"<instruction>\n{GOOD_SPEC}</instruction>",    # revise
        PASS_REVIEW,                                    # final review
    ]
    backend = FakeBackend(script)
    ctx = make_ctx(profile, root, backend, count=1)
    write_json(ctx.run_dir / "implement" / "salutation.json", asdict(built()))
    write_json(ctx.run_dir / "ideas" / "ideas.json",
               {"selected": ["salutation"], "ideas": [asdict(salutation_idea())]})

    [draft] = specify.run(ctx)
    assert len(backend.calls) == 4
    assert "salutation must not be empty" in backend.calls[2]["prompt"]   # fed to revise
    assert draft.task_id == "mini-salutation"
    assert draft.instruction_md == GOOD_SPEC
    assert draft.metadata["spec_alignment"] == {"ok": True, "open_problems": []}
    assert draft.difficulty == "easy" and draft.fail_to_pass == [f"{TEST_PATH}::test_custom"]
    on_disk = load_draft(ctx.config.drafts_dir / "mini-salutation.json")
    assert on_disk.solution_patch == draft.solution_patch
    assert [g["phase"] for g in on_disk.generation_log] == ["specify", "specify"]
