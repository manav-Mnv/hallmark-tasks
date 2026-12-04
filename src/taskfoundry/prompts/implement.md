Implement the following feature in `{{repo_name}}` (release `{{base_ref}}`) and write the
tests that pin its behaviour down. Your implementation becomes the reference solution of a
benchmark task, and your tests become its hidden grader, so both must be exemplary.

# Feature

{{idea}}

# Repository map

{{repo_map}}

# Current contents of the modules you will most likely change

{{sources}}

# Test conventions (existing files, for style and fixtures)

{{test_samples}}

# Requirements

Implementation:
- Change only files under {{source_dirs}}. Write code a maintainer of this project would
  merge: same naming, type annotations and docstring style as the surrounding code, new
  public names exported the same way existing ones are, existing behaviour unchanged when
  the new API is not used.
- Validate inputs where the project validates similar inputs, and raise the project's own
  exception types with clear, specific messages.

Tests:
- Put all tests in ONE new file: `{{test_path}}`. Do not edit existing test files.
- Write {{min_tests}}-{{max_tests}} focused tests that use only the public API, the way the
  existing tests do (e.g. the CLI test runner fixture). Every test must exercise the new
  feature, so that it FAILS on the unmodified codebase; never write a test that the
  current code already satisfies (for example "existing behaviour is unchanged" checks).
- Cover each listed behaviour, including at least one error path with an exact assertion
  on the user-visible message. Assert on exact values, not just "no exception".
- Tests must be deterministic and hermetic: no network, no sleeps, no reliance on the
  real terminal, environment or current directory (use the fixtures and isolation helpers
  the project already uses).

# Output format

Emit only the blocks below, with no commentary between them.

1. Source changes as SEARCH/REPLACE edit blocks. SEARCH must copy the current file text
   exactly (including indentation) and be unique in the file; keep it short but unique.
   Use several blocks for several places. For a brand-new source file use an empty
   SEARCH section.

```edit path=src/package/module.py
<<<<<<< SEARCH
exact existing lines
=======
replacement lines
>>>>>>> REPLACE
```

2. The complete new test file:

```python path={{test_path}}
...
```

3. Finally, a `<notes>` section (2-5 lines) on design decisions a reviewer should know.
