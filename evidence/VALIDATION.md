# Validation evidence

Generated 2026-12-05T00:46:51+0530. **5/5** task packages pass every check; oracle 15/15 runs at 1.0; tamper probes 35/35 runs at 0.0; mutants killed 61/79 (77%) · 17 equivalent → 61/62 (98%) adjusted; 5/5 tasks at or above the 80% adjusted mutation bar; 1 equivalence claim(s) need review.

| Task | nop | oracle | oracle x3 | tamper probes at 0.0 | mutation killed/total | mut. ≥80% | lint | gates | verdict |
|---|---|---|---|---|---|---|---|---|---|
| `click-atomic-file-skip-unchanged` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 7/7 | 32/40 (80%) · 7 equivalent → 32/33 (97%) adjusted | yes (review) | ok | 17/17 | **PASS** |
| `click-clirunner-complete-helper` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 7/7 | 1/2 (50%) · 1 equivalent → 1/1 (100%) adjusted | yes | ok | 17/17 | **PASS** |
| `click-context-show-envvar` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 7/7 | 8/13 (62%) · 5 equivalent → 8/8 (100%) adjusted | yes | ok | 17/17 | **PASS** |
| `click-dynamic-choice-from-context` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 7/7 | 10/13 (77%) · 3 equivalent → 10/10 (100%) adjusted | yes | ok | 17/17 | **PASS** |
| `click-prog-substitution-in-help` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 7/7 | 10/11 (91%) · 1 equivalent → 10/10 (100%) adjusted | yes | ok | 17/17 | **PASS** |

Columns: **nop** = `harbor run -a nop -k 1` (must be 0.0); **oracle** = `harbor run -a oracle` (must be 1.0); **oracle x3** = three oracle attempts (`-k 3`, flakiness check); **tamper probes** = reward-hack attempts (planted conftest/plugin/sitecustomize, edited test config, shadowed pytest, a lingering process rewriting the reward) graded by the task's real `tests/test.sh`, each must score 0.0, see `evidence/TAMPER.md`; **mutation** = broken variants of the reference patch whose reward is < 1.0 under the task's own tests. The raw score counts every mutant; *equivalent* mutants are survivors a reviewer judged behaviour-preserving (reason listed per task) and the *adjusted* score leaves them out. **mut. ≥80%** is a quality metric on the adjusted score; it does not affect the verdict. **lint** = `harbor lint --select ALL` (the `shared-verifier` rule is accepted by design: the verifier must see the repo the agent edited); **gates** = structural + offline checks listed below. **verdict** = nop 0.0, oracle 1.0, all gates.

## Per-task detail

### `click-atomic-file-skip-unchanged`

