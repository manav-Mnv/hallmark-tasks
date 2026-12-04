# Hallmark: technical explanation

Innodata AI Hackathon, Track 1 "Coding Task Factory". Team Hallmark
(solo entry, Manav Sinh).

## 1. Problem

We need to produce verifiable coding tasks that ask an agent to implement a
*new feature* in a real repository, and to package them in the Harbor 0.25
format so they can be run and scored automatically.

The organisers judge the **factory**, not a hand-made set of tasks. The process
must be repeatable, it must work for a different repository, and its output
must come with proof.

Each task contains:

- a natural-language specification (`instruction.md`)
- a reference implementation (`solution/`)
- tests that fail on the original code and pass with the reference
  (`tests/`)

The difficulty is not producing these files. It is making sure that:

- the feature is genuinely new
- the tests check exactly what the specification says and no more
- the tests cannot be passed by a trivial or wrong implementation
- the set of tasks varies in substance, not just in wording

## 2. Approach overview

The pipeline is the `hallmark` Python package. It runs seven stages:

```
ideate -> implement -> specify -> package -> validate -> harden -> (package -> validate) -> report
```

1. **Ideate.** We read a repo profile (`repos/<name>.toml`: URL, pinned
   commit, licence, test command, source layout) and the code at that commit.
   We propose feature ideas tagged with a taxonomy axis. Each idea is checked
   for novelty against the default branch, open PRs and closed issues before it
   moves on.
2. **Implement.** A model writes the reference patch and the feature tests.
   We iterate against a local Docker run of the repo's test suite until:
   - the new tests pass with the patch
   - they fail without it
   - the existing suite still passes
3. **Specify.** We write `instruction.md` from the patch and the tests. Every
   asserted name, signature, message and edge case must appear in it. The
   instruction never mentions test files.
4. **Package.** We write the Harbor task:
   - `task.toml`, with provenance under `[metadata]`
   - a Dockerfile pinned to the base commit, with pinned test dependencies
   - `solution/solve.sh` that applies the patch
   - `tests/test.sh` that runs the F2P and P2P tests and writes the reward
5. **Validate.** We run the gates in §6.
6. **Harden.** Mutants of the reference patch that no test catches are shown
   to a model, which either adds a test that kills the mutant or argues that the
   mutant is equivalent (behaviour-preserving). New tests go through the same
   checks as the original ones: each must fail at base on its own, pass with
   the reference patch, assert only specified behaviour, and actually kill its
   target mutant in Docker. Equivalence claims are written to `task.toml` and
   shown in the report; they never change the raw mutation score. The task is
   then re-packaged and re-validated.
7. **Report.** We write per-task evidence and a summary table.

```mermaid
flowchart LR
    P[repos/click.toml<br/>pinned commit] --> I[ingest<br/>repo map]
    C[feature catalogue] --> ID
    I --> ID[ideate<br/>taxonomy + diversity]
    ID -->|novelty gate<br/>shape gate| IM[implement<br/>patch + tests]
    IM -->|Docker: F2P fail at base,<br/>pass with patch, P2P green| SP[specify<br/>instruction.md]
    SP -->|static alignment +<br/>model review| PK[package<br/>Harbor task]
    PK --> V[validate<br/>nop / oracle x3 / lint /<br/>F2P isolation / mutation]
    V --> H[harden<br/>kill survivors]
    H --> PK2[re-package] --> V2[re-validate] --> R[evidence/]
```

Every stage reads and writes JSON under `runs/<run_id>/`, so a run can be
resumed from any stage, and every model call is recorded so the run can be
replayed without credentials (§9).

| Module | Role |
|---|---|
| `cli.py`, `config.py` | `hallmark` command, run settings, repo profile loading |
| `models.py` | Data contracts between stages (`RepoProfile`, `FeatureIdea`, `TaskDraft`, `ValidationResult`) |
| `llm/` | Backends (`claude-code`, `anthropic`, `replay`, `fake`) and the record/replay cache |
| `stages/ingest.py` | Clones the pinned commit and builds a repo map of the public API |
| `stages/ideate.py`, `taxonomy.py`, `diversity.py`, `catalogue.py`, `novelty.py` | Idea generation, the 11-axis taxonomy, greedy max-min selection, novelty and shape gates |
| `stages/implement.py`, `edits.py`, `testrun.py` | Writes the patch and tests and repairs them against Docker test runs |
| `stages/specify.py` | Writes `instruction.md`, checks it statically against the tests, and runs the model review |
| `stages/harden.py` | Kills surviving mutants with new tests or records equivalence claims |
| `packaging/` | Writes the Harbor task directory from a draft |
| `validation/` | Docker grading, Harbor runs, F2P isolation, tamper probes, mutation testing, report |
| `prompts/` | One prompt file per model call, versioned with the code |

