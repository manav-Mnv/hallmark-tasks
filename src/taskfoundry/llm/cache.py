"""Record/replay cache that makes every run repeatable without credentials.

Each live completion is written to ``<cache_dir>/<key>.json`` where the
key is the SHA-256 of (model, system, prompt). ``replay`` mode serves
only from that directory and raises :class:`CacheMiss` otherwise, so a
judge can re-run a shipped run end-to-end with no model access.

Prompts must therefore be deterministic: stages normalise anything
machine-specific (absolute paths, timings) before it enters a prompt.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from taskfoundry.llm.base import CacheMiss, LLMBackend, LLMResponse


def cache_key(prompt: str, model: str | None, system: str = "") -> str:
    material = json.dumps(
        {"model": model or "default", "system": system, "prompt": prompt},
        sort_keys=True, ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class ResponseCache:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def get(self, key: str) -> LLMResponse | None:
        path = self.path(key)
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        response = LLMResponse(**raw["response"])
        response.cached = True
        return response

    def put(self, key: str, *, prompt: str, system: str, model: str | None,
            response: LLMResponse) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        record = {
            "key": key,
            "model": model or "default",
            "system": system,
            "prompt": prompt,
            "response": asdict(response),
        }
        self.path(key).write_text(json.dumps(record, indent=1, ensure_ascii=False),
                                  encoding="utf-8")


class CachingBackend(LLMBackend):
    """Wraps a live backend: serve from cache when possible, record every live call."""

    def __init__(self, inner: LLMBackend, cache: ResponseCache) -> None:
        self.inner = inner
        self.cache = cache
        self.name = inner.name

    def complete(self, prompt: str, *, system: str, model: str | None,
                 effort: str | None = None) -> LLMResponse:
        key = cache_key(prompt, model, system)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        response = self.inner.complete(prompt, system=system, model=model, effort=effort)
        self.cache.put(key, prompt=prompt, system=system, model=model, response=response)
        return response


class ReplayBackend(LLMBackend):
    """Serves recorded responses only; never touches the network."""

    name = "replay"

    def __init__(self, cache: ResponseCache) -> None:
        self.cache = cache

    def complete(self, prompt: str, *, system: str, model: str | None,
                 effort: str | None = None) -> LLMResponse:
        key = cache_key(prompt, model, system)
        hit = self.cache.get(key)
        if hit is None:
            raise CacheMiss(
                f"replay cache miss for model={model or 'default'} key={key[:12]} "
                f"in {self.cache.directory}; the prompt differs from the recorded run"
            )
        return hit
