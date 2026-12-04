# Team charter — TaskFoundry (Innodata AI Hackathon, Track 1: Coding Task Factory)

Entry: **solo** · Team name: **TaskFoundry** · Team leader: **Manav Sinh**
(use these on slide 1 of the deck and in README/docs).

Deadline: **Sun 6 Dec 2026, 23:55 IST** (portal closes then; plan to submit by 20:00 IST).

## The goal in one line

A reusable factory that reads a starter repo at a pinned commit and produces
Harbor 0.25 task packages for *new feature* work — each one proven by
`nop → 0.0`, `oracle → 1.0`, and a mutation check — plus the evidence and
write-up that lets judges re-run all of it in one command.

Judging weights (from the event page): working implementation 25 · validation
25 · meaningful variation 20 · originality/engineering 15 · impact/clarity 15.

## Fixed decisions (lead)

| Decision | Value | Why |
|---|---|---|
| Starter repo | `pallets/click` | Python, 5 s full test run in Docker, rich public API surface for genuinely different features |
| Base commit | `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag 8.5.1, 2026-11-05) | latest stable release; verified 2434 passed in `python:3.12-slim` |
| Harbor | `harbor==0.25.*` (0.25.0 installed) | mandated |
| Verifier mode | `shared` | tests must see the repo the agent edited, SWE-bench style |
| Reward | any P2P fail → 0.0; else passed F2P / total F2P | exactly the participant guide's rule |
| Pipeline language | Python 3.11+, package `taskfoundry` | suggested by organisers |
| Model backends | `claude-code` (headless `claude -p`), `anthropic` (API key), `replay` (cached responses, for judges with no key) | repeatable without credentials |
| Tasks to ship | 5 click tasks, each a different taxonomy axis | "5 distinct, substantively different tasks" |

## Roles and file ownership

Nobody edits a file they do not own. If you need a change in someone else's
file, write it down in your report and the lead routes it.

| Member | Role | Owns |
|---|---|---|
| **Lead** (me) | architecture, contracts, review, integration, final call on what ships | `src/taskfoundry/models.py`, `repos/*.toml`, `docs/team/*`, `README.md` |
| **Atlas** | research and strategy | `research/**`, `docs/TECHNICAL_EXPLANATION.md` (draft), `docs/prior-art.md` |
| **Forge** | generation pipeline | `src/taskfoundry/{cli.py,config.py,llm/**,stages/**,prompts/**}`, `pyproject.toml`, `tests_pipeline/test_stages*.py` |
| **Sentinel** | packaging and validation | `src/taskfoundry/{packaging/**,validation/**}`, `templates/**`, `tests_pipeline/test_packaging*.py`, `tests_pipeline/test_validation*.py`, `evidence/**` |

## Interfaces

* Stage objects live in `models.py` (`RepoProfile`, `FeatureIdea`, `TaskDraft`, `ValidationResult`).
* Forge produces `runs/<run_id>/drafts/<task_id>.json` (a serialised `TaskDraft`).
* Sentinel exposes:
  * `packaging.write_task(draft: TaskDraft, profile: RepoProfile, out_dir: Path) -> Path`
  * `validation.validate_task(task_dir: Path, profile: RepoProfile, work_dir: Path, *, mutation: bool = True) -> ValidationResult`
  * a local fast path `validation.local.run_in_docker(profile, patch, test_files, targets) -> dict[node_id, outcome]` that Forge's implement loop calls for its feedback cycle (no Harbor overhead).
* Forge's CLI wires it all: `taskfoundry run --repo click --count 5` → ideate → implement → specify → package → validate → report.

## Definition of done for a task package

1. Folder has `instruction.md`, `task.toml`, `environment/Dockerfile`, `solution/`, `tests/` with `fail_to_pass.json` and `pass_to_pass.json`.
2. `task.toml` records the 40-char `base_commit`, repo URL, and license.
3. `harbor run -p <task> -a nop -k 1` → reward **0.0**; `-a oracle` → **1.0**; oracle repeated 3× is stable.
4. Every F2P test fails at base on its own (not just collectively).
5. Mutation check: most hand-broken variants of the reference solution score < 1.0.
6. The instruction describes every behaviour the tests check, and names no test file.
7. Feature does not exist in click `main` or an open PR at the time of generation.
8. No network or credentials needed at test time.
