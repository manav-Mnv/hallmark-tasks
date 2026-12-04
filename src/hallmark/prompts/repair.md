You are iterating on a feature implementation for `{{repo_name}}` together with the tests
that will grade it. The feature, the current state of your work, and the result of running
the tests are below. Fix the problems.

# Feature

{{idea}}

# Current source diff against the base release

```diff
{{patch}}
```

# Current test file `{{test_path}}`

```python
{{tests}}
```

# Current contents of the changed modules (edit THESE, not the base version)

{{sources}}

# Problems found

{{problems}}

# How to fix

- A new test that fails with your implementation: decide whether the implementation or the
  test is wrong, and fix the right one. Do not weaken a test until it stops checking the
  feature.
- A new test that PASSES on the unmodified codebase does not test the feature. Rewrite it
  so it exercises new behaviour (or delete it if it is redundant).
- An existing test that now fails is a regression: the implementation must keep existing
  behaviour unchanged. Never edit existing tests.
- An edit block that failed to apply: re-issue it against the current file contents shown
  above.

# Output format

Same as before: SEARCH/REPLACE ```edit path=...``` blocks against the CURRENT files (only
for source files that need further changes), then the COMPLETE updated test file in a
```python path={{test_path}}``` block (always include it, even if unchanged), then a short
`<notes>` section saying what you changed and why.
