Write the task statement (`instruction.md`) for a feature-development task in
`{{repo_name}}` (release `{{base_ref}}`). A coding agent will receive ONLY this text and
an unmodified checkout, implement the feature, and be graded by hidden tests. A strong
engineer who reads it carefully must be able to pass every hidden test; nobody should be
able to pass by guessing details the text does not state.

# The feature

{{idea}}

# Reference implementation (hidden from the agent)

```diff
{{patch}}
```

# Hidden tests (hidden from the agent)

```python
{{tests}}
```

# How to write it

Write it as a well-scoped feature request a maintainer would open on the project's issue
tracker, in the project's own vocabulary:

1. A title line (`# ...`) and a short motivation paragraph: who needs this and why,
   argued from user value. Do not claim the maintainers have asked for or will accept it.
2. A precise specification of the new public API: exact names, where they live and how
   they are exported, signatures, parameter types and defaults, return values.
3. Every behaviour the hidden tests check, stated as a requirement: including edge cases,
   interactions with existing features, and **every user-visible string the tests assert
   on (error messages, help text fragments, output), quoted verbatim** in backticks.
4. What must stay unchanged (backwards compatibility), where relevant.
5. One short usage example, if it helps.

Rules:
- Never mention tests, test files, test names, pytest, graders, "hidden", the reference
  implementation, diffs or patches. Do not say how the feature is implemented internally
  unless the tests depend on it (e.g. a public attribute).
- Do not add requirements the tests do not check and the implementation does not satisfy.
- Plain Markdown, at most about 700 words.

Return the document inside `<instruction>` and `</instruction>` tags, nothing else.
