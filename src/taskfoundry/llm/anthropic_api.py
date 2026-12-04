"""Backend using the official ``anthropic`` Python SDK (Messages API).

Credentials come from the environment (``ANTHROPIC_API_KEY`` or an
``ant auth login`` profile). Requests stream so long implementations do
not hit HTTP timeouts, and opt into server-side refusal fallbacks so a
policy decline is retried on a fallback model inside the same call.
"""

from __future__ import annotations

import time

from taskfoundry.llm.base import LLMBackend, LLMError, LLMResponse

DEFAULT_MODEL = "claude-opus-5-5"

# USD per million tokens (input, output); used only for the run log.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


class AnthropicBackend(LLMBackend):
    name = "anthropic"

    def __init__(self, max_tokens: int = 64000) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise LLMError("the 'anthropic' package is not installed") from exc
        self._anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.max_tokens = max_tokens

    def complete(
        self, prompt: str, *, system: str, model: str | None, effort: str | None = None
    ) -> LLMResponse:
        anthropic = self._anthropic
        model = model or DEFAULT_MODEL
        start = time.monotonic()
        try:
            with self.client.beta.messages.stream(
                model=model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": effort or "high"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                message = stream.get_final_message()
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError(f"Anthropic API connection error: {exc}") from exc

        if message.stop_reason == "refusal":
            raise LLMError("model declined the request (stop_reason=refusal)")
        if message.stop_reason == "max_tokens":
            raise LLMError(f"response truncated at max_tokens={self.max_tokens}")
        text = "".join(b.text for b in message.content if b.type == "text")
        if not text.strip():
            raise LLMError("empty completion")

        usage = message.usage
        input_tokens = (usage.input_tokens or 0) + (usage.cache_read_input_tokens or 0)
        output_tokens = usage.output_tokens or 0
        price = PRICES.get(message.model)
        cost = (
            (input_tokens * price[0] + output_tokens * price[1]) / 1e6 if price else None
        )
        return LLMResponse(
            text=text,
            model=message.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            duration_s=time.monotonic() - start,
            raw={"id": message.id, "stop_reason": message.stop_reason},
        )
