# Harbor 0.25.0: verified format notes for Hallmark

Author: Atlas. Date: 2026-12-04.

**Source.** The `harbor` package installed by `uv tool install harbor==0.25.0`,
at `<uv tools dir>/harbor/Lib/site-packages/harbor`
(below: `harbor/`). Line numbers refer to that install, version 0.25.0. Where
we say "empirical", we ran `harbor lint` on a toy task (§8).

## 1. Task package layout

```
<task>/
  instruction.md          # prompt; leading canary comment lines are stripped (models/task/task.py strip_canary)
  task.toml
  environment/Dockerfile  # or docker-compose.yaml
  solution/solve.sh       # oracle entrypoint (models/task/paths.py)
  tests/test.sh           # verifier entrypoint; .sh preferred over .bat (models/task/paths.py)
  tests/...               # anything else; uploaded to /tests at verify time
```

- `.harborignore` filters which files are copied (`file_filter.py`).
- In **separate** verifier mode, a `Dockerfile` or `docker-compose.yaml` inside
  `tests/` makes the verifier environment "bundled"
  (`models/task/paths.py` 89–133). That does not matter for us, because we use
  shared mode.

## 2. `task.toml` schema (`models/task/config.py`)

`TaskConfig` (853–878) has these fields:

- `schema_version` (current is `"1.4"`)
- `task` (PackageInfo)
- `metadata` (free dict)
- `verifier`, `agent`, `environment`
- `solution` (its `env`)
- `source`
- `multi_step_reward_strategy`, `steps`, `artifacts`

There is no pydantic `model_config` forbidding extras. Unknown keys are
silently ignored at load time, but **`harbor lint` reports them as
`unknown-config-field`**.

| Table | Field | Default | Ref |
|---|---|---|---|
| `[verifier]` | `timeout_sec` | 600 | 580–633 |
| | `env`, `user` | — | |
| | `environment_mode` | shared (when unset) | `models/task/verifier_mode.py` 29–31 |
| | `environment` | — | Combined with shared mode, raises a validation error |
| | `collect` | — | |
| `[agent]` | `timeout_sec` | **None** (no limit) | 343 |
| | `user` | — | |
| `[environment]` | `build_timeout_sec` | 600 | 435+ |
| | `docker_image`, `os` (`linux`/`windows`), `cpus`, `memory_mb`, `storage_mb`, `gpus`, `env`, `workdir`, `healthcheck` | — | |
| | `network_mode` | `"public"` | 253 |
| | `allow_internet` | — | deprecated |

- `NetworkMode` values are `"no-network"`, `"public"` and `"allowlist"`
  (40–46).
- `[agent]` and `[verifier]` can override `network_mode` for their phase.

**Where our provenance keys go.** Put `base_commit`, `repo` and `license` under
`[metadata]`. Top-level keys are flagged by lint (empirical, §8).

```toml
schema_version = "1.4"

[metadata]
repo = "https://github.com/pallets/click"
base_commit = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
license = "BSD-3-Clause"

[metadata.harbor.lint]
ignore = ["shared-verifier"]   # deliberate: SWE-style tests must see the agent's edits

[verifier]
timeout_sec = 600

[agent]
timeout_sec = 1800             # TODO(lead): set explicitly; default is unlimited

[environment]
build_timeout_sec = 600
```

## 3. Verifier modes and container paths

- **Shared** (the default): tests run in the same container the agent used,
  after the agent phase.
- **Separate**: tests run in a fresh environment, which is the opposite of what
  we need.

Container paths (`models/trial/paths.py` 39–48):

| Path | Contents |
|---|---|
| `/tests` | `tests/` uploaded *after* the agent finishes (`verifier/verifier.py` 209–227). The agent never sees the tests. |
| `/solution` | `solution/` uploaded only for the oracle agent |
| `/logs/agent` | Agent logs. The oracle writes `oracle.txt` here. |
| `/logs/verifier` | `reward.txt` / `reward.json`, `test-stdout.txt` |
| `/logs/artifacts` | collected artifacts |

## 4. How the verifier runs and scores (`verifier/verifier.py`)

