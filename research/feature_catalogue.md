# Feature catalogue: candidate new-feature tasks for pallets/click 8.5.1

Author: Atlas (research). Status: draft for lead review. Date: 2026-12-04.

Base: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag 8.5.1). Compared against
`origin/main`, fetched 2026-12-04. Main is 28 commits ahead, version 8.6.0 is
unreleased.

## How novelty was checked

We ran these checks for every candidate. The per-feature notes only list
exceptions.

1. **Identifier grep.** We grepped the proposed identifiers in
   `src/click/` at the base commit and at `origin/main`. All candidates were
   absent from both.
2. **Pull requests.** We searched GitHub PRs with `gh api search/issues`
   (`repo:pallets/click type:pr`), covering open and closed PRs. We also read
   the diffs of every open PR (3924, 3880, 3859, 3827, 3412, 2880, 2864,
   2784). None touch the candidate identifiers.
3. **Issues.** We searched issues for any closed as "completed" by an
   implementation.
4. **Maintainer stance.**
   - The FAQ on main (commit 94ad94f) declines colour, theme and UI features.
   - Rowlando13 wrote on #3180 (2026-01-02): "we are not accepting any
     features until we can clean things up with 9.0".
   - Because of this, nearly every open feature issue is still unimplemented.
     That is good for novelty. It also means the "upstream would merge this"
     argument does not apply, so we argue *usefulness* instead.
5. **Leakage.** Maintainers close AI-written PRs with a "rejected AI" label
   and link https://palletsprojects.com/contributing/llm-ai. Those PRs stay
   public, so a published implementation of an idea may exist even though
   click never merged it. We flag this per feature as **leak risk**.
6. **Crowding.** We inspected about 18 public repos from other teams in this
   hackathon (see `landscape.md` §3). Features those teams already chose are
   marked **crowded**. Duplicated work will be judged as unoriginal.

Difficulty scale:

- **E** (easy): one module, mechanical.
- **M** (medium): two or three modules, one design subtlety.
- **H** (hard): crosses parsing, help, completion and prompt paths.

The ranking and the recommended five are at the end.

---

## F1. Dynamic `Choice` (choices resolved from the context at use time)

**Axis:** parameter types / conversion. **Size:** 80–130 lines. **Difficulty:** H.
**Modules:** `types.py` (Choice), `termui.py` (prompt `show_choices`), and
`shell_completion.py` only if needed.

**User story.** As a CLI author, my valid choices depend on runtime state: a
config file, a project directory, or another option given earlier. Today I
have to write a custom `ParamType` and lose Choice's normalisation, metavar,
completion and error message. I want `click.Choice(callable)` so the choices
are computed when they are needed and everything else keeps working.

**Behaviours (test-precise).**

- `Choice(choices)` accepts either an iterable (unchanged behaviour) or a
  callable `fn(ctx: Context | None) -> Iterable`.
- New public method `Choice.get_choices(ctx: Context | None) -> tuple`.
  - For a static Choice it returns `self.choices`.
  - For a dynamic Choice it calls `fn(ctx)` and returns `tuple(result)`.
  - It calls `fn` again on each use and caches nothing, so tests can check
    that a change in state is picked up.
- Conversion, `get_metavar`, `shell_complete`, the invalid-choice message
  (`"{value!r} is not one of {choices}."`, or `"{value!r} is not {choice}."`
  for one choice), and `case_sensitive` normalisation all use
  `get_choices(ctx)`.
- The callable sees `ctx.params` for parameters already processed. Click
  processes eager parameters first, then the rest in command-line order. A
  test with `--env prod --target X` can therefore make `--target`'s choices
  depend on `--env`.
- `to_info_dict()` for a dynamic Choice returns `"choices": None`, plus the
  existing `case_sensitive` key. Static Choice output is unchanged.
- In a prompt with `show_choices=True`, `termui.prompt` lists
  `get_choices(<current context or None>)`.
- If the callable raises, the exception propagates unchanged. If it returns
  an empty iterable, every value fails with the normal invalid-choice
  `BadParameter`.

**Novelty.**

- Issue **#928**, "Dynamic choices", has been open since 2018 and has no
  implementing PR.
- #1174 (generator-based choices) was declined, but that was a different
  design: eagerly consuming a generator. It does not cover a context callback.
