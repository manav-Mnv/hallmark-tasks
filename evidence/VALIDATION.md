# Validation evidence

Generated 2026-12-04T22:13:36+0530. **5/5** task packages pass every check; oracle 15/15 runs at 1.0; mutants killed 55/79 (70%); 0/5 tasks at or above the 80% adjusted mutation bar.

| Task | nop | oracle | oracle x3 | mutation killed/total | mut. ≥80% | lint | gates | verdict |
|---|---|---|---|---|---|---|---|---|
| `click-atomic-file-skip-unchanged` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 31/40 (78%) | no | ok | 16/16 | **PASS** |
| `click-clirunner-complete-helper` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 1/2 (50%) | no | ok | 16/16 | **PASS** |
| `click-context-show-envvar` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 8/13 (62%) | no | ok | 16/16 | **PASS** |
| `click-dynamic-choice-from-context` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 9/13 (69%) | no | ok | 16/16 | **PASS** |
| `click-prog-substitution-in-help` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 6/11 (55%) | no | ok | 16/16 | **PASS** |

Columns: **nop** = `harbor run -a nop -k 1` (must be 0.0); **oracle** = `harbor run -a oracle` (must be 1.0); **oracle x3** = three oracle attempts (`-k 3`, flakiness check); **mutation** = broken variants of the reference patch whose reward is < 1.0 under the task's own tests. The raw score counts every mutant; *equivalent* mutants are survivors a reviewer judged behaviour-preserving (reason listed per task) and the *adjusted* score leaves them out. **mut. ≥80%** is a quality metric on the adjusted score; it does not affect the verdict. **lint** = `harbor lint --select ALL` (the `shared-verifier` rule is accepted by design: the verifier must see the repo the agent edited); **gates** = structural + offline checks listed below. **verdict** = nop 0.0, oracle 1.0, all gates.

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
- mutation: 31/40 (78%)
- mutation by operator: delete-call 2/2, delete-raise 3/4, drop-hunk 10/14, flip-compare 2/2, int-off-by-one 0/2, swap-bool 9/11, swap-logic 5/5
- timings (s): lint 25.7, fastpath_reference 11.9, fastpath_f2p_individual 28.8, harbor_nop 118.6, harbor_oracle 71.1, mutation 134.4
- note: lint: accepted by design: ['shared-verifier']
- note: 9 surviving mutant(s), see report: m003-drop-hunk src/click/types.py: drop hunk 1/6; m004-drop-hunk src/click/types.py: drop hunk 2/6; m005-drop-hunk src/click/types.py: drop hunk 3/6; m009-drop-hunk src/click/utils.py: drop hunk 1/5; m017-int-off-by-one src/click/_compat.py line 465: 64 -> 65

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m003-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 1/6 | **still surviving** |
| `m004-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 2/6 | **still surviving** |
| `m005-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 3/6 | **still surviving** |
| `m009-drop-hunk` | drop-hunk | src/click/utils.py: drop hunk 1/5 | **still surviving** |
| `m017-int-off-by-one` | int-off-by-one | src/click/_compat.py line 465: 64 -> 65 | **still surviving** |
| `m018-swap-bool` | swap-bool | src/click/_compat.py line 381: False -> True | **still surviving** |
| `m023-int-off-by-one` | int-off-by-one | src/click/_compat.py line 465: 1024 -> 1025 | **still surviving** |
| `m026-delete-raise` | delete-raise | src/click/utils.py lines 438-438: raise ValueError("'skip_unchanged' requires 'atomic=True'.") -> pass | **still surviving** |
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
- mutation: 1/2 (50%)
- mutation by operator: drop-hunk 1/2
- timings (s): lint 5.9, fastpath_reference 9.5, fastpath_f2p_individual 13.8, harbor_nop 54.3, harbor_oracle 64.2, mutation 10.1
- note: lint: accepted by design: ['shared-verifier']
- note: 1 surviving mutant(s), see report: m000-drop-hunk src/click/testing.py: drop hunk 1/2

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m000-drop-hunk` | drop-hunk | src/click/testing.py: drop hunk 1/2 | **still surviving** |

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
- mutation: 8/13 (62%)
- mutation by operator: drop-hunk 5/10, swap-logic 3/3
- timings (s): lint 4.2, fastpath_reference 8.8, fastpath_f2p_individual 23.1, harbor_nop 48.0, harbor_oracle 60.4, mutation 103.9
- note: lint: accepted by design: ['shared-verifier']
- note: 5 surviving mutant(s), see report: m000-drop-hunk src/click/core.py: drop hunk 1/10; m001-drop-hunk src/click/core.py: drop hunk 2/10; m004-drop-hunk src/click/core.py: drop hunk 5/10; m005-drop-hunk src/click/core.py: drop hunk 6/10; m006-drop-hunk src/click/core.py: drop hunk 7/10

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m000-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 1/10 | **still surviving** |
| `m001-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 2/10 | **still surviving** |
| `m004-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 5/10 | **still surviving** |
| `m005-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 6/10 | **still surviving** |
| `m006-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 7/10 | **still surviving** |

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
- mutation: 9/13 (69%)
- mutation by operator: drop-hunk 6/10, swap-bool 2/2, swap-logic 1/1
- timings (s): lint 6.0, fastpath_reference 9.5, fastpath_f2p_individual 15.9, harbor_nop 55.4, harbor_oracle 63.8, mutation 915.6
- note: lint: accepted by design: ['shared-verifier']
- note: 4 surviving mutant(s), see report: m002-drop-hunk src/click/termui.py: drop hunk 3/3; m003-drop-hunk src/click/types.py: drop hunk 1/7; m004-drop-hunk src/click/types.py: drop hunk 2/7; m007-drop-hunk src/click/types.py: drop hunk 5/7

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m002-drop-hunk` | drop-hunk | src/click/termui.py: drop hunk 3/3 | **still surviving** |
| `m003-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 1/7 | **still surviving** |
| `m004-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 2/7 | **still surviving** |
| `m007-drop-hunk` | drop-hunk | src/click/types.py: drop hunk 5/7 | **still surviving** |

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
- mutation: 6/11 (55%)
- mutation by operator: drop-hunk 6/9, int-off-by-one 0/1, swap-logic 0/1
- timings (s): lint 4.6, fastpath_reference 10.0, fastpath_f2p_individual 13.8, harbor_nop 53.6, harbor_oracle 58.3, mutation 34.3
- note: lint: accepted by design: ['shared-verifier']
- note: 5 surviving mutant(s), see report: m003-drop-hunk src/click/core.py: drop hunk 4/9; m006-drop-hunk src/click/core.py: drop hunk 7/9; m008-drop-hunk src/click/core.py: drop hunk 9/9; m009-int-off-by-one src/click/core.py line 1266: 45 -> 46; m010-swap-logic src/click/core.py line 1280: and -> or

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m003-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 4/9 | **still surviving** |
| `m006-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 7/9 | **still surviving** |
| `m008-drop-hunk` | drop-hunk | src/click/core.py: drop hunk 9/9 | **still surviving** |
| `m009-int-off-by-one` | int-off-by-one | src/click/core.py line 1266: 45 -> 46 | **still surviving** |
| `m010-swap-logic` | swap-logic | src/click/core.py line 1280: and -> or | **still surviving** |

## Reproduce

```bash
harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   # expect 0.0
harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   # expect 1.0
```
