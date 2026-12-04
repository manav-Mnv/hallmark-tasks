# Hallmark

[![CI](https://github.com/manav-Mnv/hallmark-tasks/actions/workflows/ci.yml/badge.svg)](https://github.com/manav-Mnv/hallmark-tasks/actions/workflows/ci.yml)

Hallmark is a reusable pipeline that takes a starter repository at a pinned
commit and produces [Harbor 0.25](https://harborframework.com) task packages
for **new-feature** work. Each task comes with evidence that it is valid:
nop scores 0.0, oracle scores 1.0, mutation testing passes, and the verifier
cannot be reward-hacked by editing the tests or the test configuration.

Innodata AI Hackathon, Track 1 "Coding Task Factory". Team Hallmark (solo
entry), led by Manav Sinh.

## For judges

Each judging criterion, what Hallmark does for it, and where to check.

| Criterion (weight) | What we did | Check it in |
|---|---|---|
| **Working implementation** (25) | One command (`hallmark run`) takes a pinned repository to finished Harbor task packages. Run `click-851-v1` built the 5 tasks here for $7.00 in model cost. Every model response is recorded, so the whole run replays without an API key and at no cost. | [Quickstart](#quickstart), [`runs/click-851-v1/`](runs/click-851-v1/), [`evidence/REPLAY.md`](evidence/REPLAY.md) |
| **Validation** (25) | Every task must pass every gate: `harbor lint`; nop scores 0.0; oracle scores 1.0 on 3 attempts; each fail-to-pass test fails alone at base and passes alone with the patch; click's 2,434 existing tests stay green; tamper probes (planted conftest, plugins, edited test config, a lingering process rewriting the reward) all score 0.0. Mutation testing measures how well the tests catch broken solutions. | [`evidence/VALIDATION.md`](evidence/VALIDATION.md), [`evidence/TAMPER.md`](evidence/TAMPER.md), [`evidence/validation_matrix.json`](evidence/validation_matrix.json) |
| **Meaningful variation** (20) | Five features on five different axes (parameter types, file I/O, testing utilities, context settings, help text), touching six click modules, with 8 to 20 feature tests and 71 to 294-line reference patches each. Every feature answers a real upstream click issue, and none exists upstream or in an open PR. | [The five tasks](#the-five-tasks), [`research/feature_catalogue.md`](research/feature_catalogue.md) |
| **Originality and engineering** (15) | A novelty gate checks ideas against upstream `main`, open PRs, closed issues and themes other teams crowded. A harden stage writes tests that kill surviving mutants. The verifier restores the tests and test config from a root-owned snapshot before grading. Task images contain no git history past the base commit. CI re-packages the tasks and checks they match the committed ones byte for byte. | [`docs/TECHNICAL_EXPLANATION.md`](docs/TECHNICAL_EXPLANATION.md), [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| **Impact and clarity** (15) | About $1.40 of model cost per validated task. Another Python repository needs one profile like [`repos/click.toml`](repos/click.toml). Every reward comes with a per-test `grading.json` explaining it. | [How the pipeline works](#how-the-pipeline-works), [`docs/deck/`](docs/deck/) |

## Results

Starter repo: `pallets/click` at `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag 8.5.1).
Full evidence: [`evidence/VALIDATION.md`](evidence/VALIDATION.md).

| Task | Feature | F2P tests | nop | oracle ×3 | mutants killed (raw) | verdict |
|---|---|---|---|---|---|---|
| `click-dynamic-choice-from-context` | `Choice` accepts a callable resolved from the context | 12 | 0.0 | 1.0 / 1.0 / 1.0 | 10/13 · 3 equivalent | **PASS** |
| `click-atomic-file-skip-unchanged` | Atomic writes leave identical files untouched | 20 | 0.0 | 1.0 / 1.0 / 1.0 | 32/40 · 7 equivalent | **PASS** |
| `click-clirunner-complete-helper` | `CliRunner.complete()` returns completion items | 8 | 0.0 | 1.0 / 1.0 / 1.0 | 1/2 · 1 equivalent | **PASS** |
| `click-context-show-envvar` | `show_envvar` as an inherited context setting | 16 | 0.0 | 1.0 / 1.0 / 1.0 | 8/13 · 5 equivalent | **PASS** |
| `click-prog-substitution-in-help` | `%(prog)s` in help and epilog text | 13 | 0.0 | 1.0 / 1.0 / 1.0 | 10/11 · 1 equivalent | **PASS** |

Mutation testing breaks the reference solution in small ways and checks that
the tests notice. 61 of 79 broken variants are caught. Each of the other 18
is reviewed in the evidence: 17 change nothing a caller can observe (they drop
a docstring, a type annotation, a type-checking-only import, or a check that
is repeated further down), and one is left open because its equivalence
argument did not pass our own gate. Excluding the 17, the tests catch 61 of 62.

Every task also runs click's existing 2,434 tests as pass-to-pass checks.

The verifier is also attacked directly. Seven tamper probes act like a
reward-hacking agent: they start from the base commit with no solution and
plant a `conftest.py` hook that rewrites failures as passes, wire a plugin in
through `pytest.ini`, `pyproject.toml` or `sitecustomize.py`, shadow `pytest`
itself, or leave a process running that keeps writing a perfect reward. Then
the task's real `tests/test.sh` grades the result. Against a verifier that only
copies the tests in and runs pytest, 6 of the 7 earn full reward. Against
Hallmark's verifier every probe scores 0.0, and validation fails any task where
one does not. Details: [`evidence/TAMPER.md`](evidence/TAMPER.md).

Generation run `click-851-v1`:

- 5 tasks built, with 69 feature tests in total (61 written at generation,
  8 added by the harden stage to catch surviving mutants)
- reference patches of 71–294 lines
- repair rounds needed: 0, 2, 0, 0 and 1 (in table order)
- about 22 minutes of model time (16 generating, 6 hardening)
- $7.00 in model cost over 39 calls ($5.59 generation, $1.41 hardening), or
  about $1.40 per task; re-running from the recorded cache costs $0

## Quickstart

### Prerequisites

- Python 3.11 or later
- [uv](https://docs.astral.sh/uv/)
- git
- Docker (Docker Desktop on Windows or macOS)
- For live generation only: the [Claude Code](https://docs.claude.com/en/docs/claude-code)
  CLI logged in, or an `ANTHROPIC_API_KEY`

### Install

```bash
git clone https://github.com/manav-Mnv/hallmark-tasks.git
cd hallmark-tasks
uv venv
uv pip install -e ".[harbor,dev]"
uv tool install harbor==0.25.0     # Harbor CLI; needs Python 3.12+, which uv fetches
```

Harbor 0.25 requires Python 3.12 or later. With a 3.12+ virtualenv the
`harbor` extra installs it into the same environment. On 3.11 the extra is
skipped and the `uv tool install` line provides the `harbor` command instead.
Hallmark only calls Harbor's command line, so either way works.

Activate the virtualenv (`.venv\Scripts\activate` on Windows,
`source .venv/bin/activate` elsewhere), or prefix the commands below with
`uv run`.

### Generate tasks

```bash
# Live run with Claude Code in headless mode (the default backend):
hallmark run --repo click --count 5 --backend claude-code

# Build specific research-catalogue entries instead of free ideation:
hallmark run --repo click --seed F1 F2 F3 F4 F6 --run-id click-851-v1
```

Every stage reads and writes `runs/<run_id>/`. You can also run the stages one
at a time:

```bash
hallmark ingest    --repo click --run-id click-demo
hallmark ideate    --repo click --run-id click-demo --count 5
hallmark implement --run-id click-demo
hallmark specify   --run-id click-demo
hallmark package   --run-id click-demo --out tasks/
hallmark validate  --run-id click-demo --out tasks/
hallmark report    --run-id click-demo --out tasks/
```

Other useful flags:

- `--no-gh` skips the GitHub PR and issue search in the novelty gate.
- `--no-mutation` skips mutation testing.
- `--no-tamper` skips the tamper probes.
- `--stage-model STAGE=MODEL` sets the model per stage (stages are `ideate`,
  `implement`, `repair`, `specify` and `review`).

### Replay mode (no API key needed)

Every live model response is stored in `runs/<run_id>/llm_cache/`. Reusing a
run id reloads that run's settings, and `--backend replay` serves the stored
responses instead of calling a model:

```bash
hallmark run --run-id click-851-v1 --backend replay
```

A replay run fails loudly on a cache miss rather than calling a model. Docker
is still needed, because tests really run.

### Check a task with Harbor directly

```bash
harbor lint tasks/<task_id>                                # only accepted finding: shared-verifier
harbor run -p tasks/<task_id> -a nop    -k 1 -o jobs/ -y   # expect reward 0.0
harbor run -p tasks/<task_id> -a oracle -k 3 -o jobs/ -y   # expect reward 1.0 on every attempt
```

The rewards are written to `jobs/<job>/<trial>/verifier/reward.txt`, and a
per-test breakdown to `grading.json` next to it.

## How the pipeline works

```mermaid
flowchart LR
    P[repos/click.toml<br/>pinned commit] --> I[ingest<br/>clone + repo map]
    I --> D[ideate<br/>taxonomy + novelty gate]
    D --> M[implement<br/>patch + tests, repair loop in Docker]
    M --> S[specify<br/>instruction.md + alignment review]
    S --> K[package<br/>Harbor task dir]
    K --> V[validate<br/>lint, nop, oracle x3, F2P isolation,<br/>tamper probes, mutation]
    V --> R[report<br/>evidence/VALIDATION.md]
```

1. **Ingest.** Clones the repo at the pinned commit and builds a compact map
   of the public API and tests.
2. **Ideate.** Proposes features across a taxonomy of axes, such as types,
   file I/O, testing utilities, help and context settings. It rejects:
   - bug fixes
   - ideas that duplicate an axis already chosen
   - themes other teams have crowded
   - areas being rewritten upstream
   - anything whose new public names already exist on upstream `main`, in an
     open PR, or in an issue closed as implemented
3. **Implement.** A model writes the reference patch and the fail-to-pass
   tests. It iterates against the real test suite in Docker until:
   - the new tests fail at base
   - they pass with the patch
   - the existing suite still passes
4. **Specify.** Writes `instruction.md` from the patch and tests. A reviewer
   pass checks that every tested name, message and edge case is described, and
   that no test file is mentioned.
5. **Package.** Writes the Harbor task: `task.toml` with provenance under
   `[metadata]`, a pinned Dockerfile, `solution/solve.sh`, and
   `tests/test.sh`. Scoring is 0.0 if any pass-to-pass test fails, otherwise
   the passed fail-to-pass tests divided by all fail-to-pass tests. Before
   grading, `test.sh` stops any process the solver left running, deletes
   planted `conftest.py`, `sitecustomize.py` and pytest config files, and
   restores the test suite and test config from a root-owned snapshot taken
   when the image was built. Pytest then runs with plugin autoloading off and
   without `PYTHONPATH` or the working directory on `sys.path`. Only changes to
   the source tree are graded.
6. **Validate and report.** Runs the gates below and writes
   `evidence/VALIDATION.md` and `evidence/validation_matrix.json`.

The gates are:

- `harbor lint`
- nop must score 0.0 with a clean trial
- oracle must score 1.0 on three attempts
- each fail-to-pass test must fail alone at base and pass alone with the patch
- every tamper probe must score 0.0 under the real `tests/test.sh`
- mutation testing of the reference patch is reported per task (a quality
  measure, not a gate)

Design notes: [`docs/TECHNICAL_EXPLANATION.md`](docs/TECHNICAL_EXPLANATION.md).

## The five tasks

1. **Dynamic `Choice`.** `click.Choice` accepts a callable that receives the
   context, so valid choices can depend on runtime state or earlier options.
   Requested in click issue #928.
2. **Atomic writes that skip unchanged content.** `skip_unchanged=True` on
   `click.File` and `click.open_file` leaves the target file (and its mtime)
   alone when the new bytes are identical. Requested in issue #1378.
3. **`CliRunner.complete()`.** A testing helper that returns the completion
   items for a command line. Requested in issue #2299.
4. **Context-level `show_envvar`.** Turn on `[env var: …]` in help for every
   option with `context_settings`, inherited like `show_default`. Requested in
   issue #2313.
5. **`%(prog)s` in help text.** Help, short help and epilog can refer to the
   invoked command path. Requested in issue #2683.

None of these exists in click `main` or in an open PR as of 2026-12-04. The
evidence is in [`research/feature_catalogue.md`](research/feature_catalogue.md).

## Repository layout

```
src/hallmark/
  cli.py              command line (hallmark ...)
  config.py           run config and path layout
  models.py           RepoProfile, FeatureIdea, TaskDraft, ValidationResult
  llm/                claude-code, anthropic, replay and fake backends + record/replay cache
  stages/             ingest, ideate, novelty, taxonomy, diversity, implement, specify
  prompts/            prompt templates for each model stage
  packaging/          TaskDraft -> Harbor task directory
  validation/         lint, Harbor nop/oracle runs, F2P isolation, tamper probes, mutation, report
repos/click.toml      starter-repo profile (pinned commit, test command, avoid list)
templates/python/     Dockerfile, solve.sh and test.sh templates
tasks/                generated Harbor task packages
runs/<run_id>/        per-run state, logs and LLM cache (replayable)
evidence/             VALIDATION.md, TAMPER.md and validation_matrix.json
.github/workflows/    CI: pipeline tests, re-package check, harbor lint
research/             feature catalogue, Harbor notes, landscape
docs/                 technical explanation, demo script, deck
tests_pipeline/       tests for the pipeline itself (pytest)
```

## Validation evidence

| What | Where |
|---|---|
| Summary table and per-task gate checklist | `evidence/VALIDATION.md` |
| Tamper probes, before and after the verifier hardening | `evidence/TAMPER.md` |
| Machine-readable results | `evidence/validation_matrix.json` |
| Harbor job outputs (rewards, grading.json, test logs) | `jobs/` (created locally when you run Harbor) |
| Mutation results per task | `runs/<run_id>/work/validate/<task_id>/mutation/mutation.json` (local, gitignored), summarised by operator in `validation_matrix.json` |
| Model calls, tokens and cost per stage | `runs/<run_id>/run_log.jsonl`, `runs/<run_id>/generation_summary.json` |
| Pipeline self-tests | `pytest` (runs `tests_pipeline/`); on every push in [CI](.github/workflows/ci.yml) |

## Models and tools used

As the hackathon rules require, we declare:

- **In the pipeline:** Claude Opus 5.5 and Claude Sonnet 5.5, called through
  the Claude Code CLI in headless mode (`claude -p`), with the Anthropic API as
  an alternative backend. Models are chosen per stage. In run `click-851-v1`,
  Opus 5.5 handled implement and specify, and Sonnet 5.5 handled ideate and
  review.
- **While building:** the pipeline code, research and documentation were
  written with Claude Code as a coding assistant, then reviewed by us.
- **Other tools:** Harbor 0.25, Docker, pytest, git, and the GitHub CLI (for
  the novelty search).

## License

- Hallmark's own code is MIT licensed (see `LICENSE`).
- The generated tasks are derived from
  [pallets/click](https://github.com/pallets/click), which is BSD-3-Clause.
  Each task records the upstream repo, commit and license in
  `task.toml [metadata]`.
