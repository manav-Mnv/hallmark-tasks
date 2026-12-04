"""Stage-facing LLM client: templates in, logged responses out."""

from __future__ import annotations

import re
from collections.abc import Callable
from importlib import resources
from typing import Any

from taskfoundry.llm.base import CacheMiss, LLMBackend, LLMError, LLMResponse

_VAR = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def load_prompt(name: str) -> str:
    return resources.files("taskfoundry.prompts").joinpath(f"{name}.md").read_text(encoding="utf-8")


def render(template: str, variables: dict[str, Any]) -> str:
    """Substitute ``{{name}}`` placeholders. Braces in code samples are left alone."""
    missing = sorted({m for m in _VAR.findall(template) if m not in variables})
    if missing:
        raise KeyError(f"prompt variables not provided: {', '.join(missing)}")
    return _VAR.sub(lambda m: str(variables[m.group(1)]), template)


class LLMClient:
    def __init__(
        self,
        backend: LLMBackend,
        *,
        models: Callable[[str], str | None] = lambda stage: None,
        effort: str | None = None,
        log: Callable[[dict[str, Any]], None] = lambda event: None,
        retries: int = 1,
    ) -> None:
        self.backend = backend
        self.models = models
        self.effort = effort
        self.log = log
        self.retries = retries
        self.system = load_prompt("system")

    def ask(self, template: str, *, stage: str, **variables: Any) -> LLMResponse:
        """Render ``prompts/<template>.md`` and complete it with the stage's model."""
        prompt = render(load_prompt(template), variables)
        model = self.models(stage)
        last_error: LLMError | None = None
        for attempt in range(self.retries + 1):
            try:
                response = self.backend.complete(
                    prompt, system=self.system, model=model, effort=self.effort
                )
            except CacheMiss:
                raise
            except LLMError as exc:
                last_error = exc
                self.log({"event": "llm_error", "stage": stage, "template": template,
                          "attempt": attempt, "error": str(exc)})
                continue
            self.log({
                "event": "llm_call", "stage": stage, "template": template,
                "backend": self.backend.name, "model": response.model,
                "cached": response.cached, "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens, "cost_usd": response.cost_usd,
                "duration_s": round(response.duration_s, 2), "prompt_chars": len(prompt),
            })
            return response
        assert last_error is not None
        raise last_error
