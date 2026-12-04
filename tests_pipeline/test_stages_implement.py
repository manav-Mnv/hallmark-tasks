"""Implement stage: edit parsing/application, git patch checks, junit parsing, test surgery,
and the generate -> test -> repair loop end to end (fake model, real pytest)."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from test_stages_support import make_ctx, mini  # noqa: F401  (fixture)

from taskfoundry.llm import FakeBackend
from taskfoundry.models import FeatureIdea
from taskfoundry.stages import implement
from taskfoundry.stages.common import normalise_log, write_json
from taskfoundry.stages.edits import (
    ChangeSet,
    Edit,
    apply_changes,
    parse_changes,
    unsafe_path,
)
from taskfoundry.stages.gitops import (
    apply_check,
    diff_paths,
    ensure_clone,
    make_worktree,
    paths_outside,
    worktree_diff,
)
from taskfoundry.stages.implement import drop_tests
from taskfoundry.stages.testrun import parse_junit

FENCE = "```"


# ---------------------------------------------------------------- edits
def test_parse_changes_splits_edits_files_and_diffs():
    text = textwrap.dedent(f"""\
        {FENCE}edit path=src/mini/core.py
        <<<<<<< SEARCH
        old
        =======
        new
        >>>>>>> REPLACE
        <<<<<<< SEARCH
        a
        =======
        b
        >>>>>>> REPLACE
        {FENCE}

        {FENCE}python path=tests/test_feature_x.py
        def test_x(): pass
        {FENCE}

        {FENCE}diff
        --- a/src/mini/core.py
        +++ b/src/mini/core.py
        @@ -1 +1 @@
        -x
        +y
        {FENCE}
        """)
    changes = parse_changes(text)
    assert [(e.path, e.search, e.replace) for e in changes.edits] == [
        ("src/mini/core.py", "old\n", "new\n"), ("src/mini/core.py", "a\n", "b\n")]
    assert list(changes.files) == ["tests/test_feature_x.py"]
    assert len(changes.diffs) == 1


def test_apply_changes_exact_tolerant_and_error_cases(tmp_path: Path):
    src = tmp_path / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "m.py").write_text("def f():  \n    return 1\n\n\ndef g():\n    return 1\n")
    changes = ChangeSet(edits=[
        Edit("src/pkg/m.py", "def f():\n    return 1\n", "def f():\n    return 2\n"),  # trailing ws
        Edit("src/pkg/m.py", "    return 1\n", "    return 3\n"),       # now unique (g only)
        Edit("src/pkg/m.py", "def nope():\n", "x"),                       # not found
        Edit("src/pkg/new.py", "", "VALUE = 1\n"),                        # new file
        Edit("../evil.py", "", "boom"),                                   # unsafe
    ])
    errors = apply_changes(tmp_path, changes, ["src/pkg"])
    text = (src / "m.py").read_text()
    assert "return 2" in text and "return 3" in text
    assert (src / "new.py").read_text() == "VALUE = 1\n"
    assert len(errors) == 2
    assert any("not found verbatim" in e for e in errors)
    assert any("'..'" in e for e in errors)


def test_ambiguous_search_is_rejected(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text("x = 1\nx = 1\n")
    errors = apply_changes(tmp_path, ChangeSet(edits=[Edit("src/m.py", "x = 1\n", "y\n")]), ["src"])
    assert errors and "occurs 2 times" in errors[0]


def test_unsafe_path_rules():
    assert unsafe_path("src/mini/core.py", ["src/mini"]) is None
    assert unsafe_path("tests/test_x.py", ["src/mini"])
    assert unsafe_path("/etc/passwd", ["src/mini"])
    assert unsafe_path("src/mini/../../x", ["src/mini"])


# ---------------------------------------------------------------- git
def test_worktree_diff_is_a_valid_patch_and_apply_check(mini):
    profile, root = mini
    clone = ensure_clone(profile, root / ".cache")
    tree = make_worktree(clone, root / "wt", profile.base_commit)
    (tree / "src" / "mini" / "extra.py").write_text("A = 1\n")
    core = tree / "src" / "mini" / "core.py"
    core.write_text(core.read_text().replace("Hello", "Hi"))
    (tree / "notes.txt").write_text("not source")
    patch = worktree_diff(tree, profile.source_dirs)
    assert diff_paths(patch) == ["src/mini/core.py", "src/mini/extra.py"]
    assert paths_outside(diff_paths(patch), profile.source_dirs) == []
    assert paths_outside(["tests/x.py"], profile.source_dirs) == ["tests/x.py"]

    fresh = make_worktree(clone, root / "wt2", profile.base_commit)
    assert apply_check(fresh, patch) is None
    assert apply_check(fresh, patch.replace("Hello", "Howdy")) is not None


# ---------------------------------------------------------------- junit & surgery
def test_parse_junit_node_ids_and_collection_errors(tmp_path: Path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("")
    xml = """<testsuites><testsuite>
      <testcase classname="tests.test_a" name="test_ok[x-1]"/>
      <testcase classname="tests.test_a.TestGroup" name="test_bad"><failure message="assert 1 == 2">trace</failure></testcase>
      <testcase classname="tests.test_a" name="test_skip"><skipped message="no"/></testcase>
      <testcase classname="" name="tests.test_b"><error message="collection failure">ImportError</error></testcase>
    </testsuite></testsuites>"""
    report = parse_junit(xml, tmp_path)
    assert report.outcomes == {
        "tests/test_a.py::test_ok[x-1]": "passed",
        "tests/test_a.py::TestGroup::test_bad": "failed",
        "tests/test_a.py::test_skip": "skipped",
        "tests/test_b.py": "error",
    }
    assert "assert 1 == 2" in report.messages["tests/test_a.py::TestGroup::test_bad"]
    assert report.outcome("tests/test_a.py::missing") == "error"


def test_drop_tests_removes_functions_methods_and_decorators():
    source = textwrap.dedent("""\
        import pytest


        @pytest.mark.parametrize("x", [1, 2])
        def test_param(x):
            assert x


        def test_keep():
            assert True


        class TestBox:
            def test_gone(self):
                assert False
        """)
    out = drop_tests(source, ["t.py::test_param[1]", "t.py::TestBox::test_gone"])
    assert "test_param" not in out and "parametrize" not in out
    assert "class TestBox" not in out          # would have been left empty
    assert "def test_keep" in out
    compile(out, "t.py", "exec")


def test_normalise_log_removes_machine_specifics(tmp_path: Path):
    text = f"{tmp_path}/src/x.py failed in 0.12s at 0x7f00deadbeef"
    assert normalise_log(text, [tmp_path]) == "<repo>/src/x.py failed in <t> at 0x…"


# ---------------------------------------------------------------- the loop, end to end
EDIT = f"""{FENCE}edit path=src/mini/core.py
<<<<<<< SEARCH
    return f"Hello, {{name}}!"
