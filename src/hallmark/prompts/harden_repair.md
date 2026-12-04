You are strengthening the hidden tests of a benchmark task for `{{repo_name}}`. You wrote new
test functions meant to kill surviving mutants of the reference implementation. Some of
them were rejected. Fix them.

# Task statement (what the agent sees)

<instruction>
{{instruction}}
</instruction>

# Reference implementation (diff against the base release)

```diff
{{patch}}
```

# Hidden tests, including your accepted new tests: `{{test_path}}`

```python
{{tests}}
```

# Mutants the rejected tests must kill

{{survivors}}

# Rejected tests and why

{{failures}}

# Requirements (unchanged)

Each test must:
- fail on the unmodified codebase;
- pass with the reference implementation;
- fail with at least one of its target mutants;
- assert only behaviour the statement specifies, quoting user-visible strings verbatim from it.

Use plain top-level `def test_...` functions and keep their names. Leave out any test you
cannot fix.

# Output format

ONE ```python block that contains only the corrected test functions, plus any new imports or
helpers they need. Do not repeat the accepted tests.