- `get_choices` is absent at base and on main.
- Open PR #2784 (dynamic params) adds and removes whole parameters, not
  choice lists, so there is no overlap.
- Not crowded.

**Risks.**

- `Choice` is generic (`Choice[_ValueT_co]`, `ChoiceInfoDict`), so the
  typing must stay coherent.
- The instruction must state the `to_info_dict` and ctx=None rules
  explicitly, or the tests will check behaviour the instruction never
  described.

---

## F2. Atomic file writes that skip unchanged content

**Axis:** file I/O. **Size:** 60–90 lines. **Difficulty:** M.
**Modules:** `_compat.py` (`open_stream`, `_AtomicFile`), `utils.py`
(`_LazyFile`, `open_file`), `types.py` (`File`).

**User story.** Build and codegen tools write output files atomically. When the
regenerated content is identical, replacing the file still bumps its mtime,
which triggers make, watchers and rsync for nothing. I want
`click.File("w", atomic=True, skip_unchanged=True)`, which leaves the target
untouched when the bytes would not change.

**Behaviours.**

- New keyword-only parameter `skip_unchanged: bool = False` on:
  - `click.File.__init__`, stored as `self.skip_unchanged`
  - `click.open_file`
  - `_compat.open_stream`
  - `_LazyFile`
- It is passed through to `_AtomicFile`.
- On `close()` of an atomic file with `skip_unchanged=True`:
  - If the target exists and its bytes equal the temp file's bytes, the temp
    file is deleted and the target is not replaced. Its `os.stat` mtime_ns and
    inode stay the same.
  - Otherwise the target is replaced as today (`os.replace`).
  - If the target did not exist, it is created.
- Text mode works too: the comparison is on the encoded bytes on disk.
- `skip_unchanged=True` without `atomic=True` raises `ValueError` with a
  fixed message. Proposed message: `"'skip_unchanged' requires 'atomic=True'."`
  The instruction must quote it exactly.
- `File.to_info_dict()` gains `"skip_unchanged": <bool>`. Today it holds only
  mode and encoding, alongside the inherited keys.
- With the default `False`, behaviour is identical to today, so every P2P test
  passes.

**Novelty.**

- Issue **#1378**, a request for exactly this (don't touch unchanged files
  when writing atomically), is open with no maintainer reply.
- No PR exists, the identifier is absent everywhere, and no other team has
  chosen it.

**Notes.**

- `_AtomicFile.close()` currently ignores its `delete` argument. That is an
  existing bug, and the task must not require fixing it.
- `open_stream` rejects atomic `a` and `x` modes. Keep that unchanged.
- Tests need `tmp_path` only, with no network.
- Mutation-friendly: deleting the equality check, comparing sizes instead of
  bytes, or dropping the ValueError each break a distinct test.

---

## F3. `CliRunner.complete()`, a testing helper for shell completion

**Axis:** testing utilities. **Size:** 40–70 lines. **Difficulty:** M.
**Module:** `testing.py`.

**User story.** To test my CLI's completions today, I have to fake the
`_PROG_COMPLETE` environment variables and parse shell-specific output, or
import the private `ShellComplete` machinery. I want
`runner.complete(cli, "sub --na")` to return the completion items directly.

**Behaviours.**

- New method:
  `CliRunner.complete(cli, args=None, incomplete="", *, env=None, prog_name=None) -> list[CompletionItem]`.
- `args` may be a list of strings, a string (split with `shlex.split`), or
  `None` (empty).
- It runs inside `self.isolation(env=env)`, so environment-variable defaults
  and envvar-based behaviour apply.
- It builds
  `ShellComplete(cli, {}, prog_name or <default prog name>, "_CLICK_COMPLETE")`
  and returns `.get_completions(args, incomplete)`. This is the same
  construction click's own tests use.
- `cli.context_settings` are honoured, because `ShellComplete` builds the
  context from the command.
- Hidden commands and options are excluded, and the item `help` is filled
  exactly as in real completion.
- Exceptions raised by user `shell_complete` callbacks propagate. There is no
  `catch_exceptions` behaviour, because the helper is for asserting.

**Novelty.**

- Issue **#2299** asks for a way to test completions and is open.
- Nine PRs reference completion testing (3247, 3853, 3755, 3688, 3595, 3660,
  3633, 3619, 3532). All are docs-only and closed. None add an API.
