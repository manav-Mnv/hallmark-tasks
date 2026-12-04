"""Read a research feature catalogue (Markdown) into addressable entries.

Format (as written by the research role): one ``## <ID>. <Title>`` heading per
candidate feature, followed by free-form notes, user story, behaviours and
novelty evidence. Entries are addressed by ID (``F1``) so a run can be seeded
with an exact, reproducible selection: ``taskfoundry ideate --seed F1 F2``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_HEADING = re.compile(r"^##\s+(?P<id>[A-Z]+\d+)\.\s+(?P<title>.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class CatalogueEntry:
    id: str
    title: str
    body: str

    def as_markdown(self) -> str:
        return f"## {self.id}. {self.title}\n\n{self.body.strip()}\n"


def parse_catalogue(text: str) -> dict[str, CatalogueEntry]:
    """Entries keyed by ID; each body runs to the next ``##`` heading or ``---`` rule."""
    entries: dict[str, CatalogueEntry] = {}
    matches = list(_HEADING.finditer(text))
    for match in matches:
        rest = text[match.end():]
        stop = re.search(r"^(##\s|---\s*$)", rest, flags=re.MULTILINE)
        body = rest[: stop.start()] if stop else rest
        entries[match["id"]] = CatalogueEntry(match["id"], match["title"], body)
    return entries


def load_catalogue(path: Path) -> dict[str, CatalogueEntry]:
    return parse_catalogue(path.read_text(encoding="utf-8")) if path.is_file() else {}


def select(entries: dict[str, CatalogueEntry], ids: list[str]) -> list[CatalogueEntry]:
    missing = [i for i in ids if i not in entries]
    if missing:
        known = ", ".join(entries) or "none"
        raise KeyError(f"catalogue has no entries {missing}; known: {known}")
    return [entries[i] for i in ids]
