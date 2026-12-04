# TaskFoundry: technical explanation (draft)

Status: first draft by Atlas. Sections marked `TODO(lead)` need numbers or
decisions from the finished pipeline. Track: Innodata AI Hackathon, Track 1
"Coding Task Factory".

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

The pipeline is the `taskfoundry` Python package. It runs six stages:

```
ideate -> implement -> specify -> package -> validate -> report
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
6. **Report.** We write per-task evidence and a summary table.

TODO(lead): add the architecture diagram and the module map
(`src/taskfoundry/...`).

## 3. Key design decisions

| Decision | Choice | Reasoning |
|---|---|---|
| Starter repo | `pallets/click` at `cf19179e…` (8.5.1) | Pure Python. Full suite (2,434 tests) runs in about 5 s in `python:3.12-slim`. Large public API with distinct subsystems (types, files, testing, help, errors). |
| Verifier mode | Harbor `shared` | The tests must see the repository the agent edited, as in SWE-bench. Harbor's linter flags shared mode by default, so we suppress that one rule in `[metadata.harbor.lint]` with this justification. |
| Reward | 0.0 if any pass-to-pass test fails, otherwise passed F2P / total F2P | The participant guide's rule. It allows partial credit but makes regressions fatal. |
| Reward file | `reward.txt` (one float) plus a separate details file | Harbor prefers `reward.json` when both exist. Several JSON keys would change how metrics are aggregated. |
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

TODO(lead): final five tasks, with a variation matrix showing files touched,
API delta, test count and patch size.

## 6. Validation strategy

Each task must pass all of these gates. The evidence goes in `evidence/`.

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
4. **Mutation testing.**
   - We generate deliberately broken variants of the reference patch, for
     example a removed branch, an inverted condition, a dropped error, or a
     changed default.
   - Most mutants must score below 1.0. Surviving mutants show where a test is
     missing.
   - TODO(lead): mutant count, kill rate per task.
5. **Spec–test alignment.**
   - Every identifier, error message and edge case asserted in the tests must
     appear in `instruction.md`.
   - The instruction must not name test files or reveal the implementation.
   - We check this with an automated extraction-and-match pass, plus a model
     review. SWE-bench Verified needed human annotators for the same problem.
6. **Novelty check.** At generation time, every new public identifier is
   searched for:
   - on the base commit and on the default branch
   - in open and closed PRs
   - in issues closed as implemented
   We record the requesting issue, if any. Ideas with a public, unmerged
   implementation (for example a closed AI-generated PR) are flagged.

We also run `harbor lint`. The target is zero findings apart from the one
documented `shared-verifier` suppression.

TODO(lead): results table, with one row per task: nop, oracle ×3, F2P
isolation, mutation kill %, alignment, novelty, lint.

## 7. Reused components

- **Harbor 0.25** (task format, docker environment, oracle and nop agents,
  verifier, `harbor lint`).
- **The click test suite and pytest.** Pass-to-pass tests are click's own
  existing tests, or the subset relevant to the touched modules.
  TODO(lead): state which.
- **SWE-bench conventions:** fail-to-pass and pass-to-pass grading.
- Model backends: TODO(lead): exact model ids and versions used for each stage.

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
  sidecar image and kernel support. TODO(lead): state whether we used it or
  relied on offline-by-construction tests.
- **One repository shipped.** The factory is repo-agnostic by design (repo
  profiles), but we validated it end to end on click only. TODO(lead): mention
  any dry run on a second repo.
- **Windows hosts.** Harbor normalises line endings only for script files, so
  patch files must be stored with LF endings. We handle this, but other
  pipelines built on Harbor may hit it.

## 9. How to reproduce

TODO(lead): one-command reproduction (`taskfoundry run --repo click --count 5
--backend replay`), the expected outputs, and where the evidence is written.
