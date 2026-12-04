# Deck content: the organiser's 11-slide template

This file holds the text for the 11 slides, ready to place into the
organiser's template. The pptx itself is not built yet, because downloading
the template needs the user's approval (see the Atlas report). Keep the
template's layout and branding, and replace only its placeholder text.

## 1. Title

- Team name: **TaskFoundry**
- Problem statement: **Track 1: Coding Task Factory**
- Team leader: **Manav Sinh**. Solo entry.

## 2. Brief idea

TaskFoundry is a reusable factory. It points at any repository at a pinned
commit and produces Harbor 0.25 tasks that ask an AI agent to build a
**new feature**. Each task has:

- a specification
- a reference solution
- tests

and each is shipped only after it is proven: nop scores 0.0, oracle scores
1.0, and mutation testing passes. Demonstrated on `pallets/click` 8.5.1 with
five features, each on a different axis.

## 3. Opportunity and USP: the guard pipeline

Mined benchmarks (SWE-bench, FEA-Bench, FeatBench) reuse features that
already shipped, so their solutions are public. We generate features that do
not exist yet, and we prove every task with these guards:

- **Novelty gate.** New public names are checked against upstream `main`,
  open and closed PRs, and implemented issues. Leaked ideas are flagged.
- **Taxonomy-driven diversity.** One feature axis per task, and crowded or
  declined themes are avoided.
- **F2P isolation.** Every feature test fails *alone* at base and passes
  alone with the patch.
- **Spec–test alignment reviewer.** Every tested behaviour must be described
  in the instruction, and no test files are named.
- **Mutation testing.** Broken variants of the reference must score below
  1.0.
- **Replay mode.** Recorded model calls let judges re-run everything without
  a key.

## 4. Features

- One command: `taskfoundry run --repo click --count 5`. Stages can be
  resumed individually.
- Repo-agnostic profile (`repos/<name>.toml`): pinned commit, test command,
  avoid list.
- Seeded mode builds curated catalogue entries (`--seed F1 F2 …`).
- Implement loop with a real Docker test feedback and repair cycle.
- Harbor-correct packaging:
  - lint clean (one documented exception)
  - pinned dependencies
  - offline tests
  - LF-safe patches
- Automatic `VALIDATION.md` and `validation_matrix.json`.
- Backends: Claude Code headless, the Anthropic API, and replay. Per-stage
  model choice.
- Cost and token log for every model call.

## 5. Process flow (diagram)

repo profile → **ingest** (clone + repo map) → **ideate** (taxonomy + novelty
gate) → **implement** (patch + tests, Docker repair loop) → **specify**
(instruction + alignment review) → **package** (Harbor task) → **validate**
(lint, nop, oracle ×3, F2P isolation, mutation) → **report**
(`VALIDATION.md`).

Show rejections branching off ideate ("bug fix / duplicate axis / exists
upstream") and validate ("fails a gate → discarded").

## 6. Wireframe

- **Left:** the terminal output of `taskfoundry run`: stage lines, per-idea
  accept or reject reasons, LLM totals.
- **Right:** a `VALIDATION.md` table with columns task, nop, oracle, oracle
  ×3, mutation, lint, gates and verdict, plus a per-task checklist.

## 7. Architecture

- **CLI and config:** `cli.py` and `config.py`, with run state in
  `runs/<id>/`.
- **LLM layer:** claude-code, anthropic and replay backends sitting on a
  record/replay cache.
- **Stages:** ingest, ideate (novelty, taxonomy, diversity), implement,
  specify.
- **Packaging:** templates for the Dockerfile, `solve.sh` and `test.sh`, which
  produce `tasks/<id>/`.
- **Validation:** local Docker fast path, Harbor runner (nop/oracle), mutation
  engine, and report.
- **External:** GitHub (the novelty search, via the gh CLI), Docker, and
  Harbor 0.25.

## 8. Technologies

- Python 3.11+
- Harbor 0.25
- Docker
- Claude Opus 5.5 and Claude Sonnet 5.5, via Claude Code headless (`claude
  -p`), with the Anthropic API as an alternative backend
- pytest
- git and the GitHub CLI
- uv

## 9. Cost

TODO(lead): from `runs/click-851-v1/generation_summary.json`. It did not exist
when this was written. Report:

- total model cost in USD and per task
- tokens in and out
- calls, including how many were cached
- wall-clock time per stage

Replay re-runs cost $0.

## 10. Deliverables and results

Deliverables:

- source code
- README with setup instructions
- 5 Harbor task packages
- `evidence/VALIDATION.md` and the matrix
- technical explanation
- demo video
- this deck

| Task | nop | oracle ×3 | mutation killed | verdict |
|---|---|---|---|---|
| Dynamic Choice | TODO(lead) | TODO(lead) | TODO(lead) | TODO(lead) |
| Atomic skip_unchanged | TODO(lead) | TODO(lead) | TODO(lead) | TODO(lead) |
| CliRunner.complete | TODO(lead) | TODO(lead) | TODO(lead) | TODO(lead) |
| Context show_envvar | TODO(lead) | TODO(lead) | TODO(lead) | TODO(lead) |
| `%(prog)s` in help | TODO(lead) | TODO(lead) | TODO(lead) | TODO(lead) |

## 11. Thank you

- Repo: https://github.com/manav-Mnv/taskfoundry
- Demo video: TODO(lead): link