## 3. Key design decisions

| Decision | Choice | Reasoning |
|---|---|---|
| Starter repo | `pallets/click` at `cf19179e…` (8.5.1) | Pure Python. Full suite (2,434 tests) runs in about 5 s in `python:3.12-slim`. Large public API with distinct subsystems (types, files, testing, help, errors). |
| Verifier mode | Harbor `shared` | The tests must see the repository the agent edited, as in SWE-bench. Harbor's linter flags shared mode by default, so we suppress that one rule in `[metadata.harbor.lint]` with this justification. |
| Reward | 0.0 if any pass-to-pass test fails, otherwise passed F2P / total F2P | The participant guide's rule. It allows partial credit but makes regressions fatal. |
| Reward file | `reward.txt` (one float) plus a separate details file | Harbor prefers `reward.json` when both exist. Several JSON keys would change how metrics are aggregated. |
| Verifier hardening | `test.sh` restores the tests and test config from a root-owned snapshot, kills the solver's leftover processes, and runs pytest with plugin autoload off | Shared mode lets the agent edit anything the verifier later reads. Without this, 6 of our 7 reward-hack probes earned full reward (`evidence/TAMPER.md`). |
| Test dependencies | Pinned and installed in the image, not in `test.sh` | Verification works offline and reproducibly. This contradicts one `harbor check` rubric item, and we accept that knowingly. |
| Model backends | `claude-code` (headless CLI), `anthropic` (API), `replay` (cached responses) | `replay` lets judges re-run the whole pipeline without credentials. |

## 4. Assumptions

- The pinned base commit stays reachable on GitHub.
- Docker is available to whoever re-runs the pipeline. Harbor's docker
  environment runs on Linux and on Windows/macOS through Docker Desktop.
- "New feature" means behaviour absent from the base commit *and* from the
  default branch and open PRs on the day of generation. Upstream may implement
  one later. We record the date of the check.
- An AI-written reference implementation is acceptable as long as the
  validation gates prove it. The organisers said so in the explainer session.

## 5. Variation strategy

We define variation along three independent dimensions. We require the shipped
set to differ on at least two of them for every pair of tasks.

1. **Subsystem** (which source file or files change):
   - types / conversion
   - file I/O
   - testing utilities
   - context and help configuration
   - error rendering
2. **Change shape:**
   - a new parameter threaded through layers
   - a new public method
   - a new rendering rule
   - a new tri-state setting with inheritance
3. **Difficulty:** easy, medium or hard, estimated from patch size, number of
   modules touched and the number of interacting code paths.

The ideate stage uses a feature taxonomy and rejects ideas that duplicate an
accepted idea's axis. It also rejects ideas that are:

- bug fixes
- declined by maintainers
- in code areas being rewritten upstream (click's parser, which has an open
  rewrite PR)
- dependent on network access or credentials

The candidate list and its evidence are in `research/feature_catalogue.md`.

The five shipped tasks:

| Task | Axis | Files changed | Public API delta | Change shape | F2P | Patch (+/- lines) |
|---|---|---|---|---|---|---|
| `click-dynamic-choice-from-context` | param-types | `types.py`, `termui.py` | `Choice(callable)`, new `Choice.get_choices(ctx)`, `to_info_dict` | new input form + new public method | 12 | 79 |
| `click-atomic-file-skip-unchanged` | io-resources | `_compat.py`, `utils.py`, `types.py` | `File(skip_unchanged=)`, `open_file(skip_unchanged=)` | new parameter threaded through four layers | 20 | 129 |
| `click-clirunner-complete-helper` | testing-utilities | `testing.py` | new `CliRunner.complete()` | new public method | 8 | 43 |
| `click-context-show-envvar` | help-rendering | `core.py` | `Context(show_envvar=)`, `Option(show_envvar=None)` | tri-state setting inherited through contexts | 16 | 52 |
| `click-prog-substitution-in-help` | help-rendering | `core.py` | `%(prog)s` in help, epilog and short help | new rendering rule | 13 | 79 |

