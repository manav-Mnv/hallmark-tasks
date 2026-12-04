"""LLM layer: cache keys, record/replay, CLI output parsing, robust extraction."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hallmark.llm import CacheMiss, FakeBackend, LLMClient, LLMError, cache_key
from hallmark.llm.cache import CachingBackend, ReplayBackend, ResponseCache
from hallmark.llm.claude_code import ClaudeCodeBackend, parse_cli_output
from hallmark.llm.client import render
from hallmark.llm.parsing import (
    ParseError,
    extract_json,
    extract_tagged,
    fenced_blocks,
)


# ---------------------------------------------------------------- cache keys
def test_cache_key_is_stable_across_processes():
    # pinned value: changing the key scheme silently invalidates every shipped replay cache
    assert cache_key("hello", "claude-opus-5-5", "sys") == (
        "d6495fa011d2b4b696015846de21126a61ad202a1dc56b958a713802ffe08b86"
    )


def test_cache_key_depends_on_every_input():
    base = cache_key("p", "m", "s")
    assert base == cache_key("p", "m", "s")
    assert len({base, cache_key("p2", "m", "s"), cache_key("p", "m2", "s"),
                cache_key("p", "m", "s2"), cache_key("p", None, "s")}) == 5
    assert cache_key("p", None) == cache_key("p", "default")


# ---------------------------------------------------------------- record / replay
def test_record_then_replay_round_trip(tmp_path: Path):
    cache = ResponseCache(tmp_path / "llm_cache")
    live = FakeBackend(["first answer"])
    recorder = CachingBackend(live, cache)
    first = recorder.complete("prompt", system="sys", model="m")
    assert first.text == "first answer" and not first.cached
    again = recorder.complete("prompt", system="sys", model="m")   # served from cache
    assert again.cached and again.text == "first answer" and len(live.calls) == 1

    replayed = ReplayBackend(cache).complete("prompt", system="sys", model="m")
    assert replayed.cached and replayed.text == "first answer"


def test_replay_miss_raises(tmp_path: Path):
    replay = ReplayBackend(ResponseCache(tmp_path))
    with pytest.raises(CacheMiss, match="replay cache miss"):
        replay.complete("never recorded", system="", model="m")


def test_client_logs_calls_and_never_retries_a_cache_miss(tmp_path: Path):
    events: list[dict] = []
    client = LLMClient(ReplayBackend(ResponseCache(tmp_path)), log=events.append, retries=3)
    with pytest.raises(CacheMiss):
        client.ask("revise", stage="specify", repo_name="x", instruction="i", tests="t",
                   problems="p")
    assert events == []

    client = LLMClient(FakeBackend(["ok"]), log=events.append)
    client.ask("revise", stage="specify", repo_name="x", instruction="i", tests="t", problems="p")
    assert events[-1]["event"] == "llm_call" and events[-1]["template"] == "revise"


def test_render_requires_every_variable():
    assert render("a {{x}} b {y}", {"x": 1}) == "a 1 b {y}"
    with pytest.raises(KeyError, match="x"):
        render("{{x}}", {})


# ---------------------------------------------------------------- claude -p output
def test_parse_claude_cli_success():
    out = ('{"type":"result","subtype":"success","is_error":false,"result":"hi",'
           '"total_cost_usd":0.01,"usage":{"input_tokens":10,"cache_read_input_tokens":5,'
           '"output_tokens":3},"modelUsage":{"claude-opus-5-5":{}}}')
    response = parse_cli_output(out, "", 0, None, 1.0)
    assert (response.text, response.model, response.input_tokens, response.output_tokens,
            response.cost_usd) == ("hi", "claude-opus-5-5", 15, 3, 0.01)


@pytest.mark.parametrize("stdout", [
    '{"is_error": true, "result": "401 unauthorized"}',
    '{"is_error": false, "subtype": "error_max_turns", "result": "x"}',
    '{"is_error": false, "result": ""}',
    "not json at all",
])
def test_parse_claude_cli_errors(stdout: str):
    with pytest.raises(LLMError):
        parse_cli_output(stdout, "boom", 1, None, 0.0)


def test_claude_command_strips_overhead():
    backend = ClaudeCodeBackend(executable="claude")
    cmd = backend.command(system="S", model="claude-opus-5-5", effort="high")
    assert cmd[:4] == ["claude", "-p", "--output-format", "json"]
    for flag in ("--system-prompt", "--tools", "--strict-mcp-config", "--no-session-persistence"):
        assert flag in cmd
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"


# ---------------------------------------------------------------- extraction
@pytest.mark.parametrize("text, expected", [
    ('{"a": 1}', {"a": 1}),
    ('Sure! Here it is:\n```json\n{"a": [1, 2,],}\n```\nHope that helps.', {"a": [1, 2]}),
    ('Ideas follow: [{"id": "x"}, {"id": "y"}] -- done', [{"id": "x"}, {"id": "y"}]),
    ('preamble {not json} then {"ok": true}', {"ok": True}),
])
def test_extract_json_is_robust(text, expected):
    assert extract_json(text) == expected


def test_extract_json_failure():
    with pytest.raises(ParseError):
        extract_json("no structure here")


def test_extract_tagged_takes_last_section():
    text = "<instruction>draft</instruction>\nthinking...\n<instruction>\n# Final\n</instruction>"
    assert extract_tagged(text, "instruction") == "# Final\n"
    with pytest.raises(ParseError):
        extract_tagged("nothing", "instruction")


def test_fenced_blocks_attributes_and_nested_fences():
    text = ("````python path=tests/test_x.py\n```\ninner fence\n```\n````\n"
            "```edit path=src/a.py\nbody\n```\n")
    blocks = fenced_blocks(text)
    assert [(b.lang, b.attrs.get("path")) for b in blocks] == [
        ("python", "tests/test_x.py"), ("edit", "src/a.py")]
    assert "inner fence" in blocks[0].body


def test_cache_key_ignores_run_to_run_volatility():
    # assertion text from a failing test differs on every run (timestamps, inodes,
    # addresses, durations); replay must still find the recorded call
    a = ("E  assert 1796379050333826709 == 1000000000\n"
         "os.stat_result(st_mode=33188, st_ino=458662, st_mtime=1796379050)\n"
         "<obj at 0x7f3a2b1c9d40> ... 3 failed in 5.44s /tmp/pytest-of-root/pytest-3/x")
    b = ("E  assert 1796382245547481452 == 1000000000\n"
         "os.stat_result(st_mode=33188, st_ino=458920, st_mtime=1796382245)\n"
         "<obj at 0x7f00ffee1234> ... 3 failed in 6.02s /tmp/pytest-of-root/pytest-0/x")
    assert cache_key(a, "m", "s") == cache_key(b, "m", "s")
    # but real content changes still change the key
    assert cache_key(a, "m", "s") != cache_key(a.replace("3 failed", "4 failed"), "m", "s")


def test_rekey_migrates_old_records(tmp_path):
    import json

    from hallmark.llm.cache import rekey

    rec = {"key": "old", "model": "m", "system": "s", "prompt": "p", "response": {}}
    (tmp_path / "old.json").write_text(json.dumps(rec), encoding="utf-8")
    assert rekey(tmp_path) == 1
    assert (tmp_path / f"{cache_key('p', 'm', 's')}.json").is_file()
    assert rekey(tmp_path) == 0


def test_llm_usage_sums_live_calls_across_invocations(tmp_path):
    import json

    from hallmark.cli import llm_usage

    log = tmp_path / "run_log.jsonl"
    events = [
        {"event": "llm_call", "stage": "implement", "cached": False,
         "input_tokens": 100, "output_tokens": 10, "cost_usd": 1.5},
        {"event": "stage_end", "stage": "implement"},
        # a later command (e.g. validate) appends to the same log
        {"event": "llm_call", "stage": "harden", "cached": False,
         "input_tokens": 50, "output_tokens": 5, "cost_usd": 0.25},
        {"event": "llm_call", "stage": "harden", "cached": True,
         "input_tokens": 50, "output_tokens": 5, "cost_usd": 0.25},
    ]
    log.write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n", encoding="utf-8")
    usage = llm_usage(log)
    assert usage["calls"] == 2 and usage["cached_calls"] == 1
    assert usage["input_tokens"] == 150 and usage["cost_usd"] == 1.75
    assert usage["by_stage"]["harden"] == {"calls": 1, "cost_usd": 0.25}
    assert llm_usage(tmp_path / "missing.jsonl")["calls"] == 0


def test_reloaded_run_uses_the_current_checkout(tmp_path, monkeypatch):
    import json

    from hallmark import cli

    (tmp_path / "repos").mkdir()
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / "run_config.json").write_text(json.dumps(
        {"repo": "click", "run_id": "r1", "root": "Z:\\elsewhere"}), encoding="utf-8")
    monkeypatch.setenv("HALLMARK_HOME", str(tmp_path))
    config = cli.make_config(cli.build_parser().parse_args(["report", "--run-id", "r1"]))
    assert config.root_path == tmp_path.resolve()


def test_run_config_does_not_store_the_machine_root(tmp_path):
    from hallmark.config import RunConfig

    cfg = RunConfig(repo="click", run_id="r1", root=str(tmp_path))
    cfg.save()
    saved = json.loads((tmp_path / "runs" / "r1" / "run_config.json").read_text(encoding="utf-8"))
    assert "root" not in saved

    moved = tmp_path / "elsewhere"
    (moved / "runs").mkdir(parents=True)
    (tmp_path / "runs" / "r1").rename(moved / "runs" / "r1")
    assert Path(RunConfig.load(moved / "runs" / "r1").root) == moved.resolve()


def test_claude_code_backend_needs_the_cli_only_when_called(monkeypatch):
    from hallmark.llm.base import LLMError
    from hallmark.llm.claude_code import ClaudeCodeBackend

    monkeypatch.delenv("HALLMARK_CLAUDE_BIN", raising=False)
    monkeypatch.setattr("shutil.which", lambda name: None)
    backend = ClaudeCodeBackend()  # package/validate build it but never call it
    with pytest.raises(LLMError, match="not found on PATH"):
        backend.command(system="s", model=None, effort=None)
