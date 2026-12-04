"""Model access: one interface, four backends, record/replay for every live call.

Stages never talk to a backend directly; they call :class:`LLMClient`,
which renders the prompt template, logs tokens/cost to the run log, and
goes through the record/replay cache.
"""

from __future__ import annotations

from pathlib import Path

from taskfoundry.llm.base import CacheMiss, LLMBackend, LLMError, LLMResponse
from taskfoundry.llm.cache import (
    CachingBackend,
    ReplayBackend,
    ResponseCache,
    cache_key,
)
from taskfoundry.llm.client import LLMClient
from taskfoundry.llm.fake import FakeBackend

BACKENDS = ("claude-code", "anthropic", "replay", "fake")

__all__ = [
    "BACKENDS", "CacheMiss", "FakeBackend", "LLMBackend", "LLMClient", "LLMError",
    "LLMResponse", "cache_key", "make_backend",
]


def make_backend(name: str, cache_dir: Path) -> LLMBackend:
    """Build a backend; live backends are wrapped so every call is recorded."""
    cache = ResponseCache(cache_dir)
    if name == "replay":
        return ReplayBackend(cache)
    if name == "fake":
        return FakeBackend(lambda system, prompt: "{}")
    if name == "claude-code":
        from taskfoundry.llm.claude_code import ClaudeCodeBackend

        return CachingBackend(ClaudeCodeBackend(), cache)
    if name == "anthropic":
        from taskfoundry.llm.anthropic_api import AnthropicBackend

        return CachingBackend(AnthropicBackend(), cache)
    raise ValueError(f"unknown backend {name!r}; choose from {', '.join(BACKENDS)}")