- `def complete` is absent in `testing.py` at base and on main.
- Main's #3896 added `context_settings` to `CliRunner.invoke`. That is
  adjacent but different.
- Not crowded.

**Risk.** It is small. Keep the edge cases (string splitting, env, hidden
items) inside the spec so the task is not trivial.

---

## F4. Context-level `show_envvar` setting

**Axis:** help rendering / context configuration. **Size:** 40–60 lines.
**Difficulty:** E–M. **Module:** `core.py` (`Context.__init__`,
`Option.__init__`, `Option.get_help_extra`, `Option.get_error_hint`).

**User story.** My CLI has 40 options, all with env vars. I want to turn on
`[env var: …]` in help for every option at once with
`context_settings={"show_envvar": True}`, the same way `show_default` already
works, instead of repeating `show_envvar=True` on each option.

**Behaviours.**

- `Context.__init__` gains `show_envvar: bool | None = None`.
  - When it is None and a parent exists, it inherits the parent's value. This
    matches the `show_default` logic at `core.py` around 504–508.
  - It is stored as `ctx.show_envvar`.
- `Option.__init__`'s `show_envvar` default changes from `False` to `None`,
  meaning "defer to the context".
  - An explicit `True` or `False` on the option always wins over the context.
- `get_help_extra(ctx)` shows the env var when the option setting is True, or
  when it is None and `ctx.show_envvar` is True.
- The usage-error hint (`get_error_hint`) follows the same rule.
- Auto-prefix env vars (`auto_envvar_prefix`) are shown in help under the same
  rule they already follow.
- Default behaviour (nothing set) is unchanged, so P2P is safe.

**Novelty.**

- Issue **#2313** asked for exactly this. davidism closed it "for now" with no
  PR.
- `show_envvar` does not appear on Context at base or on main.

**Risk.**

- Do not test auto-prefix env vars in the error hint. Open bug #3914 makes
  that path inconsistent.
- `Option.to_info_dict` does not include show_envvar today. Leave that alone.

---

## F5. Render PEP 678 exception notes in `ClickException.show`

**Axis:** error rendering. **Size:** 30–50 lines. **Difficulty:** E.
**Module:** `exceptions.py` (`ClickException.show`, `UsageError.show`).

**User story.** Libraries and my own code attach context to errors with
`exc.add_note("while reading config.toml")`. Click prints only the message, so
the notes are lost. I want them printed under the `Error:` line.

**Behaviours.**

- After the existing `Error: …` line, `ClickException.show(file)` writes each
  entry of `getattr(self, "__notes__", ())` as `str(note)` on its own line, in
  order, to the same stream (stderr by default).
- `UsageError.show` (usage, hint, then the `Error:` line) does the same after
  its `Error:` line.
- No notes means byte-identical output to today.
- Non-string notes are converted with `str()`.
- Exit codes are unchanged (1 for ClickException, 2 for UsageError).
- `Abort` and `Exit` are unaffected.
- Through `CliRunner`, the notes appear in `result.output` and
  `result.stderr`.

**Novelty.**

- Issue **#2740** is open.
- There is no `__notes__` handling anywhere in click at base or on main.
- **Leak risk:** rejected-AI PR **#3589** implemented this publicly. It was
  closed and not merged. See the ranking discussion.
- Not crowded.

---

## F6. `%(prog)s` substitution in help text and epilog

**Axis:** help formatting. **Size:** 40–70 lines. **Difficulty:** M.
**Module:** `core.py` (`Command.format_help_text`, `format_epilog`, short-help
derivation).

**User story.** I want examples in my help to show the real invoked name, as
argparse does. For example: `Example: %(prog)s sync --all` should render as
`mytool remote sync --all`.

**Behaviours.**

- In `help`, `epilog` and the derived short help, the literal `%(prog)s` is
  replaced with `ctx.command_path`.
- Replacement is literal (`str.replace`), not `%`-formatting, so any other `%`
  characters are untouched and cannot raise.
- `%%(prog)s` is not special. We need to decide this and state it in the
  instruction (TODO(lead)).
- It applies to subcommands with the full path (`cli sub`).
- When help is rendered without an invoked parent, the command's own name is
  used.

**Novelty.**

- Issue **#2683** is open, with no PRs and no comments.
- No leakage and not crowded.
- Good swap if F5's leak risk is judged too high.

