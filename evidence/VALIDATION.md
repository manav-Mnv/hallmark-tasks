# Validation evidence

Generated 2026-12-04T16:29:54+0530. 5/5 task packages pass every check.

| Task | nop | oracle | oracle x3 | mutation killed/total | lint | gates | verdict |
|---|---|---|---|---|---|---|---|
| `click-atomic-file-skip-unchanged` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 31/40 (78%) | ok | 16/16 | **PASS** |
| `click-clirunner-complete-helper` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 1/2 (50%) | ok | 16/16 | **PASS** |
| `click-context-show-envvar` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 8/13 (62%) | ok | 16/16 | **PASS** |
| `click-dynamic-choice-from-context` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 9/13 (69%) | ok | 16/16 | **PASS** |
| `click-prog-substitution-in-help` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 6/11 (55%) | ok | 16/16 | **PASS** |

Columns: **nop** = `harbor run -a nop -k 1` (must be 0.0); **oracle** = `harbor run -a oracle` (must be 1.0); **oracle x3** = three oracle attempts (`-k 3`, flakiness check); **mutation** = broken variants of the reference patch whose reward is < 1.0 under the task's own tests; **lint** = `harbor lint --select ALL` (the `shared-verifier` rule is accepted by design: the verifier must see the repo the agent edited); **gates** = structural + offline checks listed below.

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
- mutation by operator: delete-call 2/2, delete-raise 3/4, drop-hunk 10/14, flip-compare 2/2, int-off-by-one 0/2, swap-bool 9/11, swap-logic 5/5
- timings (s): lint 25.5, fastpath_reference 8.6, fastpath_f2p_individual 26.0, harbor_nop 125.0, harbor_oracle 76.7, mutation 143.5
- note: lint: accepted by design: ['shared-verifier']
- note: surviving mutants: src/click/types.py: drop hunk 1/6; src/click/types.py: drop hunk 2/6; src/click/types.py: drop hunk 3/6; src/click/utils.py: drop hunk 1/5; src/click/_compat.py line 465: 64 -> 65; src/click/_compat.py line 381: False -> True; src/click/_compat.py line 465: 1024 -> 1025; src/click/utils.py lines 438-438: raise ValueError("'skip_unchanged' requires 'atomic=True'.") -> pass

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
- mutation by operator: drop-hunk 1/2
- timings (s): lint 7.6, fastpath_reference 10.8, fastpath_f2p_individual 15.2, harbor_nop 68.1, harbor_oracle 72.0, mutation 13.1
- note: lint: accepted by design: ['shared-verifier']
- note: surviving mutants: src/click/testing.py: drop hunk 1/2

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
- mutation by operator: drop-hunk 5/10, swap-logic 3/3
- timings (s): lint 7.5, fastpath_reference 12.3, fastpath_f2p_individual 30.9, harbor_nop 69.3, harbor_oracle 76.4, mutation 127.7
- note: lint: accepted by design: ['shared-verifier']
- note: surviving mutants: src/click/core.py: drop hunk 1/10; src/click/core.py: drop hunk 2/10; src/click/core.py: drop hunk 5/10; src/click/core.py: drop hunk 6/10; src/click/core.py: drop hunk 7/10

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
- mutation by operator: drop-hunk 6/10, swap-bool 2/2, swap-logic 1/1
- timings (s): lint 7.5, fastpath_reference 12.0, fastpath_f2p_individual 17.9, harbor_nop 70.9, harbor_oracle 84.8, mutation 918.0
- note: lint: accepted by design: ['shared-verifier']
- note: surviving mutants: src/click/termui.py: drop hunk 3/3; src/click/types.py: drop hunk 1/7; src/click/types.py: drop hunk 2/7; src/click/types.py: drop hunk 5/7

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
- mutation by operator: drop-hunk 6/9, int-off-by-one 0/1, swap-logic 0/1
- timings (s): lint 8.8, fastpath_reference 12.0, fastpath_f2p_individual 15.4, harbor_nop 64.3, harbor_oracle 55.5, mutation 41.8
- note: lint: accepted by design: ['shared-verifier']
- note: surviving mutants: src/click/core.py: drop hunk 4/9; src/click/core.py: drop hunk 7/9; src/click/core.py: drop hunk 9/9; src/click/core.py line 1266: 45 -> 46; src/click/core.py line 1280: and -> or

## Reproduce

```bash
harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   # expect 0.0
harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   # expect 1.0
```