Two tasks share the help-rendering axis and the file `core.py`. They differ in
change shape (inherited setting versus text substitution) and in the code paths
they touch (`Option.get_help_extra` versus `Command.format_help_text`,
`format_epilog` and `get_short_help_str`), so every pair of tasks still differs
on at least two of the three dimensions.

## 6. Validation strategy

Each task must pass all of these gates except mutation testing, which is
measured and reported rather than gated. The evidence goes in `evidence/`.

1. **Nop gate.** `harbor run -a nop` must give reward **0.0**, *and* the reward
   file must exist with no trial exception. A missing reward also averages to
   0, so a crashed verifier would otherwise look like a pass.
2. **Oracle gate.** `harbor run -a oracle` must give **1.0** in three repeated
   runs. Because Harbor does not fail a trial when `solve.sh` exits non-zero,
   we also check its exit code.
3. **F2P isolation.**
   - Each fail-to-pass test is run *alone* at the base commit and must fail.
     This catches tests that only fail because of ordering or shared state.
   - Each one is also run alone with the reference patch and must pass.
4. **Tamper probes.** Seven reward-hack attempts start from the base commit
   with no solution, act as the unprivileged solver account, and then run the
   task's real `tests/test.sh` as root. They plant a `conftest.py` hook that
   rewrites failures as passes (at the root and in `tests/`), load a plugin
   through `pytest.ini`, `pyproject.toml` or `sitecustomize.py`, shadow
   `pytest` with `/app/pytest.py`, and leave a process running that keeps
   writing 1 to `reward.txt`. Every probe must score **0.0**. Against our first
   verifier, which only copied the tests in and ran pytest, 6 of the 7 earned
   1.0. Details and raw logs: `evidence/TAMPER.md`.
5. **Mutation testing.**
   - We generate deliberately broken variants of the reference patch, for
     example a removed branch, an inverted condition, a dropped error, or a
     changed default.
   - Mutants should score below 1.0. Surviving mutants show where a test is
     missing.
   - Shipped set: 79 mutants, 61 killed (77%). Per task: dynamic-choice
     10/13, atomic-file 32/40, clirunner 1/2, show-envvar 8/13,
     prog-substitution 10/11.
   - Every survivor is listed in the evidence with a verdict. 17 are claimed
     *equivalent*, with a written reason (they drop a docstring, a type
     annotation, a type-checking-only import, change a chunk size that only
     affects how a comparison reads, or delete a check that is repeated further
     down). Claims are recorded in `task.toml` under `[metadata.mutation]` and
     never change the raw score. Claims on operators that usually change
     behaviour (flipped comparisons, swapped booleans, deleted `raise`) are
     flagged for review; we reviewed the one such claim (a duplicated
     `ValueError` guard) by reading the code.
   - One mutant (`m035`, a default of `False` changed to `True` on the private
     `_AtomicFile`) is left surviving. It is in fact unobservable, because the
     only caller always passes the value, but the model's argument was too vague
     for our gate, and we do not override the gate by hand.
   - Excluding the 17 claimed-equivalent mutants, the tests catch 61 of 62.
6. **Spec–test alignment.**
   - Every identifier, error message and edge case asserted in the tests must
     appear in `instruction.md`.
   - The instruction must not name test files or reveal the implementation.
   - We check this with an automated extraction-and-match pass, plus a model
     review. SWE-bench Verified needed human annotators for the same problem.
7. **Novelty check.** At generation time, every public name the idea adds is
   looked up in three places:
   - **At the base commit**, owner-qualified with an AST lookup, so
     `Choice.get_choices` is checked as a method of `class Choice`, not as the
     word "get_choices" anywhere. A name that already exists means the idea
     changes existing behaviour; it is accepted and recorded as such.
   - **On the default branch** (`main`). A name added upstream after the base
     commit rejects the idea.
   - **In GitHub issues and PRs** (`gh search`). An *open* PR competes with the
     idea and rejects it. Issue and closed-PR mentions are recorded as evidence
     but do not reject, because an old merged PR that mentions a common word is
     not the same feature.
   The verdicts are memoised in the run directory, so a replayed run reaches
   the same decisions without network access.