---

## F7. `show_range` toggle for range types

**Axis:** help rendering. **Size:** 30–50 lines. **Difficulty:** E.
**Module:** `core.py` (`Option.get_help_extra`, the `_describe_range` call
site), optionally `types.py`.

**User story.** Click always appends `x>=0` range text to help. That is
redundant when my help string already says "between 0 and 100". I want
`show_range=False` on the option, or a context-level default, to suppress it.

**Behaviours.**

- `Option(..., show_range: bool = True)`. When False, `get_help_extra` omits
  the `"range"` key.
- The help line has no range bracket.
- Errors for out-of-range values are unchanged.

**Novelty.** Issue **#2679** is open, contributors are supportive, and no PR
exists. Not crowded. It is somewhat close to F4 in axis (help extras), so do
not ship both.

---

## F8. `Context.to_args()`: normalised re-invocable arguments

**Axis:** context / introspection. **Size:** 120–200 lines. **Difficulty:** H.
**Module:** `core.py`.

**User story.** To re-exec my CLI (in a subprocess, on a remote host, or for
logging) I need the canonical argument list that reproduces `ctx.params`.

**Behaviours (sketch).**

- Returns a list of strings that, parsed again, produce the same `ctx.params`.
- Uses each option's first long name.
- Flags are emitted only when they differ from the default.
- `multiple` options are emitted repeatedly.
- Arguments are emitted last.
- Values whose source is the default are skipped.

**Novelty.**

- Issue **#1279** is open, and davidism wrote a detailed spec there in 2022.
- **Risk:** kdeldycke suggested doing this in the review of open PR #3924 on
  2026-12-01. That review is recent and the PR touches the parser, so overlap
  is likely. Not recommended.

---

## F9. Terminal width for `CliRunner`

**Axis:** testing. **Size:** 20–40 lines. **Difficulty:** E.
**Module:** `testing.py`.

**Behaviours.**

- `CliRunner(terminal_width: int | None = None)`.
- Inside `isolation()`, it sets `COLUMNS` (honoured by
  `shutil.get_terminal_size` at `formatting.py:141`) and/or passes
  `terminal_width` in the context settings.
- Help wraps at that width.

