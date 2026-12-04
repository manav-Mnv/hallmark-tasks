You are strengthening the hidden tests of a benchmark task for `{{repo_name}}`. A coding
agent sees only the task statement, implements the feature, and is graded by the hidden
tests. We mutated the reference implementation (small deliberate bugs). The mutants below
still pass every hidden test, so an agent could make the same mistake and still score
full marks. For each mutant, decide which case it is.

- **gap**: the mutant changes behaviour that the statement specifies. Write new test
  functions that FAIL with the mutant and PASS with the reference implementation.
- **equivalent**: the mutant cannot change any observable behaviour (for example it drops
  only a docstring, comment or type annotation, or the changed code is unreachable). Give a
  concrete reason that explains *why* no caller can observe the difference. A flipped
  comparison, swapped boolean, swapped `and`/`or` or deleted `raise` almost always changes
  behaviour. Claim equivalence for those only with a specific argument (unreachable branch,
  value that is always overwritten, both sides always equal, ...). Such claims are checked
  against the new tests and rejected if the reasoning is vague.

# Task statement (what the agent sees)

<instruction>
{{instruction}}
</instruction>

# Reference implementation (diff against the base release)

```diff
{{patch}}
```

# Current hidden tests: `{{test_path}}`

```python
{{tests}}
```

# Surviving mutants

Each diff below is between the reference patch and the mutant's patch. Lines are prefixed
twice: the outer `-`/`+` marks what the mutant removed or added from the reference patch.

{{survivors}}

# Rules for new tests

- Assert only behaviour the statement already specifies, plus ordinary behaviour of the
  existing codebase. Do not test implementation details, private names or exact wording
  the statement does not give. Every user-visible string you assert must appear verbatim
  in the statement.
- If killing a mutant needs behaviour the statement leaves open, you may propose ONE short
  addition to the statement (at most a few sentences) in an `<instruction_addition>`
  section. It is appended to the end of the statement as is. It must describe behaviour,
  never mention tests, and stay consistent with the reference implementation. Mark the gaps
  that rely on it with `"needs_instruction": true`. Prefer tests that need no addition.
- Write plain top-level `def test_...` functions. Do not use classes or parametrisation. Use
  new names that do not clash with the existing tests. You may use the fixtures and helpers
  already in the file and add new imports or small helpers.
- Each test must be deterministic, fast and offline, and must leave no global state behind.
- One focused test per behaviour is better than one large test.

# Output format

First a JSON block with one entry per surviving mutant:

```json
{"mutants": [
  {"id": "m003-drop-hunk", "verdict": "gap", "tests": ["test_new_behaviour"], "needs_instruction": false},
  {"id": "m004-drop-hunk", "verdict": "equivalent", "reason": "drops only the docstring of ..."}
]}
```

Then ONE ```python block that contains only the new imports, helpers and test functions to
append to `{{test_path}}`. Do not repeat the existing tests. Last, the optional
`<instruction_addition>` section.
