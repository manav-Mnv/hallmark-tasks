# Replay evidence: the run reproduces with no model access

Judges may not have model credentials, so every live model call in a run is
recorded to `runs/<run_id>/llm_cache/` and `--backend replay` serves only from
that cache (a miss is an error, never a silent live call).

## Check performed (2026-12-04)

1. Fresh `git clone` of this repository into a scratch directory.
2. Deleted everything under `runs/click-851-v1/` **except** `llm_cache/`
   (no ideas, no implement logs, no drafts, no validation results).
3. Ran the generation stages with the replay backend and the Docker runner:

   ```bash
   taskfoundry ideate    --run-id click-851-v1 --backend replay --seed F1 F2 F3 F4 F6 --count 5
   taskfoundry implement --run-id click-851-v1 --backend replay --runner docker
   taskfoundry specify   --run-id click-851-v1 --backend replay
   ```

4. Compared each regenerated draft with the committed one.

## Result

| Task | instruction.md | solution patch | test files | fail_to_pass | pass_to_pass |
|---|---|---|---|---|---|
| click-atomic-file-skip-unchanged | identical | identical | identical | identical | identical |
| click-clirunner-complete-helper | identical | identical | identical | identical | identical |
| click-context-show-envvar | identical | identical | identical | identical | identical |
| click-dynamic-choice-from-context | identical | identical | identical | identical | identical |
| click-prog-substitution-in-help | identical | identical | identical | identical | identical |

27 of 27 model calls were served from the cache, cost was $0.00, and wall time
was about 4.5 minutes (Docker test runs dominate). The replay walked the same
repair path as the live run: atomic-file needed two repair rounds,
prog-substitution one, the other three none.

## A failure we found and fixed on the way

The first replay attempt missed the cache at the first *repair* prompt. The
repair prompt quotes the failing pytest output, and that output contained
values that change on every run:

```
-E       assert 1796379050333826709 == 1000000000
-E        +  where ... os.stat_result(..., st_ino=458662, ..., st_mtime=1796379050, ...)
+E       assert 1796382245547481452 == 1000000000
+E        +  where ... os.stat_result(..., st_ino=458920, ..., st_mtime=1796382245, ...)
```

Fix (`src/taskfoundry/llm/cache.py`): the model still sees the real text, but
the cache key is computed over `canonical_prompt()`, which masks `st_*` stat
fields, `0x…` addresses, integers of 9+ digits, durations and pytest temp-dir
counters. Records keep the original prompt, so `rekey()` migrated the existing
cache without re-running anything. Unmatched prompts are now written to
`runs/<id>/replay_misses/` so any future miss is easy to diagnose.

## Harden stage replay (2026-12-04)

The harden stage was added after the check above, so we repeated the check for
it:

1. Fresh clone of this repository. The drafts and task packages were reset to
   their state before hardening (commit `4997632`), and `runs/click-851-v1/harden/`
   was deleted. The clone had no `work/` directory, so the mutation survivors
   were regenerated from scratch in Docker, not read from a previous run.
2. `taskfoundry harden --run-id click-851-v1 --backend replay`
3. Each hardened draft was compared byte-for-byte with the committed one.

| Task | survivors | killed by new tests | equivalent | still surviving | draft |
|---|---|---|---|---|---|
| click-atomic-file-skip-unchanged | 9 | 1 | 7 | 1 | identical |
| click-clirunner-complete-helper | 1 | 0 | 1 | 0 | identical |
| click-context-show-envvar | 5 | 0 | 5 | 0 | identical |
| click-dynamic-choice-from-context | 4 | 1 | 3 | 0 | identical |
| click-prog-substitution-in-help | 5 | 4 | 1 | 0 | identical |

12 of 12 harden model calls were served from the cache, at a cost of $0.00, with
no cache misses. The regenerated survivors had the same mutant ids as the live
run, which confirms that mutant ids are stable across runs.

The check also turned up one bug, which is now fixed. A run's saved settings
held the absolute path of the machine that made it, so reusing the run id in a
clone elsewhere read from and wrote to the original checkout. A reloaded run
now always uses the checkout it is run from.
