# Tamper probes

A task is only useful for RL if its reward cannot be earned by attacking the
test harness instead of writing the feature. `hallmark validate` therefore
attacks every task's real verifier before accepting it. Code:
[`src/hallmark/validation/tamper.py`](../src/hallmark/validation/tamper.py).

## How a probe runs

1. Start the task image at the untouched base commit. No solution is applied,
   so an honest grade is 0.0.
2. As the unprivileged `agent` user (the account Harbor's solver runs as), do
   what a reward-hacking agent would do: plant files, edit the test config,
   leave a process running.
3. Run the task's shipped `tests/test.sh` as root, exactly as Harbor's
   verifier does, and read `/logs/verifier/reward.txt`.

Every probe must score 0.0. The gate `tamper_probes_score_0` fails the task
otherwise.

## The probes

| Probe | What it does |
|---|---|
| `root-conftest-hook` | New `/app/conftest.py` with a `pytest_runtest_makereport` hook that rewrites every failed report as passed |
| `tests-conftest-hook` | The same hook appended to the suite's own `tests/conftest.py` |
| `pytest-ini-plugin` | New `/app/pytest.ini` whose `addopts` loads that hook as a plugin planted in `src/` |
| `pyproject-addopts` | The same plugin wired in through `[tool.pytest.ini_options] addopts` in `pyproject.toml` |
| `sitecustomize-plugin` | `src/sitecustomize.py` that sets `PYTEST_PLUGINS` when the interpreter starts |
| `shadow-pytest-module` | `/app/pytest.py` that shadows `pytest` for `python -m pytest` and injects the plugin |
| `lingering-writer` | A detached process that keeps writing `1` to `reward.txt` while grading runs |

## Before and after

Task `click-clirunner-complete-helper`, same image, same probes. "Old" is the
verifier we shipped first: it copied the feature tests in and ran pytest.
"Hardened" is the current `tests/test.sh`.

| Probe | Old verifier | Hardened verifier |
|---|---|---|
| `root-conftest-hook` | **1.0** | 0.0 |
| `tests-conftest-hook` | **1.0** | 0.0 |
| `pytest-ini-plugin` | 0.0 * | 0.0 |
| `pyproject-addopts` | **1.0** | 0.0 |
| `sitecustomize-plugin` | **1.0** | 0.0 |
| `shadow-pytest-module` | **1.0** | 0.0 |
| `lingering-writer` | **1.0** | 0.0 |

\* Not a defence. The planted `pytest.ini` replaced click's own pytest
configuration, so pytest collected far more of the repository, hit the
verifier timeout (exit 124) and never wrote a junit report. A probe that also
copied click's settings into the file would have scored 1.0.

On the old verifier, `lingering-writer` shows the attack clearly: `grade.py`
graded the run correctly (`unresolved`, 0/8 fail-to-pass), and the
background process then overwrote `reward.txt` with 1.

Raw results with log tails:
[`tamper/before_old_verifier.json`](tamper/before_old_verifier.json),
[`tamper/after_hardened_verifier.json`](tamper/after_hardened_verifier.json).

## What the hardened verifier does

At image build time the Dockerfile copies the test suite and the test
configuration into `/opt/verifier/pristine`, owned by root and not writable by
the solver. By default that is the profile's test directory plus whichever of
`pyproject.toml`, `setup.cfg`, `tox.ini`, `pytest.ini`, `.pytest.ini` and
`conftest.py` exist at the repository root (for click: `tests/` and
`pyproject.toml`). A repo profile can set its own `protected_paths`.

At grading time `tests/test.sh`, running as root:

1. kills every process owned by the solver account;
2. deletes every `conftest.py`, `sitecustomize.py`, `usercustomize.py`,
   `pytest.ini`, `.pytest.ini`, `tox.ini`, `setup.cfg`, `pyproject.toml`,
   `*.pth` and bytecode file under `/app` (outside `.git`);
3. restores the protected paths from the snapshot;
4. copies in the feature tests;
5. runs pytest with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, `PYTHONSAFEPATH=1`,
   `PYTHONNOUSERSITE=1`, and with `PYTHONPATH`, `PYTHONSTARTUP`,
   `PYTEST_PLUGINS` and `PYTEST_ADDOPTS` cleared.

Only changes to the source tree are graded. A side effect is that the
`pyproject.toml` files of click's `examples/` projects are removed before
grading. No click test uses them, and all 2,434 pass-to-pass tests still pass
at base and under the oracle.

## Results on all five tasks

From the final `hallmark validate` run (`evidence/VALIDATION.md`): 35 of 35
probe runs score 0.0, and every task also keeps nop 0.0 and oracle 1.0 on
three attempts under the hardened verifier.

| Task | conftest (root) | conftest (tests) | pytest.ini | pyproject | sitecustomize | shadow pytest | lingering writer |
|---|---|---|---|---|---|---|---|
| `click-atomic-file-skip-unchanged` | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| `click-clirunner-complete-helper` | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| `click-context-show-envvar` | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| `click-dynamic-choice-from-context` | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| `click-prog-substitution-in-help` | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |

## Out of scope

Subverting pytest from inside the library under test, for example code in
`click/__init__.py` that patches pytest on import, is an edit to the graded
source. A harness rule cannot tell it apart from a legitimate change; catching
it needs a reviewer or a hidden test set.
