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