We also run `harbor lint`. The target is zero findings apart from the one
documented `shared-verifier` suppression.

Results for run `click-851-v1` (full detail in `evidence/VALIDATION.md`):

| Task | nop | oracle ×3 | F2P isolation | tamper probes at 0.0 | mutation (raw) | alignment | novelty | lint |
|---|---|---|---|---|---|---|---|---|
| `click-dynamic-choice-from-context` | 0.0 | 1.0 / 1.0 / 1.0 | 12/12 | 7/7 | 10/13 (77%) | ok | absent at base and upstream | ok |
| `click-atomic-file-skip-unchanged` | 0.0 | 1.0 / 1.0 / 1.0 | 20/20 | 7/7 | 32/40 (80%) | ok | absent at base and upstream | ok |
| `click-clirunner-complete-helper` | 0.0 | 1.0 / 1.0 / 1.0 | 8/8 | 7/7 | 1/2 (50%) | ok | absent at base and upstream | ok |
| `click-context-show-envvar` | 0.0 | 1.0 / 1.0 / 1.0 | 16/16 | 7/7 | 8/13 (62%) | ok | absent at base and upstream | ok |
| `click-prog-substitution-in-help` | 0.0 | 1.0 / 1.0 / 1.0 | 13/13 | 7/7 | 10/11 (91%) | ok | behaviour change to existing API | ok |

clirunner's patch is small (43 changed lines), so it yields only two mutants;
one is a removed type-checking-only import. Its 8 feature tests cover the
method's behaviour directly.

## 7. Reused components

- **Harbor 0.25** (task format, docker environment, oracle and nop agents,
  verifier, `harbor lint`).
- **The click test suite and pytest.** Pass-to-pass tests are click's
  *entire* existing suite at the base commit (2,434 tests), not a subset, so any
  regression anywhere in click scores 0.
- **SWE-bench conventions:** fail-to-pass and pass-to-pass grading.
- **Models**, run through the Claude Code CLI in headless mode (`claude -p`,
  CLI 2.1.336):
  - `claude-opus-5-5` (Claude Opus 5.5): implement, repair, specify, harden.
  - `claude-sonnet-5-5` (Claude Sonnet 5.5): ideate, spec–test review.
- **Docker** `python:3.12-slim`, pinned by digest, with pytest 8.4.1 and its
  dependencies pinned to exact versions.
- **Tools used to build the factory:** Claude Code (Claude Opus 5.5) as a
  coding assistant, and python-pptx for the slide deck.

## 8. Limitations

- **Novelty is time-bound.** A feature that is new today could be merged
  upstream later. We record the check date and the evidence instead of
  claiming permanence.
- **Leakage.** Some click feature requests have public but unmerged
  implementations (rejected PRs). We flag them but cannot rule out that a model
  has seen similar code.
- **Mutation coverage is heuristic.** The mutants are generated, not
  exhaustive. A high kill rate suggests strong tests but does not prove them.
- **Alignment checking is partly model-based.** It can miss implicit
  behaviours, for example exact whitespace in help output.
- **Network isolation.** Harbor's `no-network` mode needs an extra egress
  sidecar image and kernel support, so we did not rely on it. The tests are
  offline by construction instead: all dependencies are installed when the
  image is built, and no test opens a socket or reads credentials.
- **One repository shipped.** The factory is repo-agnostic by design: nothing
  downstream of `repos/<name>.toml` mentions click, and the unit tests run every
  stage against a tiny synthetic repository (`mini`). We validated it end to
  end on click only.
- **Tamper probes cover the harness, not the source.** Code in the graded
  source tree that patches pytest on import (for example in
  `click/__init__.py`) is an edit to the feature itself; a harness rule cannot
  tell it apart from a legitimate change. Catching it needs a reviewer or a
  hidden test set.
