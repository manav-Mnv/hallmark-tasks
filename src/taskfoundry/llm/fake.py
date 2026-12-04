"""Deterministic backend for unit tests and offline dry runs."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from taskfoundry.llm.base import LLMBackend, LLMError, LLMResponse

Responder = Callable[[str, str], str]


class FakeBackend(LLMBackend):
    """Answers from a scripted queue or a ``(system, prompt) -> text`` function.

    Every call is kept in ``self.calls`` so tests can assert on prompts.
    """

    name = "fake"

    def __init__(self, script: Iterable[str] | Responder = ()) -> None:
        self._responder = script if callable(script) else None
        self._queue = [] if callable(script) else list(script)
        self.calls: list[dict[str, str | None]] = []

    def complete(self, prompt: str, *, system: str, model: str | None,
                 effort: str | None = None) -> LLMResponse:
        self.calls.append({"prompt": prompt, "system": system, "model": model})
        if self._responder is not None:
            text = self._responder(system, prompt)
        elif self._queue:
            text = self._queue.pop(0)
        else:
            raise LLMError("FakeBackend script exhausted")
        return LLMResponse(text=text, model=model or "fake",
                           input_tokens=len(prompt) // 4, output_tokens=len(text) // 4,
                           cost_usd=0.0)
