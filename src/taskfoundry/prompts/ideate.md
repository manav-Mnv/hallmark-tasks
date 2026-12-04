We are building realistic **feature-development** tasks for `{{repo_name}}` at release
`{{base_ref}}`. Each task asks a coding agent to add one new capability that real users of the
library would find genuinely useful and that fits the project's existing design. Hidden tests will check the behaviour,
so the behaviour must be precise, deterministic and testable in-process (no network,
no real terminal, no timing).

# Repository map

{{repo_map}}

# Feature taxonomy

Every idea belongs to exactly one axis (use the axis id as `category`):

{{taxonomy}}
{{catalogue}}
# What to produce

Propose **{{n_candidates}}** candidate features, spread across **at least {{min_axes}}
different axes** (no axis more than 3 times). Good candidates:

- add new public surface: a new keyword argument, method, class, decorator or type, with a
  distinctive name (at least 5 characters) that does not exist in the codebase today;
- are a coherent piece of work of roughly 40-200 changed source lines, touching 1-3
  modules, with real design decisions (validation, error messages, interaction with
  existing features), not a one-line flag;
- follow the project's existing idioms (see the changelog entries for how this project
  describes features) and stay backwards compatible: existing behaviour is unchanged
  unless the new API is used;
- have 4-8 behaviours that a test can observe through the public API, each stated
  concretely: exact names, argument types, return values, exact user-visible error
  message text, exit codes, help-text fragments.

{{avoid}}Do NOT propose: bug fixes or behaviour corrections, refactors, performance work,
documentation-only changes, deprecations, anything needing network/OS-specific/
interactive-terminal behaviour, or features that already exist (check the map).

# Output

Return a JSON array only. Each element:

```json
{
  "idea_id": "kebab-case-slug",
  "title": "Short imperative title",
  "category": "<axis id>",
  "user_story": "Two or three sentences: who needs this and why, as a user would argue in an issue.",
  "behaviour": ["Concrete observable behaviour 1", "..."],
  "touched_modules": ["src/.../module.py"],
  "public_api": ["Class.new_method(arg: int) -> str", "new_keyword_argument"],
  "value": 1-5,
  "testability": 1-5
}
```

`value` = how much real users would want it; `testability` = how cleanly its behaviour can
be pinned down by deterministic tests. Be honest; these ratings break ties.
{{feedback}}