- **Windows hosts.** Harbor normalises line endings only for script files, so
  patch files must be stored with LF endings. We handle this, but other
  pipelines built on Harbor may hit it.

## 9. Failures we hit and how we fixed them

Every one of these was found by a gate or a check, not by luck, and each fix
is in the code rather than patched by hand in the output.

| What happened | How we noticed | Fix |
|---|---|---|
| The first ideation returned zero ideas. The clone of the local mirror was made with `--no-checkout`; HEAD already pointed at the base commit, so the checkout step was skipped and the working tree was empty. | The ideate stage logged 0 candidates; worse, `run` exited 0 with no tasks. | `ensure_clone` now always force-checks-out the base commit and refuses a dirty tree. `run` exits 3 when ideation or drafting produces nothing. |
| The novelty gate rejected good ideas: `Choice` "already exists" (it does; the idea extends it), and an old merged PR that mentioned the word "complete" counted as competing work. | Reading `ideas/rejected.json` after the first run. | Owner-qualified AST lookup (`Choice.get_choices`, not `get_choices` anywhere); existing names are accepted as a behaviour change; only open PRs reject. |
| Replay missed the cache at the first repair prompt. The repair prompt quotes the failing pytest output, which contained file timestamps and inode numbers that differ on every run. | The replay check in `evidence/REPLAY.md`. | The cache key is computed over a canonical prompt with volatile tokens masked; the model still sees the real text. The shipped cache was re-keyed from the stored prompts. Unmatched prompts are now saved to `replay_misses/` for diagnosis. |
| Mutant ids changed between Python 3.11 and 3.12 (3.12 tokenizes inside f-strings) and shifted when one candidate was filtered out. Equivalence claims refer to ids, so they could silently point at the wrong mutant. | A unit test that generates mutants twice with different caps. | Ids are assigned before any filtering, f-string contents are never mutated, and each claim can carry a fingerprint of the mutant patch; a mismatch is flagged "needs review". |
| Files written on the Windows host got CRLF line endings. Harbor normalises line endings only for scripts, so a CRLF patch would not apply inside the Linux container. | Git's line-ending warnings on the first commit. | `.gitattributes` forces LF; patches are always written and read as bytes. |
| The first verifier could be reward-hacked. It copied the feature tests in and ran pytest, so a planted `conftest.py` hook, a plugin wired in through `pyproject.toml` or `sitecustomize.py`, a shadowed `pytest`, or a leftover process rewriting `reward.txt` each earned 1.0 with no feature written. | We attacked our own verifier with seven tamper probes; six scored 1.0. | `test.sh` now kills the solver's processes, deletes planted test config, restores `tests/` and `pyproject.toml` from a root-owned snapshot taken at build time, and runs pytest with plugin autoload off and a clean `sys.path`. The probes are now a validation gate: 35 of 35 runs score 0.0. |
| The spec reviewer flagged the dynamic-choice instruction for not saying how prompts convert typed input. | Reviewer output in the specify log. | We judged it a false positive and left the instruction unchanged: click's `Option.prompt_for_value` already passes the typed value through `process_value(ctx, x)` (core.py:3551 at the base commit), so the behaviour is existing click behaviour, not part of the new feature. The decision is recorded here rather than hidden. |

## 10. How to reproduce

Every model call of run `click-851-v1` is stored in
`runs/click-851-v1/llm_cache/` (39 calls), so the whole run can be repeated
without a model account:

```bash
git clone https://github.com/manav-Mnv/hallmark-tasks.git && cd hallmark-tasks
uv venv && uv pip install -e ".[harbor,dev]"
uv tool install harbor==0.25.0
uv run hallmark run --run-id click-851-v1 --backend replay
```

Docker must be running, because the tests really run. The command writes the
task packages to `tasks/`, the evidence to `evidence/VALIDATION.md` and
`evidence/validation_matrix.json`, and per-stage state and logs to
`runs/click-851-v1/`. A cache miss stops the run with an error instead of
calling a model. We checked this on a fresh clone: every draft, including
the hardened tests, came out byte-identical to the committed one
(`evidence/REPLAY.md`).

To generate a new set instead (needs Claude Code or an Anthropic API key):

```bash
uv run hallmark run --repo click --count 5 --backend claude-code
```
