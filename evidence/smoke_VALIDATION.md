# Smoke task validation

Generated 2026-12-04T10:19:15+0530. 1/1 task packages pass every check.

| Task | nop | oracle | oracle x3 | mutation killed/total | lint | gates | verdict |
|---|---|---|---|---|---|---|---|
| `click-smoke-bytesize` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 32/33 (97%) | ok | 16/16 | **PASS** |

Columns: **nop** = `harbor run -a nop -k 1` (must be 0.0); **oracle** = `harbor run -a oracle` (must be 1.0); **oracle x3** = three oracle attempts (`-k 3`, flakiness check); **mutation** = broken variants of the reference patch whose reward is < 1.0 under the task's own tests; **lint** = `harbor lint --select ALL` (the `shared-verifier` rule is accepted by design: the verifier must see the repo the agent edited); **gates** = structural + offline checks listed below.

## Per-task detail

### `click-smoke-bytesize`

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
- mutation by operator: delete-call 2/2, drop-hunk 2/2, flip-compare 1/1, int-off-by-one 25/26, swap-logic 2/2
- timings (s): lint 3.8, fastpath_reference 9.2, fastpath_f2p_individual 29.8, harbor_nop 39.8, harbor_oracle 46.8, mutation 117.9
- note: lint: accepted by design: ['shared-verifier']
- note: surviving mutants: src/click/types.py line 948: 0 -> 1

## Reproduce

```bash
harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   # expect 0.0
harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   # expect 1.0
```