1. Deletes any stale reward files first (167–195).
2. Uploads `tests/` to `/tests`.
3. Runs `(/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1`
   (245–272).
   - **The exit code of test.sh is ignored.** Only the reward file counts.
   - On the host, stdout appears as `test-stdout.txt` (`models/trial/paths.py`
     around 260).
4. Reads the reward (299–308).
   - **`reward.json` takes priority over `reward.txt`.**
   - JSON values must be finite numbers.
   - If neither file exists, it raises `RewardFileNotFoundError`, and the trial
     records an exception.
5. Metrics (`metrics/base.py` 14–35):
   - A trial with no reward (None) counts as **0** in the mean.
   - With a single reward key the metric is `mean`. With several JSON keys,
     each key is reported separately.

**Consequence for us.** Write a single float to `/logs/verifier/reward.txt`.
Put per-test detail in a separate file (for example
`/logs/verifier/details.json`, which is not named `reward.json`), so extra keys
never change the metric.

The `test.sh` must:

- `cd` to the repo explicitly. It runs in the container WORKDIR, but do not
  rely on that.
- Run the F2P and P2P node ids with pytest, using `--junitxml` or the json
  report.
- Compute the reward: 0.0 if any P2P test fails, else passed F2P / total F2P.
- Always write `reward.txt`, even on a crash (use a `trap`).

## 5. Oracle and nop agents

- **oracle** (`agents/oracle.py` 82–159):
  - Uploads `solution/` to `/solution`.
  - Runs `solve.sh` with output to `/logs/agent/oracle.txt`, applying
    `[solution].env`.
  - **A non-zero solve.sh exit does not fail the trial.** It only writes
    `exit-code.txt`. A broken `git apply` therefore surfaces as reward 0 (or
    partial), not as an error.
  - `solve.sh` should use `set -euo pipefail`, and Sentinel should check
    `exit-code.txt`.
- **nop** (`agents/nop.py` 26–32): `run` does nothing. The verifier runs against
  the untouched base repo, so the expected reward is 0.0 because every F2P test
  fails.

**Trap.** A nop reward of 0.0 is also what you get when `test.sh` crashes
before writing a reward, since a missing reward counts as 0 in the mean.
Validation must check that the trial has no `exception_info` and that
`reward.txt` exists, not just the number.

## 6. Timeouts and network

**Timeouts** (`trial/trial.py` 1694–1731; verifier `wait_for` at 971–979):

- The agent timeout is None (unlimited) unless set.
- The verifier timeout comes from `verifier.timeout_sec` (default 600).
- Both are multiplied by `--timeout-multiplier`.

**Network** (`environments/docker/docker.py` 210–217, 981–1011, 1450–1471):

- `public` is the default and needs nothing extra.
- Any non-public mode (`no-network`, `allowlist`) starts an **egress-control
  sidecar**:
  - It is built `FROM gogost/gost:3.2.7-nightly…`, which is pulled from
    Docker Hub on first use.
  - It needs `NET_ADMIN` and a kernel nftables probe.
  - If the sidecar cannot be enabled, `_apply_network_policy` raises.
- Windows containers support only `public`.
- **Recommendation:** try `network_mode = "no-network"` on the verifier early
  on Docker Desktop (WSL2). If it fails, keep `public` and make the tests
  offline-by-construction: dependencies baked into the image, and no pip in
  `test.sh`. Document the choice.

## 7. Windows host gotchas

- **CRLF.** On a `win32` host, after upload, Harbor strips CR (with `sed`)
  only from `*.sh`, `*.py`, `*.ps1`, `*.cmd` and `*.bat`
  (`environments/docker/docker_unix.py` 183–196). **`.diff`, `.patch` and
  `.json` are not normalised.** A git checkout with `autocrlf=true` would
  corrupt `solution/*.diff`, and `git apply` would fail. Mitigations, in order
  of preference:
  1. Add `.gitattributes` with `* text=auto eol=lf` and `*.diff -text`.
  2. Embed the patch in `solve.sh` as a heredoc, since `.sh` files are
     normalised.
  3. Run `git apply --ignore-whitespace` as a fallback.
- The CLI uses `ProactorEventLoop` on win32. Subprocess-heavy plugins behave
  differently from Linux, so run `harbor run` from PowerShell or Git Bash, not
  WSL paths mixed with Windows paths.
