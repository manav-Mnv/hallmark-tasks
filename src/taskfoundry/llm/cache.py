"""Record/replay cache that makes every run repeatable without credentials.

Each live completion is written to ``<cache_dir>/<key>.json`` where the
key is the SHA-256 of (model, system, prompt). ``replay`` mode serves
only from that directory and raises :class:`CacheMiss` otherwise, so a
judge can re-run a shipped run end-to-end with no model access.

Prompts must therefore be deterministic: stages normalise anything
machine-specific (absolute paths, timings) before it enters a prompt.
Some volatility cannot be removed at the source: a failing test's
assertion text can carry file timestamps, inode numbers or object
addresses that differ on every run. The model still sees those values
verbatim; only the *key* is computed over :func:`canonical_prompt`,
which masks them, so a replay finds the recorded call.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

from taskfoundry.llm.base import CacheMiss, LLMBackend, LLMResponse

KEY_VERSION = 2

_VOLATILE = [
    (re.compile(r"\b(st_[a-z_]+)=\d+(\.\d+)?"), r"\1=<N>"),   # os.stat_result fields
    (re.compile(r"\b0x[0-9a-fA-F]{6,}\b"), "<ADDR>"),           # object addresses
    (re.compile(r"\b\d{9,}(\.\d+)?\b"), "<BIGNUM>"),            # epoch times, inodes, ns
    (re.compile(r"\b\d+\.\d+s\b"), "<T>s"),                     # durations
    (re.compile(r"\bpytest-\d+\b"), "pytest-<N>"),              # pytest tmp dir counters
]


def canonical_prompt(prompt: str) -> str:
    """The prompt with run-to-run volatile tokens masked (used only for keying)."""
    for rx, repl in _VOLATILE:
        prompt = rx.sub(repl, prompt)
    return prompt


def cache_key(prompt: str, model: str | None, system: str = "") -> str:
    material = json.dumps(
        {"v": KEY_VERSION, "model": model or "default", "system": system,
         "prompt": canonical_prompt(prompt)},
        sort_keys=True, ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def rekey(directory: Path) -> int:
    """Re-key recorded responses after a change to :func:`cache_key`.

    Each record keeps its original prompt, so keys can always be recomputed.
    Returns the number of files renamed.
    """
    moved = 0
    for path in sorted(directory.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        model = None if record.get("model") == "default" else record.get("model")
        key = cache_key(record["prompt"], model, record.get("system", ""))
        if key != path.stem:
            record["key"] = key
            (directory / f"{key}.json").write_text(
                json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
            path.unlink()
            moved += 1
    return moved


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
            # Leave the unmatched prompt beside the cache so the difference is debuggable.
            miss = self.cache.directory.parent / "replay_misses" / f"{key[:12]}.txt"
            miss.parent.mkdir(parents=True, exist_ok=True)
            miss.write_text(prompt, encoding="utf-8")
            raise CacheMiss(
                f"replay cache miss for model={model or 'default'} key={key[:12]} "
                f"in {self.cache.directory}; the prompt differs from the recorded run"
            )
        return hit
