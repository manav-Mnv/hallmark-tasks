"""Backend that shells out to the headless Claude Code CLI (``claude -p``).

Claude Code normally carries a large system prompt, tools, MCP servers
and project memory. None of that helps a single text completion, and it
costs tokens, so the call strips it down: our own short system prompt,
no tools, no MCP, no session persistence, and a neutral temp cwd so no
``CLAUDE.md`` is discovered.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time

from hallmark.llm.base import LLMBackend, LLMError, LLMResponse


class ClaudeCodeBackend(LLMBackend):
    name = "claude-code"

    def __init__(self, executable: str | None = None, timeout_s: int = 1800) -> None:
        # Resolved on first use, so commands that never call a model (package,
        # validate, report) run on machines without Claude Code installed.
        self._executable = executable
        self.timeout_s = timeout_s
        self.extra_args = shlex.split(os.environ.get("HALLMARK_CLAUDE_ARGS", ""))

    @property
    def executable(self) -> str:
        exe = (self._executable or os.environ.get("HALLMARK_CLAUDE_BIN")
               or shutil.which("claude"))
        if not exe:
            raise LLMError("claude CLI not found on PATH (set HALLMARK_CLAUDE_BIN)")
        return exe

    def command(self, *, system: str, model: str | None, effort: str | None) -> list[str]:
        cmd = [
            self.executable, "-p",
            "--output-format", "json",
            "--system-prompt", system,
            "--tools", "",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
        return cmd + self.extra_args

    def complete(
        self, prompt: str, *, system: str, model: str | None, effort: str | None = None
    ) -> LLMResponse:
        cmd = self.command(system=system, model=model, effort=effort)
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="hallmark-claude-") as cwd:
            try:
                proc = subprocess.run(
                    cmd, input=prompt, capture_output=True, text=True,
                    encoding="utf-8", cwd=cwd, timeout=self.timeout_s,
                )
            except subprocess.TimeoutExpired as exc:
                raise LLMError(f"claude -p timed out after {self.timeout_s}s") from exc
        duration = time.monotonic() - start
        return parse_cli_output(proc.stdout, proc.stderr, proc.returncode, model, duration)


def parse_cli_output(
    stdout: str, stderr: str, returncode: int, model: str | None, duration: float
) -> LLMResponse:
    """Turn ``claude -p --output-format json`` output into an :class:`LLMResponse`."""
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError as exc:
        detail = (stderr or stdout).strip()[:2000]
        raise LLMError(f"claude -p returned non-JSON output (exit {returncode}): {detail}") from exc
    if payload.get("is_error") or payload.get("subtype", "success") != "success":
        raise LLMError(f"claude -p reported an error: {str(payload.get('result'))[:2000]}")
    text = payload.get("result")
    if not isinstance(text, str) or not text.strip():
        raise LLMError("claude -p returned an empty result")

    usage = payload.get("usage") or {}
    model_usage = payload.get("modelUsage") or {}
    reported_model = next(iter(model_usage), None) or model or "default"
    input_tokens = sum(
        int(usage.get(k) or 0)
        for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    )
    return LLMResponse(
        text=text,
        model=reported_model,
        input_tokens=input_tokens,
        output_tokens=int(usage.get("output_tokens") or 0),
        cost_usd=payload.get("total_cost_usd"),
        duration_s=duration,
        raw={k: payload.get(k) for k in ("session_id", "num_turns", "modelUsage", "usage")},
    )
