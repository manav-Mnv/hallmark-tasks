"""The one interface every model backend implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMError(RuntimeError):
    """A backend could not produce a usable completion."""


class CacheMiss(LLMError):
    """Replay mode was asked for a prompt that was never recorded."""


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    duration_s: float = 0.0
    cached: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


class LLMBackend(ABC):
    """A text-in, text-out completion source.

    ``model`` is the *logical* model name used for cache keys; ``None``
    means "whatever the backend defaults to" and is keyed as ``"default"``.
    """

    name: str = "abstract"

    @abstractmethod
    def complete(
        self, prompt: str, *, system: str, model: str | None, effort: str | None = None
    ) -> LLMResponse:
        """Return one completion for ``prompt``. Raise :class:`LLMError` on failure."""
