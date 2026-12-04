"""Mutation testing of a task's reference solution.

The question a mutant answers: *would the tests notice if the reference
solution were subtly wrong?* Each mutant is a broken variant of
``solution.patch``; it is **killed** when the task's own grading (F2P + P2P,
exact reward rule) gives it a reward < 1.0. Mutation score = killed / total.

Mutant operators (all applied only to lines the patch *adds*):

* ``drop-hunk``     remove one hunk of the patch entirely
* ``flip-compare``  ``==``<->``!=``, ``<``->``>=``, ``>``->``<=``, ``<=``->``>``, ``>=``->``<``
* ``swap-bool``     ``True``<->``False``
* ``swap-logic``    ``and``<->``or``
* ``int-off-by-one`` integer literal ``n`` -> ``n + 1``
* ``delete-raise``  a ``raise`` statement -> ``pass``
* ``delete-call``   a bare call statement (e.g. ``self.fail(...)``) -> ``pass``

Mutants are generated from file contents, not by editing diff text: the
patch is parsed, applied to the base files in memory, the mutation is made
on the resulting source, and a fresh unified diff against base is emitted.
That keeps every mutant a well-formed patch regardless of line shifts.
Mutants that do not compile or are textually identical to the reference are
discarded.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import io
import re
import tokenize
from dataclasses import dataclass, field

# Bump when operators or their order change: mutant ids are only comparable
# between runs with the same MUTATOR_VERSION and the same reference patch.
MUTATOR_VERSION = "2"

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass
class Hunk:
    old_start: int
    old_len: int
    new_start: int
    new_len: int
    lines: list[str]  # each starts with ' ', '-', '+' (or '\\')


@dataclass
class FilePatch:
    old_path: str | None   # None for a new file
    new_path: str | None   # None for a deleted file
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""


@dataclass
class Mutant:
    mutant_id: str      # "m007-flip-compare"; stable for a fixed reference patch
    operator: str
    description: str
    patch: str

    @property
    def short_id(self) -> str:
        """"m007" - the form reviewers use in equivalence claims."""
        return self.mutant_id.split("-", 1)[0]

    @property
    def fingerprint(self) -> str:
        """sha256[:12] of the mutant patch; detects stale equivalence claims."""
        return hashlib.sha256(self.patch.encode("utf-8")).hexdigest()[:12]


class PatchParseError(ValueError):
    pass


# ------------------------------------------------------------------ parsing


def _strip_prefix(p: str) -> str | None:
    p = p.split("\t", 1)[0].strip()
    if p == "/dev/null":
        return None
    if p.startswith(("a/", "b/")):
        return p[2:]
    return p


def parse_patch(text: str) -> list[FilePatch]:
    files: list[FilePatch] = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    current: FilePatch | None = None
    while i < len(lines):
        line = lines[i]
        if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            current = FilePatch(_strip_prefix(line[4:]), _strip_prefix(lines[i + 1][4:]))
            files.append(current)
            i += 2
            continue
        m = _HUNK_RE.match(line)
        if m and current is not None:
            old_len = int(m.group(2)) if m.group(2) is not None else 1
            new_len = int(m.group(4)) if m.group(4) is not None else 1
            hunk = Hunk(int(m.group(1)), old_len, int(m.group(3)), new_len, [])
            i += 1
            seen_old = seen_new = 0
            while i < len(lines) and (seen_old < old_len or seen_new < new_len):
                body = lines[i]
                tag = body[:1] if body else " "
                if tag == "\\":
                    hunk.lines.append(body)
                    i += 1
                    continue
                if tag not in " -+":
                    raise PatchParseError(f"bad hunk line {i + 1}: {body!r}")
                hunk.lines.append(body if body else " ")
                if tag in " -":
                    seen_old += 1
                if tag in " +":
                    seen_new += 1
                i += 1
            while i < len(lines) and lines[i].startswith("\\"):
                hunk.lines.append(lines[i])
                i += 1
            current.hunks.append(hunk)
            continue
        i += 1
    if not files:
        raise PatchParseError("no file diffs found")
    return files


# ----------------------------------------------------------------- applying


def apply_file(base_text: str | None, fp: FilePatch, skip_hunks: frozenset[int] = frozenset()) -> tuple[str | None, set[int]]:
    """Apply ``fp`` to ``base_text``; return (new_text, added_line_numbers).

    ``added_line_numbers`` are 1-based line numbers in the result that came
    from ``+`` lines. Returns ``(None, set())`` if the file ends up deleted.
    """
    base_lines = (base_text or "").splitlines(keepends=True)
    out: list[str] = []
    added: set[int] = set()
    pos = 0  # index into base_lines
    for idx, hunk in enumerate(fp.hunks):
        start = max(hunk.old_start - 1, 0) if hunk.old_len else hunk.old_start
        if start < pos:
            raise PatchParseError(f"{fp.path}: overlapping hunks")
        out.extend(base_lines[pos:start])
        pos = start
        if idx in skip_hunks:
            continue
        for body in hunk.lines:
            tag, content = body[:1], body[1:]
            if tag == "\\":
                if out and out[-1].endswith("\n"):
                    out[-1] = out[-1][:-1]
                continue
            if tag == " ":
                if pos >= len(base_lines) or base_lines[pos].rstrip("\r\n") != content:
                    raise PatchParseError(f"{fp.path}: context mismatch at base line {pos + 1}")
                out.append(base_lines[pos])
                pos += 1
            elif tag == "-":
                if pos >= len(base_lines) or base_lines[pos].rstrip("\r\n") != content:
                    raise PatchParseError(f"{fp.path}: removal mismatch at base line {pos + 1}")
                pos += 1
            elif tag == "+":
                out.append(content + "\n")
                added.add(len(out))
        # skip ranges: nothing else
    # a skipped hunk leaves base lines in place (copied by the next extend)
    out.extend(base_lines[pos:])
    if fp.new_path is None:
        return None, set()
    return "".join(out), added


def apply_patch(base_files: dict[str, str | None], patch: str) -> dict[str, str | None]:
    result = {}
    for fp in parse_patch(patch):
        text, _ = apply_file(base_files.get(fp.old_path) if fp.old_path else None, fp)
        result[fp.path] = text
    return result


def make_diff(path: str, old: str | None, new: str | None) -> str:
    """Unified diff with git headers, accepted by ``git apply``."""
    if old == new:
        return ""
    a = (old or "").splitlines(keepends=True)
    b = (new or "").splitlines(keepends=True)
    for seq in (a, b):
        if seq and not seq[-1].endswith("\n"):
            seq[-1] += "\n"  # we never emit "\ No newline" markers
    head = [f"diff --git a/{path} b/{path}\n"]
    if old is None:
        head.append("new file mode 100644\n")
    elif new is None:
        head.append("deleted file mode 100644\n")
    body = list(
        difflib.unified_diff(
            a, b,
            fromfile="/dev/null" if old is None else f"a/{path}",
            tofile="/dev/null" if new is None else f"b/{path}",
            n=3,
        )
    )
    return "".join(head + body)


def build_patch(base_files: dict[str, str | None], new_files: dict[str, str | None]) -> str:
    return "".join(make_diff(p, base_files.get(p), new_files.get(p)) for p in sorted(new_files))


# ---------------------------------------------------------------- operators

_FSTRING_START = {getattr(tokenize, n) for n in ("FSTRING_START", "TSTRING_START") if hasattr(tokenize, n)}
_FSTRING_END = {getattr(tokenize, n) for n in ("FSTRING_END", "TSTRING_END") if hasattr(tokenize, n)}

_COMPARE_FLIPS = {"==": "!=", "!=": "==", "<": ">=", ">": "<=", "<=": ">", ">=": "<"}
_NAME_SWAPS = {"True": ("False", "swap-bool"), "False": ("True", "swap-bool"),
               "and": ("or", "swap-logic"), "or": ("and", "swap-logic")}


def _replace_span(text: str, start: tuple[int, int], end: tuple[int, int], new: str) -> str:
    lines = text.splitlines(keepends=True)
    (sl, sc), (el, ec) = start, end
    assert sl == el, "single-line tokens only"
    line = lines[sl - 1]
    lines[sl - 1] = line[:sc] + new + line[ec:]
    return "".join(lines)


def _token_mutations(src: str, added: set[int]) -> list[tuple[str, str, str]]:
    """(operator, description, mutated_source) for tokens on added lines."""
    out = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return out
    depth = 0  # inside an f-string / t-string (3.12+ tokenizes their insides)
    for tok in tokens:
        if tok.type in _FSTRING_START:
            depth += 1
            continue
        if tok.type in _FSTRING_END:
            depth -= 1
            continue
        if depth:
            continue  # behave like Python 3.11: an f-string is one opaque token
        line_no = tok.start[0]
        if line_no not in added or tok.start[0] != tok.end[0]:
            continue
        if tok.type == tokenize.OP and tok.string in _COMPARE_FLIPS:
            new = _COMPARE_FLIPS[tok.string]
            out.append(("flip-compare", f"line {line_no}: {tok.string} -> {new}",
                        _replace_span(src, tok.start, tok.end, new)))
        elif tok.type == tokenize.NAME and tok.string in _NAME_SWAPS:
            new, op = _NAME_SWAPS[tok.string]
            out.append((op, f"line {line_no}: {tok.string} -> {new}",
                        _replace_span(src, tok.start, tok.end, new)))
        elif tok.type == tokenize.NUMBER and re.fullmatch(r"\d+", tok.string.replace("_", "")):
            value = int(tok.string.replace("_", ""))
            out.append(("int-off-by-one", f"line {line_no}: {tok.string} -> {value + 1}",
                        _replace_span(src, tok.start, tok.end, str(value + 1))))
    return out


def _statement_deletions(src: str, added: set[int]) -> list[tuple[str, str, str]]:
    out = []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return out
    lines = src.splitlines(keepends=True)
    for node in ast.walk(tree):
        if isinstance(node, ast.Raise):
            op = "delete-raise"
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            op = "delete-call"
        else:
            continue
        if node.lineno not in added:
            continue
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        first = lines[node.lineno - 1]
        indent = first[: len(first) - len(first.lstrip())]
        new_lines = lines[: node.lineno - 1] + [indent + "pass\n"] + lines[end:]
        out.append((op, f"lines {node.lineno}-{end}: {first.strip()[:60]} -> pass", "".join(new_lines)))
    return out


def _compiles(path: str, text: str | None) -> bool:
    if text is None or not path.endswith(".py"):
        return True
    try:
        compile(text, path, "exec")
        return True
    except SyntaxError:
        return False


# ------------------------------------------------------------------ public


def generate_mutants(
    patch: str,
    base_files: dict[str, str | None],
    *,
    max_mutants: int = 40,
) -> list[Mutant]:
    """All mutants of ``patch`` (deterministic order, capped at ``max_mutants``).

    ``base_files`` maps every path the patch touches to its base content
    (``None`` for files the patch creates). The cap is applied round-robin
    across operators so no single operator crowds out the others; all
    ``drop-hunk`` mutants are kept first.
    """
    files = parse_patch(patch)
    reference: dict[str, str | None] = {}
    added_lines: dict[str, set[int]] = {}
    for fp in files:
        text, added = apply_file(base_files.get(fp.old_path) if fp.old_path else None, fp)
        reference[fp.path] = text
        added_lines[fp.path] = added
    ref_patch = build_patch(base_files, reference)

    candidates: list[tuple[str, str, dict[str, str | None]]] = []
    # drop-hunk
    for fp in files:
        for h_idx in range(len(fp.hunks)):
            text, _ = apply_file(
                base_files.get(fp.old_path) if fp.old_path else None, fp, frozenset({h_idx})
            )
            if fp.old_path is None and len(fp.hunks) == 1:
                text = None  # dropping the only hunk of a new file = no file
            new = dict(reference)
            new[fp.path] = text
            candidates.append(("drop-hunk", f"{fp.path}: drop hunk {h_idx + 1}/{len(fp.hunks)}", new))
    # source-level mutations
    by_op: dict[str, list[tuple[str, str, dict[str, str | None]]]] = {}
    for fp in files:
        src = reference.get(fp.path)
        if src is None or not fp.path.endswith(".py"):
            continue
        for op, desc, mutated in _token_mutations(src, added_lines[fp.path]) + _statement_deletions(src, added_lines[fp.path]):
            new = dict(reference)
            new[fp.path] = mutated
            by_op.setdefault(op, []).append((op, f"{fp.path} {desc}", new))
    # round-robin across operators
    queues = [list(v) for _, v in sorted(by_op.items())]
    while any(queues):
        for q in queues:
            if q:
                candidates.append(q.pop(0))

    # Ids are the candidate's position in this deterministic list, assigned
    # BEFORE filtering (compile check, de-duplication, cap). So a mutant's id
    # never depends on which other candidates were dropped, the interpreter
    # version used for the compile check, or max_mutants. Gaps are expected.
    mutants: list[Mutant] = []
    seen: set[str] = {ref_patch}
    for index, (op, desc, new) in enumerate(candidates):
        if len(mutants) >= max_mutants:
            break
        if not all(_compiles(p, t) for p, t in new.items()):
            continue
        mpatch = build_patch(base_files, new)
        if not mpatch.strip() or mpatch in seen:  # empty == nop, covered elsewhere
            continue
        seen.add(mpatch)
        mutants.append(Mutant(f"m{index:03d}-{op}", op, desc, mpatch))
    return mutants


def touched_base_paths(patch: str) -> list[str]:
    return sorted({fp.old_path for fp in parse_patch(patch) if fp.old_path})
