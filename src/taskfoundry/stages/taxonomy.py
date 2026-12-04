"""Feature taxonomy: the axes along which generated tasks must differ.

"Meaningful variation" is enforced structurally: ideation is asked for
candidates per axis, and diversity selection prefers ideas on different
axes that touch different modules. The axes are written for CLI/library
codebases in general; ``modules`` are glob-ish hints the prompt shows the
model, not hard constraints, so the same taxonomy serves other repos.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Axis:
    id: str
    title: str
    description: str
    modules: tuple[str, ...]          # likely-touched module stems
    family: str                       # coarse grouping used in the distance


AXES: tuple[Axis, ...] = (
    Axis("param-types", "Parameter types and value validation",
         "New ParamType behaviour or constraints on converted values: ranges, formats, "
         "normalisation, typed conversions with precise error messages.",
         ("types", "core"), "input"),
    Axis("option-relationships", "Relationships between options and arguments",
         "Declarative constraints across parameters: mutually exclusive / co-required "
         "groups, conditional requirement, dependent defaults, cardinality limits.",
         ("core", "decorators"), "input"),
    Axis("env-config", "Environment and configuration sourcing",
         "Where values come from: env var resolution rules, default maps, value-source "
         "reporting, precedence between sources.",
         ("core",), "input"),
    Axis("help-rendering", "Help and usage rendering",
         "How help pages, usage lines and parameter docs are formatted: sections, "
         "metavars, sorting, wrapping, extra help annotations.",
         ("formatting", "core"), "presentation"),
    Axis("output-termui", "Terminal output and interaction",
         "echo/style/prompt/confirm/progress bar/pager capabilities: new formatting, "
         "prompting modes, styling controls.",
         ("termui", "_termui_impl", "utils"), "presentation"),
    Axis("error-reporting", "Error reporting and exit behaviour",
         "Richer exception data, error message formatting, suggestions, exit codes, "
         "structured error information.",
         ("exceptions", "core"), "presentation"),
    Axis("shell-completion", "Shell completion",
         "Completion items, per-parameter completion behaviour, completion of new kinds "
         "of values, completion script options.",
         ("shell_completion", "types"), "integration"),
    Axis("command-dispatch", "Command structure and dispatch",
         "Groups, subcommand lookup, aliases, chaining, command registration and "
         "resolution rules.",
         ("core", "decorators"), "structure"),
    Axis("context-lifecycle", "Context and invocation lifecycle",
         "Context objects, resource management, callbacks around invocation, "
         "metadata passing between commands.",
         ("core", "globals"), "structure"),
    Axis("io-resources", "Files, streams and resources",
         "File and stream handling: lazy and atomic files, encodings, standard streams, "
         "temporary resources and their cleanup semantics.",
         ("_compat", "utils", "types"), "io"),
    Axis("testing-utilities", "Testing utilities",
         "The in-process CLI test runner and its Result object: isolation, captured "
         "streams, assertions helpers, invocation options.",
         ("testing",), "integration"),
)

AXIS_BY_ID = {axis.id: axis for axis in AXES}


def axis_distance(a: str, b: str) -> float:
    """0 for the same axis, 0.5 for the same family, 1 otherwise (unknown axes count as far)."""
    if a == b:
        return 0.0
    axis_a, axis_b = AXIS_BY_ID.get(a), AXIS_BY_ID.get(b)
    if axis_a and axis_b and axis_a.family == axis_b.family:
        return 0.5
    return 1.0


def describe(axes: tuple[Axis, ...] = AXES) -> str:
    """Markdown list of axes for prompts."""
    return "\n".join(
        f"- `{a.id}` — **{a.title}**: {a.description} (typical modules: {', '.join(a.modules)})"
        for a in axes
    )