**Novelty.** Issue **#1997** is open. **Leak risk:** rejected-AI PR #3540. It
is also partly achievable today with `env={"COLUMNS": ...}` or with
`context_settings` on main (#3896). That weakens the "new behaviour" argument.
Low priority.

---

## F10. `usage` in `Command.to_info_dict`

**Axis:** introspection. **Size:** about 10 lines. **Difficulty:** E (too small).

**Novelty.** Issue **#2992**. Several PRs were closed (3180, 3276, 3816, 3864),
so it is leaked and trivial. **Reject** for the shipped five. It is kept here
for completeness.

---

## F11. Shell completion for `BOOL` parameters

**Axis:** completion. **Size:** 20–30 lines. **Difficulty:** E.
**Module:** `types.py`.

**Behaviours.**

- `BoolParamType.shell_complete` returns `CompletionItem`s for `true` and
  `false`, filtered by prefix, case-insensitively.
- Optionally it also offers `1/0/yes/no/on/off` when the prefix matches.

**Novelty.** No issue was found. Absent at base and on main. Small. Usable as a
filler task. It is weaker on "meaningful", so it would pair well with F3 as
the test vehicle.

---

## F12. "Did you mean" for invalid `Choice` values

**Axis:** error messages. **Size:** 30–50 lines. **Difficulty:** E.
**Module:** `types.py`.

**Behaviours.** Extend `get_invalid_choice_message` with a `difflib` close
match. Reuse `exceptions._format_possibilities` wording: `Did you mean 'x'?`
for one match, or `(Did you mean one of: ...?)` for several.

**Novelty.** Absent at base and on main, and no open PR exists. **Crowded:** at
least two other teams chose it. Avoid.

---

## F13. Option help sections / groups

**Axis:** help formatting. **Size:** 80–150 lines. **Difficulty:** M.

**Novelty.** Issue **#373** has been open for 11 years. Cloup and
click-option-group cover it outside click. **Crowded:** about 7 teams chose
it. Avoid.

---

## F14. `Duration` parameter type

**Axis:** types. **Size:** 60–100 lines. **Difficulty:** M.

**Novelty.** Issue **#603** is open. davidism has said he dislikes extra
built-in types (#2664). **Crowded:** about 7 teams chose it. Avoid.

---

## Rejected outright, with reasons

| Idea | Why rejected |
|---|---|
| Mutually exclusive / requires / conflicts_with constraints | Repeatedly declined (#257, #509, #1137, #2252, #2342: "see cloup"). About 9 teams chose it. |
| Command aliases | Declined (#28, #1346). About 7 teams chose it. |
| Default subcommand | #430 and #1654. click-default-group exists. Crowded. |
| Nushell completion | #2888 closed not_planned. Crowded. |
| Carapace completion | #3188 |
| `_FILE` env-var secrets | #3258 closed not_planned. About 4 teams chose it. |
| JSON-formatted errors or help | #3205 |
| Autocorrect of commands | #2710 |
| Multiple `nargs=-1` | #3652 and #2778. davidism disagreed. |
| `Path` suffix filter, `must_not_exist` | #1063, #2664, #1428. davidism prefers custom types. |
| Epilog indentation option | #2881. Rejected-AI PR #3830. |
| Prompt format customisation | #2875. Overlaps open PR #2880 (PromptBuilder). |
| Dynamic parameters | #2783. Overlaps open PR #2784. |
| NO_COLOR / FORCE_COLOR | #3022 is open but conflicts with the FAQ's stance on UI features. Rejected-AI PR #3845. |
| Anything in parser.py / argument parsing | Open PR #3924 (parser rewrite, part 2) rewrites this area. High overlap and churn. |
| LazyGroup | Documented as a recipe in `docs/complex.md`. That is a leak, and it is not new behaviour. |
| Spinner, table formatter, middleware, call_on_error, Result.json | Crowded across competitor repos, and UI features clash with the FAQ. |

---

## Ranking

Scoring (1–5 each): novelty (absent, no PR, no leak), meaningfulness, testability
(fixed outputs, no flakiness), mutation-friendliness, and axis distinctness from
the higher-ranked picks.

| Rank | Feature | Module axis | Nov | Mean | Test | Mut | Total |
|---|---|---|---|---|---|---|---|
| 1 | F1 Dynamic Choice | types / conversion | 5 | 5 | 4 | 5 | 19 |
| 2 | F2 Atomic skip_unchanged | file I/O | 5 | 4 | 5 | 5 | 19 |
| 3 | F3 CliRunner.complete | testing / completion | 5 | 4 | 5 | 4 | 18 |
| 4 | F4 Context show_envvar | context settings / help | 5 | 4 | 5 | 4 | 18 |
| 5 | F5 Exception notes | error rendering | 3 (leak) | 4 | 5 | 4 | 16 |
| 6 | F6 `%(prog)s` | help text | 5 | 3 | 5 | 3 | 16 |
| 7 | F7 show_range | help extras | 5 | 3 | 5 | 3 | 16 |
| 8 | F11 BOOL completion | completion | 4 | 2 | 5 | 3 | 14 |
| 9 | F9 CliRunner width | testing | 2 | 2 | 5 | 3 | 12 |
| 10 | F8 Context.to_args | introspection | 2 | 5 | 3 | 4 | 14, but overlap risk with PR #3924 |
| 11–14 | F12, F13, F14, F10 | — | crowded or leaked | | | | avoid |

### Recommended five (maximum variation)

1. **F1 Dynamic Choice.** Type system. Hard, and touches conversion, metavar,
   completion and prompt.
2. **F2 Atomic skip_unchanged.** Filesystem semantics, threaded through four
   call layers.
3. **F3 CliRunner.complete.** Public testing API. A new method rather than a
   new parameter.
4. **F4 Context show_envvar.** Context inheritance plus option override
   (tri-state).
5. **F5 Exception notes.** Error path and output streams. Easy, which gives a
   difficulty spread.

**Swap rule.** If the lead judges F5's leak risk (rejected PR #3589)
unacceptable, use **F6 `%(prog)s`**. It is equally easy and has zero leakage,
but it moves the axis from errors to help text.

Taken together, the five touch five different source files (`types.py`,
`_compat.py`/`utils.py`, `testing.py`, `core.py`, `exceptions.py`). They are
three change shapes: new parameter, new method, and new rendering rule. The
difficulty spread is H / M / M / E–M / E.