=======
    return f"Hello, {{name}}!"


def greet_with_salutation(name: str, salutation: str = "Hello") -> str:
    \"\"\"Greet ``name`` with a custom salutation.\"\"\"
    if not salutation.strip():
        raise ValueError("salutation must not be empty")
    return f"{{salutation}}, {{name}}!"
>>>>>>> REPLACE
{FENCE}

{FENCE}edit path=src/mini/__init__.py
<<<<<<< SEARCH
from .core import greet as greet
=======
from .core import greet as greet
from .core import greet_with_salutation as greet_with_salutation
>>>>>>> REPLACE
{FENCE}
"""

GOOD_TESTS = '''import pytest

import mini


def test_custom():
    assert mini.greet_with_salutation("Ada", "Hi") == "Hi, Ada!"


def test_default():
    assert mini.greet_with_salutation("Ada") == "Hello, Ada!"


def test_empty_rejected():
    with pytest.raises(ValueError, match="salutation must not be empty"):
        mini.greet_with_salutation("Ada", "  ")
'''

BAD_EXTRA = '''

def test_plain_greet_unchanged():
    assert mini.greet("Bo") == "Hello, Bo!"


def test_wrong_default():
    assert mini.greet_with_salutation("Bo") == "Hey, Bo!"
'''

TEST_PATH = "tests/test_feature_salutation.py"


def fenced_tests(body: str) -> str:
    return f"{FENCE}python path={TEST_PATH}\n{body}{FENCE}\n<notes>design note</notes>\n"


def salutation_idea() -> FeatureIdea:
    return FeatureIdea(idea_id="salutation", title="Custom salutation", category="param-types",
                       user_story="s", behaviour=["a", "b", "c"],
                       touched_modules=["src/mini/core.py"], public_api=["greet_with_salutation"])


def setup_run(profile, root, script, **overrides):
    backend = FakeBackend(script)
    ctx = make_ctx(profile, root, backend, count=1, min_fail_to_pass=3, **overrides)
    write_json(ctx.run_dir / "ideas" / "ideas.json",
               {"selected": ["salutation"], "ideas": [salutation_idea().__dict__]})
    return ctx, backend


def test_generate_test_repair_loop(mini):
    profile, root = mini
    ctx, backend = setup_run(profile, root, [EDIT + fenced_tests(GOOD_TESTS + BAD_EXTRA),
                                             fenced_tests(GOOD_TESTS)])
    [result] = implement.run(ctx, runner_kind="local")

    assert result.status == "ok", result.reason
    assert len(backend.calls) == 2                      # implement + one repair round
    repair_prompt = backend.calls[1]["prompt"]
    assert "PASS on the unmodified codebase" in repair_prompt
    assert "test_plain_greet_unchanged" in repair_prompt
    assert "test_wrong_default" in repair_prompt and "Hey, Bo!" in repair_prompt
    assert str(root) not in repair_prompt               # machine paths are normalised

    assert result.fail_to_pass == [f"{TEST_PATH}::test_{n}" for n in ("custom", "default", "empty_rejected")]
    assert result.pass_to_pass == ["tests/test_core.py::test_greet"]
    assert diff_paths(result.patch) == ["src/mini/__init__.py", "src/mini/core.py"]
    assert result.rounds[0]["passing_at_base"] == [f"{TEST_PATH}::test_plain_greet_unchanged"]
    assert result.rounds[-1]["failing_new"] == []


def test_salvage_drops_bad_tests_when_repairs_run_out(mini):
    profile, root = mini
    ctx, _ = setup_run(profile, root, [EDIT + fenced_tests(GOOD_TESTS + BAD_EXTRA)],
                       max_repair_rounds=0)
    [result] = implement.run(ctx, runner_kind="local")
    assert result.status == "ok", result.reason
    assert len(result.fail_to_pass) == 3
    assert "test_wrong_default" not in result.test_files[TEST_PATH]
    assert any("dropped tests" in n for n in result.notes)


def test_unapplied_edits_fail_the_idea_without_crashing(mini):
    profile, root = mini
    broken = EDIT.replace('    return f"Hello, {name}!"\n=======', '    return "nope"\n=======', 1)
    ctx, _ = setup_run(profile, root, [broken + fenced_tests(GOOD_TESTS)], max_repair_rounds=0)
    [result] = implement.run(ctx, runner_kind="local")
    assert result.status == "failed" and result.reason == "unapplied edits"
    assert (ctx.run_dir / "implement" / "salutation.json").is_file()


@pytest.mark.parametrize("patch, expected", [("+a\n" * 10, "easy"), ("+a\n" * 100, "medium"),
                                             ("-a\n" * 200, "hard")])
def test_difficulty_from_patch_size(patch, expected):
    assert implement.difficulty(patch) == expected


def test_failure_sections_from_pytest_log():
    from taskfoundry.stages.testrun import failure_sections

    log = ("=================================== FAILURES ===================================\n"
           "___________________________________ test_bad ___________________________________\n"
           "    def test_bad():\n>       assert 1 == 2\nE       assert 1 == 2\n"
           "______________________________ TestBox.test_inner ______________________________\n"
           "E       assert False\n"
           "=========================== short test summary info ============================\n"
           "FAILED tests/x.py::test_bad\n")
    sections = failure_sections(log)
    assert set(sections) == {"test_bad", "TestBox.test_inner"}
    assert "assert 1 == 2" in sections["test_bad"] and "short test summary" not in sections["TestBox.test_inner"]
