We are building realistic **feature-development** tasks for `{{repo_name}}` at release
`{{base_ref}}`. A research teammate has already chosen the features below and checked
their novelty. Turn each catalogue entry into a precise feature definition, grounded in the
repository map. Hidden tests will check the behaviour, so it must be deterministic and
testable in-process (no network, no real terminal, no timing).

# Repository map

{{repo_map}}

# Feature taxonomy

Use exactly one axis id per feature as `category`:

{{taxonomy}}

# Selected catalogue entries

{{entries}}

# Instructions

- Produce exactly one feature per entry, in the same order, with `catalogue_id` set to
  the entry's ID.
- Preserve the entry's design: its public names, signatures, defaults and every
  test-precise behaviour it lists. Do not invent extra scope.
- Where the entry leaves a decision open (a TODO, "proposed" wording, an either/or),
  make one explicit, sensible decision and state it as a behaviour, including the exact
  text of any user-visible message.
- Drop anything the entry itself says must not be required or tested (known upstream
  bugs, areas under rewrite).
- `touched_modules` are repo-relative paths that exist in the map; `public_api` lists the
  new or changed public names (bare identifiers or `Class.member`).

# Output

Return a JSON array only. Each element:

```json
{
  "catalogue_id": "F1",
  "idea_id": "kebab-case-slug",
  "title": "Short imperative title",
  "category": "<axis id>",
  "user_story": "Two or three sentences on who needs this and why.",
  "behaviour": ["Concrete observable behaviour 1", "..."],
  "touched_modules": ["src/.../module.py"],
  "public_api": ["Class.new_method", "new_keyword_argument"],
  "value": 1-5,
  "testability": 1-5
}
```
