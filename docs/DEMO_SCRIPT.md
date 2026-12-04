# Demo video script (4–5 minutes)

Presenter: Manav Sinh. Recording is a terminal in the repo root plus an
editor.

**Before recording:**

- Run the full pipeline once, so `tasks/`, `runs/click-851-v1/` and
  `evidence/` are populated and the Docker images are built. Live Harbor runs
  then take tens of seconds rather than minutes.
- Use a large terminal font, a dark theme, and a window about 120 columns wide.
- Keep the editor open on the repo.

**Task used below:** `<TASK>` = `click-atomic-file-skip-unchanged`. It has
already scored nop 0.0 and oracle 1.0 under Harbor. Any of the five tasks
works.

---

## 0:00–0:25 Introduction

**Show:** the README title on GitHub, or the README in the editor.

> "Hi, I'm Manav, and this is Hallmark, my entry for Track 1, Coding Task
> Factory. Hallmark takes any repository at a pinned commit and produces
> Harbor tasks that ask an agent to build a *new* feature. Every task arrives
> with proof that it is valid. I'll show you the factory, one task it made,
> and the evidence."

## 0:25–1:15 The factory

**Show:** the mermaid diagram in the README. Then run:

```bash
cat repos/click.toml
hallmark --help
```

> "A repo is described by one small profile: URL, the exact commit, the test
> command, and a list of things to avoid. That list covers features other
> teams are already building, and click's parser, which upstream is
> rewriting. The pipeline has six stages: ingest, ideate, implement, specify,
> package, validate. Each one writes to a run folder, so any stage can be
> re-run or resumed."

**Show:** `runs/click-851-v1/ideas/rejected.json` (scroll briefly) and
`runs/click-851-v1/ideas/ideas.json`.

> "Ideation is gated. An idea is rejected if it's a bug fix, if it repeats a
> feature axis we already have, or if its new public names already exist on
> click's main branch or in an open pull request. These are the five that
> survived, each on a different axis: types, file I/O, the testing API,
> context settings, and help text."

## 1:15–2:05 One task, opened

```bash
ls -R tasks/<TASK> | head -30
cat tasks/<TASK>/task.toml
```

> "This is a standard Harbor task. The commit is pinned in the metadata
> together with the upstream repo and its license."

**Show:** `tasks/<TASK>/instruction.md` in the editor, and scroll through it.

> "This is what the agent reads. It is written like a feature request: the
> new API, exact error messages, and edge cases. It never mentions the tests.
> A reviewer stage checks that every behaviour the tests assert is described
> here, so the agent is never graded on something it wasn't told."

**Show:** `tasks/<TASK>/tests/test.sh` (just the reward lines), and
`tests/fail_to_pass.json`.

> "Scoring follows the hackathon rule. If any existing click test breaks, the
> reward is zero. Otherwise the reward is the share of new feature tests that
> pass."

## 2:05–3:15 Live proof: nop and oracle

```bash
harbor run -p tasks/<TASK> -a nop -k 1 -o jobs/demo -y
```

> "First, the nop agent, which does nothing. The repo is unchanged, so the
> feature tests must fail…"

**Show:** the reward of **0.0** in the output. Then:

```bash
cat jobs/demo/*/*/verifier/grading.json | head -40
```

> "…and the grading file shows why. Each new test fails, and all of click's
> existing tests still pass, so this is a genuine zero, not a crash."

```bash
harbor run -p tasks/<TASK> -a oracle -k 1 -o jobs/demo -y
```

> "Now the oracle, which applies our reference solution. Reward 1.0. During
> validation we run it three times to make sure it isn't flaky."

**Show:** **1.0** in the output.

## 3:15–4:10 The evidence

**Show:** `evidence/VALIDATION.md` rendered (GitHub or the editor's preview).

> "This is the report the pipeline writes for all five tasks. Beyond nop and
> oracle, it checks that each feature test fails on its own at the base
> commit, not just as a group. It also runs mutation testing: we break the
> reference solution in small ways, by flipping a comparison, deleting a
> call, or dropping a hunk, and check that the tests catch it."

**Show:** the per-task mutation line ("mutation by operator …"). Optionally:

```bash
python -c "import json;d=json.load(open('evidence/validation_matrix.json'));[print(t['task_id'],t['mutation_killed'],'/',t['mutation_total']) for t in d['tasks']]"
```

> "Here, 61 out of 79 mutants are caught. Every one that survives is
> listed with a verdict. Seventeen only remove a docstring, a type annotation
> or a repeated check, so nothing a user can observe changes, and each says
> why. That leaves one open, out of 62 that matter."

**Show:** the "tamper probes" column, then `evidence/TAMPER.md`.

> "We also attack our own verifier. Seven probes act like a reward-hacking
> agent: a conftest hook that turns failures into passes, a plugin slipped in
> through the test config, a fake pytest, a process that keeps writing a
> perfect reward. Against a plain 'copy the tests and run pytest' verifier,
> six of the seven earn full marks. Ours restores the tests and config from a
> snapshot before grading, so all 35 probe runs score zero."

## 4:10–4:40 Reproducible without a key

```bash
hallmark run --run-id click-851-v1 --backend replay
```

**Show:** the first log lines. You can stop it after the ideate and implement
stages start, which shows they are served from cache.

> "Every model response is recorded. Replay mode re-runs the whole pipeline
> from those recordings with no API key, so judges get the same tasks we got.
> The whole live run cost $7.00 in model calls, about $1.40 per task, and every call is logged per stage."

## 4:40–5:00 Close

**Show:** the README's task list, then the repo URL.

> "To sum up: five new-feature tasks for click, each on a different axis, each
> checked for novelty against upstream, and each proven with nop, oracle,
> isolation, tamper and mutation checks. The factory itself is repo-agnostic: a new
> repo needs only a new profile. The code is at
> github.com/manav-Mnv/hallmark-tasks. Thanks for watching."

---

**Recording tips:**

- If a Harbor run is slow on camera, cut the wait in editing. Don't fake the
  output.
- Keep `evidence/VALIDATION.md` and the editor tabs open beforehand to avoid
  dead air.
