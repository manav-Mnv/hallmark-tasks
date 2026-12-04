Revise this task statement for `{{repo_name}}`. A reviewer compared it with the hidden
tests and found gaps: behaviours the tests check that the statement does not specify
precisely enough, and/or leaks. Fix every listed problem while keeping the statement a
natural feature request.

# Current statement

<instruction>
{{instruction}}
</instruction>

# Hidden tests (for your reference only)

```python
{{tests}}
```

# Problems to fix

{{problems}}

Rules (unchanged): never mention tests, test files or names, pytest, the reference
implementation, diffs or patches; quote every user-visible string the tests assert on
verbatim; do not add requirements the tests do not check.

Return the complete revised document inside `<instruction>` and `</instruction>` tags,
nothing else.