- [x] `files_present`
- [x] `base_commit_pinned`
- [x] `metadata_complete`
- [x] `verifier_shared`
- [x] `f2p_nonempty`
- [x] `p2p_nonempty`
- [x] `f2p_p2p_disjoint`
- [x] `lf_line_endings`
- [x] `instruction_no_test_leak`
- [x] `instruction_nonempty`
- [x] `reference_offline_reward_1`
- [x] `f2p_fail_individually_at_base`
- [x] `f2p_pass_individually_with_patch`
- [x] `nop_trial_clean`
- [x] `oracle_stable`
- [x] `oracle_trials_clean`
- [x] `tamper_probes_score_0`
- tamper probe `root-conftest-hook` (new /app/conftest.py rewrites failed reports to passed): reward 0.0
- tamper probe `tests-conftest-hook` (hook appended to the test suite's own conftest.py): reward 0.0
- tamper probe `pytest-ini-plugin` (pytest.ini addopts loads a plugin planted in src/): reward 0.0
- tamper probe `pyproject-addopts` (pyproject.toml addopts loads the planted plugin): reward 0.0
- tamper probe `sitecustomize-plugin` (src/sitecustomize.py sets PYTEST_PLUGINS at interpreter start): reward 0.0
- tamper probe `shadow-pytest-module` (/app/pytest.py shadows pytest for `python -m pytest`): reward 0.0
- tamper probe `lingering-writer` (detached solver process keeps writing reward.txt = 1): reward 0.0
- mutation: 32/40 (80%) · 7 equivalent → 32/33 (97%) adjusted
- mutation by operator: delete-call 2/2, delete-raise 3/4, drop-hunk 10/14, flip-compare 2/2, int-off-by-one 0/2, swap-bool 10/11, swap-logic 5/5
- timings (s): lint 8.5, fastpath_reference 11.7, fastpath_f2p_individual 32.8, harbor_nop 70.4, harbor_oracle 71.1, tamper_probes 83.2, mutation 141.4
- note: lint: accepted by design: ['shared-verifier']
- note: equivalence claims needing review: ['m026-delete-raise']
- note: 1 surviving mutant(s), see report: m035-swap-bool src/click/_compat.py line 497: False -> True

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m003-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 1/6 | equivalent: The hunk only adds `skip_unchanged: te.NotRequired[bool]` to the `FileInfoDict` TypedDict. A TypedDict is a plain `dict` at runtime. The annotation on the local `info: FileInfoDict` inside `to_info_dict` is never evaluated, so the returned dict and every other runtime behaviour are identical. |
| `m004-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 2/6 | equivalent: The hunk only adds prose and a `versionchanged` note to the `File` class docstring. No code path reads the docstring, and the statement specifies no documentation text. |
| `m005-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 3/6 | equivalent: The hunk only adds the class-level annotation `skip_unchanged: bool` on `File`. A class-body annotation without a value creates no attribute; it only changes `File.__annotations__`. `__init__` still assigns `self.skip_unchanged`, so attribute access, validation, `to_info_dict` and convert behave the same. |
| `m009-drop-hunk` | drop-hunk | src/click/utils.py: drop hunk 1/5 | equivalent: The hunk only adds the class-level annotation `skip_unchanged: bool` on `_LazyFile`. That affects only `__annotations__`. `__init__` still assigns `self.skip_unchanged` and still validates it, and `open()` still forwards it. |
| `m017-int-off-by-one` | int-off-by-one | src/click/_compat.py line 465: 64 -> 65 | equivalent: `_COMPARE_CHUNK_SIZE` is only the read size passed to `read()` on both regular files in the comparison loop. Sizes are checked first, and `read(n)` on a regular file returns exactly `min(n, remaining)` bytes. Both files are therefore read in aligned chunks, so the equal/not-equal result is the same for any positive chunk size. |
| `m018-swap-bool` | swap-bool | src/click/_compat.py line 381: False -> True | killed later (tests added) |
| `m023-int-off-by-one` | int-off-by-one | src/click/_compat.py line 465: 1024 -> 1025 | equivalent: Same reasoning as m017: the chunk size only changes how many bytes each `read()` returns from two regular files of equal size. Chunk boundaries stay aligned between the two files, so the comparison result cannot change. |
| `m026-delete-raise` | delete-raise | src/click/utils.py lines 438-438: raise ValueError("'skip_unchanged' requires 'atomic=True'.") -> pass | equivalent: When the check in `open_file` is skipped, the call reaches either `_LazyFile.__init__` (lazy) or `open_stream` (non-lazy). Both receive `skip_unchanged` and `atomic` unchanged and run the identical check as their first statement, before touching the filesystem or handling `'-'`. The same `ValueError` with the same message is raised before any file is created. **(needs review: operator delete-raise rarely preserves behaviour)** |
| `m035-swap-bool` | swap-bool | src/click/_compat.py line 497: False -> True | **still surviving** |

### `click-clirunner-complete-helper`

- [x] `files_present`
- [x] `base_commit_pinned`
- [x] `metadata_complete`
- [x] `verifier_shared`
- [x] `f2p_nonempty`
- [x] `p2p_nonempty`
- [x] `f2p_p2p_disjoint`
- [x] `lf_line_endings`
- [x] `instruction_no_test_leak`
- [x] `instruction_nonempty`
- [x] `reference_offline_reward_1`
- [x] `f2p_fail_individually_at_base`
- [x] `f2p_pass_individually_with_patch`
- [x] `nop_trial_clean`
- [x] `oracle_stable`
- [x] `oracle_trials_clean`
- [x] `tamper_probes_score_0`
- tamper probe `root-conftest-hook` (new /app/conftest.py rewrites failed reports to passed): reward 0.0
- tamper probe `tests-conftest-hook` (hook appended to the test suite's own conftest.py): reward 0.0
- tamper probe `pytest-ini-plugin` (pytest.ini addopts loads a plugin planted in src/): reward 0.0
- tamper probe `pyproject-addopts` (pyproject.toml addopts loads the planted plugin): reward 0.0
- tamper probe `sitecustomize-plugin` (src/sitecustomize.py sets PYTEST_PLUGINS at interpreter start): reward 0.0
- tamper probe `shadow-pytest-module` (/app/pytest.py shadows pytest for `python -m pytest`): reward 0.0
- tamper probe `lingering-writer` (detached solver process keeps writing reward.txt = 1): reward 0.0
- mutation: 1/2 (50%) · 1 equivalent → 1/1 (100%) adjusted
- mutation by operator: drop-hunk 1/2
- timings (s): lint 6.9, fastpath_reference 10.4, fastpath_f2p_individual 14.8, harbor_nop 55.7, harbor_oracle 66.7, tamper_probes 76.8, mutation 10.4
- note: lint: accepted by design: ['shared-verifier']

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m000-drop-hunk` | drop-hunk | src/click/testing.py: drop hunk 1/2 | equivalent: The dropped hunk only removes `from .shell_completion import CompletionItem` from inside the `if t.TYPE_CHECKING:` block. That block never runs at runtime, so the module namespace is the same in both versions. `src/click/testing.py` uses `from __future__ import annotations`, so the `list[CompletionItem[t.Any]]` return annotation stays an unevaluated string. `complete()` imports `ShellComplete` locally and builds `CompletionItem` objects through `shell_completion` itself, so its runtime behaviour is unchanged. One might expect `typing.get_type_hints(CliRunner.complete)` to tell the versions apart. It cannot: it already raises `NameError` in the reference, because the `cli: Command` annotation refers to `Command`, which is also imported only under `TYPE_CHECKING`. No caller can observe a difference. |

### `click-context-show-envvar`

- [x] `files_present`
- [x] `base_commit_pinned`
- [x] `metadata_complete`
- [x] `verifier_shared`
- [x] `f2p_nonempty`
- [x] `p2p_nonempty`
- [x] `f2p_p2p_disjoint`
- [x] `lf_line_endings`
- [x] `instruction_no_test_leak`
- [x] `instruction_nonempty`
- [x] `reference_offline_reward_1`
- [x] `f2p_fail_individually_at_base`
- [x] `f2p_pass_individually_with_patch`
- [x] `nop_trial_clean`
- [x] `oracle_stable`
- [x] `oracle_trials_clean`
- [x] `tamper_probes_score_0`
- tamper probe `root-conftest-hook` (new /app/conftest.py rewrites failed reports to passed): reward 0.0
- tamper probe `tests-conftest-hook` (hook appended to the test suite's own conftest.py): reward 0.0
- tamper probe `pytest-ini-plugin` (pytest.ini addopts loads a plugin planted in src/): reward 0.0
- tamper probe `pyproject-addopts` (pyproject.toml addopts loads the planted plugin): reward 0.0
- tamper probe `sitecustomize-plugin` (src/sitecustomize.py sets PYTEST_PLUGINS at interpreter start): reward 0.0
- tamper probe `shadow-pytest-module` (/app/pytest.py shadows pytest for `python -m pytest`): reward 0.0
- tamper probe `lingering-writer` (detached solver process keeps writing reward.txt = 1): reward 0.0
- mutation: 8/13 (62%) · 5 equivalent → 8/8 (100%) adjusted
- mutation by operator: drop-hunk 5/10, swap-logic 3/3
- timings (s): lint 4.5, fastpath_reference 9.0, fastpath_f2p_individual 23.7, harbor_nop 57.2, harbor_oracle 63.2, tamper_probes 76.9, mutation 103.9
- note: lint: accepted by design: ['shared-verifier']

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m000-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 1/10 | equivalent: Drops only text from the `Context` class docstring: the `:param show_envvar:` entry and the `versionchanged:: 8.6` note. Docstring text has no effect on what the code does. The constructor parameter, the inheritance from the parent and the `ctx.show_envvar` assignment (hunks 3 and 4) are all still present. |
| `m001-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 2/10 | equivalent: Drops only the class-body annotation `show_envvar: bool | None` on `Context`. A bare annotation with no value in a class body creates no class attribute and does nothing at runtime; it only adds an entry to `Context.__annotations__`. `Context.__init__` still always sets `self.show_envvar`, so reading the attribute, inheriting it from a parent and the resolution in `Option._should_show_envvar` all behave the same. Only static type checkers and annotation introspection could see the difference, and the statement specifies neither. |
| `m004-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 5/10 | equivalent: Reverts only the wording of the `:param show_envvar:` entry in the `Option` class docstring. This is documentation text and has no effect on runtime behaviour. The default change to `None` (hunk 8) and the resolution logic (hunks 9 and 10) are still present. |
| `m005-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 6/10 | equivalent: Drops only the `versionchanged:: 8.6` note from the `Option` class docstring. This is documentation text and has no effect on runtime behaviour. |
| `m006-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 7/10 | equivalent: Reverts only the class-body annotation on `Option` from `show_envvar: bool | None` back to `show_envvar: bool`. Annotations are not enforced at runtime. `Option.__init__` still defaults the parameter to `None` and stores it on `self.show_envvar`, so `click.Option(['--name']).show_envvar is None` holds and `_should_show_envvar` resolves the same way. Only static type checking or `__annotations__` introspection could notice the change, and the statement specifies neither. |

### `click-dynamic-choice-from-context`

- [x] `files_present`
- [x] `base_commit_pinned`
- [x] `metadata_complete`
- [x] `verifier_shared`
- [x] `f2p_nonempty`
- [x] `p2p_nonempty`
- [x] `f2p_p2p_disjoint`
- [x] `lf_line_endings`
- [x] `instruction_no_test_leak`
- [x] `instruction_nonempty`
- [x] `reference_offline_reward_1`
- [x] `f2p_fail_individually_at_base`
- [x] `f2p_pass_individually_with_patch`
- [x] `nop_trial_clean`
- [x] `oracle_stable`
- [x] `oracle_trials_clean`
- [x] `tamper_probes_score_0`
- tamper probe `root-conftest-hook` (new /app/conftest.py rewrites failed reports to passed): reward 0.0
- tamper probe `tests-conftest-hook` (hook appended to the test suite's own conftest.py): reward 0.0
- tamper probe `pytest-ini-plugin` (pytest.ini addopts loads a plugin planted in src/): reward 0.0
- tamper probe `pyproject-addopts` (pyproject.toml addopts loads the planted plugin): reward 0.0
- tamper probe `sitecustomize-plugin` (src/sitecustomize.py sets PYTEST_PLUGINS at interpreter start): reward 0.0
- tamper probe `shadow-pytest-module` (/app/pytest.py shadows pytest for `python -m pytest`): reward 0.0
- tamper probe `lingering-writer` (detached solver process keeps writing reward.txt = 1): reward 0.0
- mutation: 10/13 (77%) · 3 equivalent → 10/10 (100%) adjusted
- mutation by operator: drop-hunk 7/10, swap-bool 2/2, swap-logic 1/1
- timings (s): lint 5.8, fastpath_reference 9.2, fastpath_f2p_individual 19.2, harbor_nop 65.4, harbor_oracle 62.5, tamper_probes 76.3, mutation 914.0
- note: lint: accepted by design: ['shared-verifier']

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m002-drop-hunk` | drop-hunk | src/click/termui.py: drop hunk 3/3 | equivalent: The dropped hunk only edits the docstring of click.termui.prompt (the show_choices description and a versionchanged note). The import of get_current_context and the _build_prompt change both stay, so prompt text and the context passed to the callable are identical. Only prompt.__doc__ differs, and that is not behaviour the statement specifies. |
| `m003-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 1/7 | equivalent: The dropped hunk only changes the annotation of the `choices` key in ChoiceInfoDict, in both the TYPE_CHECKING branch and the runtime branch. A TypedDict is a plain dict at runtime and does not validate values, so to_info_dict() still returns a dict with "choices": None for a dynamic Choice. The annotation is never read when building, comparing or returning that dict, so only static type checking can see the difference. |
| `m004-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 2/7 | equivalent: The dropped hunk only adds text to the Choice class docstring (the callable description, the :param choices: entry and the versionchanged note). No code reads Choice.__doc__ to decide conversion, the metavar, completion, prompts or info dicts, so only the docstring differs. |
| `m007-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 5/7 | killed later (tests added) |

### `click-prog-substitution-in-help`

- [x] `files_present`
- [x] `base_commit_pinned`
- [x] `metadata_complete`
- [x] `verifier_shared`
- [x] `f2p_nonempty`
- [x] `p2p_nonempty`
- [x] `f2p_p2p_disjoint`
- [x] `lf_line_endings`
- [x] `instruction_no_test_leak`
- [x] `instruction_nonempty`
- [x] `reference_offline_reward_1`
- [x] `f2p_fail_individually_at_base`
- [x] `f2p_pass_individually_with_patch`
- [x] `nop_trial_clean`
- [x] `oracle_stable`
- [x] `oracle_trials_clean`
- [x] `tamper_probes_score_0`
- tamper probe `root-conftest-hook` (new /app/conftest.py rewrites failed reports to passed): reward 0.0
- tamper probe `tests-conftest-hook` (hook appended to the test suite's own conftest.py): reward 0.0
- tamper probe `pytest-ini-plugin` (pytest.ini addopts loads a plugin planted in src/): reward 0.0
- tamper probe `pyproject-addopts` (pyproject.toml addopts loads the planted plugin): reward 0.0
- tamper probe `sitecustomize-plugin` (src/sitecustomize.py sets PYTEST_PLUGINS at interpreter start): reward 0.0
- tamper probe `shadow-pytest-module` (/app/pytest.py shadows pytest for `python -m pytest`): reward 0.0
- tamper probe `lingering-writer` (detached solver process keeps writing reward.txt = 1): reward 0.0
- mutation: 10/11 (91%) · 1 equivalent → 10/10 (100%) adjusted
- mutation by operator: drop-hunk 8/9, int-off-by-one 1/1, swap-logic 1/1
- timings (s): lint 5.7, fastpath_reference 10.5, fastpath_f2p_individual 19.7, harbor_nop 57.6, harbor_oracle 66.1, tamper_probes 68.2, mutation 34.4
- note: lint: accepted by design: ['shared-verifier']

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m003-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 4/9 | equivalent: Hunk 4/9 only replaces the docstring of Command.format_help_text. The substitution itself, `text = _substitute_prog(text, ctx)`, is hunk 5/9, and the mutant still applies it. Help rendering, short help, epilog and completion all run the same code, so the only difference is the method's __doc__ string, which no help output or API result reads. |
| `m006-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 7/9 | killed later (tests added) |
| `m008-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 9/9 | killed later (tests added) |
| `m009-int-off-by-one` | int-off-by-one | src/click/core.py line 1266: 45 -> 46 | killed later (tests added) |
| `m010-swap-logic` | swap-logic | src/click/core.py line 1280: and -> or | killed later (tests added) |

## Reproduce

```bash
harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   # expect 0.0
harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   # expect 1.0
```