- Use forward slashes or quoted paths for `-p`.

## 8. `harbor lint`

Rules live in `lint/models.py`. `DEFAULT_RULES` (27–42) includes:

- `shared-verifier`
- `unknown-config-field`
- `unpinned-python-dependency`
- `verifier-runtime-install`
- `verifier-network-download`
- `agent-image-test-leak`

`root-agent` and `unpinned-image` are not defaults.

Implementations (`lint/task.py`):

| Rule | Lines |
|---|---|
| unknown fields | 47–116 |
| shared-verifier | 277–281 |
| root-agent | 288–293 |
| unpinned packages | 382–398 |
| verifier install / download (separate mode only) | 444–491 |
| Dockerfile `COPY` of tests or solution | 493–531 |

- `cli/lint.py` **exits 1 if there are any findings** (around line 146).
- Per-task suppression is read from `[metadata.harbor.lint]` with `select`,
  `extend-select` and `ignore` (48–54).

**Empirical results** (toy task in the scratchpad, 2026-12-04):

| Input | Result |
|---|---|
| Default shared mode | `shared-verifier` finding, exit 1 |
| `[metadata.harbor.lint] ignore = ["shared-verifier"]` | suppressed |
| Top-level `base_commit = "…"` | `unknown-config-field` |
| Same key under `[metadata]` | clean |
| `RUN pip install pytest` | `unpinned-python-dependency`. Pin `pytest==X.Y.Z`. |
| `COPY tests/test.sh …` in Dockerfile | `agent-image-test-leak` |

Target: `harbor lint` gives 0 findings on every shipped task, with the single
documented `ignore`.

## 9. `harbor check`

- It is an **LLM review**, not a static check. It runs an agent (default
  `claude-code`, model `claude-sonnet-4-6`) in Docker against a rubric, so it
  needs an API key.
- Default rubric: `cli/quality_checker/default-rubric.toml`
  (`DEFAULT_RUBRIC_PATH`, `models.py:49`). Criteria:
  - `behavior_in_task_description`
  - `behavior_in_tests`
  - `informative_test_structure`
  - `anti_cheating_measures`
  - `structured_data_schema`
  - `pinned_dependencies`
  - `typos`
  - `tests_or_solution_in_image`
  - `test_deps_in_image`: says test deps "should be installed in the test.sh
    script instead"
  - `hardcoded_solution`
  - `file_reference_mentioned`
- **Conflict:** `test_deps_in_image` pushes pip installs into `test.sh`, which
  needs network at verify time. We deliberately bake pinned pytest into the
  image so verification is offline. Say so in the README and the technical
  explanation. Expect `check` to flag it.

## 10. `harbor run` flags we use

| Flag | Meaning |
|---|---|
| `-p <task_dir>` | task path |
| `-a nop` / `-a oracle` | agent |
| `-k <n>` | attempts |
| `-n <concurrency>` | concurrency |
| `-o <jobs_dir>` | output directory |
| `-e docker` | environment |
| `--force-build` | rebuild the image |
| `--timeout-multiplier` | scale timeouts |
| `--disable-verification` | skip the verifier |

Results go to `jobs/<job>/<trial>/`:

- `result.json`, which includes `exception_info`
- `verifier/reward.txt` and `verifier/test-stdout.txt`
- `agent/oracle.txt`

## 11. Checklist for Forge and Sentinel

- [ ] `task.toml` provenance goes under `[metadata]`, plus
      `[metadata.harbor.lint] ignore = ["shared-verifier"]`.
- [ ] Pin every pip package with `==`. Do not `COPY` tests or solution into
      the image.
- [ ] `test.sh` always writes `/logs/verifier/reward.txt`, even on failure. No
      `reward.json`.
- [ ] `test.sh` does an explicit `cd /repo`, or wherever the Dockerfile puts
      the repo.
- [ ] `solve.sh` uses `set -euo pipefail`. Validation reads `exit-code.txt`
      and `exception_info`.
- [ ] The patch is LF-safe: either `.gitattributes`, or inline in `solve.sh`.
- [ ] Set `[agent].timeout_sec` explicitly.
- [ ] Decide on `network_mode` after a smoke test of the sidecar.
