You are reviewing a benchmark task for fairness. A coding agent will see only the task
statement below, implement the feature in `{{repo_name}}`, and be graded by the hidden
tests below. A task is fair only if every assertion in every test follows from what the
statement says (plus ordinary knowledge of the existing codebase).

# Task statement

<instruction>
{{instruction}}
</instruction>

# Hidden tests

```python
{{tests}}
```

# Your review

For EACH test function, list what it asserts and decide whether the statement specifies
it precisely enough that a careful implementer would satisfy it without seeing the test.
Pay special attention to: exact public names and signatures; exact error-message and
output strings; exception types; default values; ordering and formatting details; edge
cases. "Specified" means stated or unambiguously implied, not merely guessable.

Also flag any leak: the statement mentioning tests, test names, the reference
implementation, or giving away implementation internals the tests do not need.

Return JSON only:

```json
{
  "tests": [
    {"test": "test_name", "asserts": "what it checks", "specified": true,
     "missing": "what the statement would need to add (empty if specified)"}
  ],
  "leaks": ["..."],
  "verdict": "pass" | "revise"
}
```
