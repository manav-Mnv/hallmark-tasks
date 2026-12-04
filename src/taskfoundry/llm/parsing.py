"""Robust extraction of structured content from model text.

Models wrap JSON in prose or fences, add trailing commas, and emit code
in fenced blocks. Everything here is pure and unit-tested.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

_FENCE_OPEN = re.compile(r"^(?P<ticks>`{3,})(?P<info>[^`\n]*)$")
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")


class ParseError(ValueError):
    """Model output did not contain the expected structure."""


@dataclass
class FencedBlock:
    lang: str
    attrs: dict[str, str]
    body: str


def fenced_blocks(text: str) -> list[FencedBlock]:
    """All fenced code blocks, with ``key=value`` attributes from the info string.

    The closing fence must use at least as many backticks as the opening one,
    so a ```` ```` ```` fence can safely contain ``` lines.
    """
    blocks: list[FencedBlock] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        match = _FENCE_OPEN.match(lines[i].strip())
        if not match:
            i += 1
            continue
        ticks, info = match["ticks"], match["info"].strip()
        body: list[str] = []
        i += 1
        while i < len(lines) and not re.fullmatch(rf"`{{{len(ticks)},}}\s*", lines[i].strip()):
            body.append(lines[i])
            i += 1
        i += 1  # skip closing fence (or run off the end of a truncated block)
        lang, _, rest = info.partition(" ")
        attrs = dict(re.findall(r"(\w+)=\"?([^\s\"]+)\"?", rest))
        blocks.append(FencedBlock(lang=lang.lower(), attrs=attrs, body="\n".join(body) + "\n"))
    return blocks


def extract_json(text: str) -> Any:
    """Return the first JSON object/array found in ``text``."""
    candidates = [b.body for b in fenced_blocks(text) if b.lang in ("json", "")]
    candidates.append(text)
    for candidate in candidates:
        for variant in (candidate, _TRAILING_COMMA.sub(r"\1", candidate)):
            value = _scan_json(variant)
            if value is not None:
                return value
    raise ParseError("no JSON object or array found in model output")


def _scan_json(text: str) -> Any:
    decoder = json.JSONDecoder()
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    for match in re.finditer(r"[\[{]", text):
        try:
            value, _ = decoder.raw_decode(text, match.start())
        except json.JSONDecodeError:
            continue
        if isinstance(value, (dict, list)) and value:
            return value
    return None


def extract_tagged(text: str, tag: str) -> str:
    """Content of the last ``<tag>...</tag>`` section (the model's final answer)."""
    found = re.findall(rf"<{tag}>\s*\n?(.*?)\n?\s*</{tag}>", text, flags=re.DOTALL)
    if not found:
        raise ParseError(f"no <{tag}> section in model output")
    return found[-1].strip() + "\n"
