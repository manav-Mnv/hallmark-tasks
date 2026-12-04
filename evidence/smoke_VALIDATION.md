# Smoke task validation

Generated 2026-12-04T16:41:12+0530. **1/1** task packages pass every check; oracle 3/3 runs at 1.0; mutants killed 32/33 (97%); 1/1 tasks at or above the 80% adjusted mutation bar.

| Task | nop | oracle | oracle x3 | mutation killed/total | mut. ≥80% | lint | gates | verdict |
|---|---|---|---|---|---|---|---|---|
| `click-smoke-bytesize` | 0.0 | 1.0 | 1.0 / 1.0 / 1.0 | 32/33 (97%) | yes | ok | 16/16 | **PASS** |

Columns: **nop** = `harbor run -a nop -k 1` (must be 0.0); **oracle** = `harbor run -a oracle` (must be 1.0); **oracle x3** = three oracle attempts (`-k 3`, flakiness check); **mutation** = broken variants of the reference patch whose reward is < 1.0 under the task's own tests. The raw score counts every mutant; *equivalent* mutants are survivors a reviewer judged behaviour-preserving (reason listed per task) and the *adjusted* score leaves them out. **mut. ≥80%** is a quality metric on the adjusted score; it does not affect the verdict. **lint** = `harbor lint --select ALL` (the `shared-verifier` rule is accepted by design: the verifier must see the repo the agent edited); **gates** = structural + offline checks listed below. **verdict** = nop 0.0, oracle 1.0, all gates.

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
- mutation: 32/33 (97%)
- mutation by operator: delete-call 2/2, drop-hunk 2/2, flip-compare 1/1, int-off-by-one 25/26, swap-logic 2/2
- timings (s): lint 5.2, fastpath_reference 10.2, fastpath_f2p_individual 34.3, harbor_nop 64.7, harbor_oracle 78.1, mutation 110.3
- note: lint: accepted by design: ['shared-verifier']
- note: 1 surviving mutant(s), see report: m030-int-off-by-one src/click/types.py line 948: 0 -> 1

Surviving mutants:

| Mutant | Operator | Change | Verdict |
|---|---|---|---|
| `m030-int-off-by-one` | int-off-by-one | src/click/types.py line 948: 0 -> 1 | **still surviving** |

## Reproduce

```bash
harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   # expect 0.0
harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   # expect 1.0
```
