# Substitute `%(prog)s` with the command path in help text and epilog

CLI authors often put usage examples in a command's help, such as `Example: mytool remote sync --all`. Hard-coding the program name makes these examples wrong when the tool is installed under a different name, invoked through an alias, or nested under another group. `argparse` solves this with the `%(prog)s` placeholder. Click should support the same placeholder so that help text always shows the name the user actually typed.

## Behaviour

Every literal occurrence of `%(prog)s` in a command's help output is replaced with `ctx.command_path` (`Context.command_path`) of the command's context. This applies to:

- **Help text.** `Command.format_help_text(ctx, formatter)` substitutes in the text it writes. The help is truncated at the first form feed and the deprecation label is appended as it is today. Substitution then runs on that result, before wrapping. This means a placeholder in a `deprecated="..."` reason string is substituted too.
- **Epilog.** `Command.format_epilog(ctx, formatter)` substitutes in the epilog.
- **Derived short help.** See the API change below.

Substitution rules:

- It is a plain literal string replacement, not `%`-formatting. Any other `%` sequence, such as `100%`, `%d`, `%s`, `%(name)s` or a trailing `%`, is left untouched. Rendering help must never raise because of `%` characters. For example, a command named `mytool` with `help="100% of %(prog)s: %d %s %(name)s %"` shows this help line under `mytool --help`:

  ```
    100% of mytool: %d %s %(name)s %
  ```

- `%%(prog)s` is **not** an escape. Its inner `%(prog)s` is replaced, so `Literal %%(prog)s here.` renders as `Literal %mytool here.` for a command invoked as `mytool`.
- Subcommands get their full path. For `sync` under `remote` under `mytool`, `%(prog)s` becomes `mytool remote sync`.
- With no parent context, `command_path` is simply the context's `info_name`, normally the command's own name.
- Help text and epilogs that do not contain `%(prog)s` render exactly as before.

## API change: `Command.get_short_help_str`

New signature:

```python
def get_short_help_str(self, limit: int = 45, ctx: Context | None = None) -> str
```

- `ctx` is a new optional, keyword-usable parameter: the context of *this* command.
- When `ctx` is given and the short help is derived from `help` (no explicit `short_help`), every `%(prog)s` in `help` is replaced with `ctx.command_path` **before** the text is shortened. Any `%(prog)s` in the deprecation label is replaced the same way.
- An explicit `short_help` is used as-is, without substitution.
- When `ctx` is `None`, the behaviour is unchanged.

Example: for `Command("sync", help="Run %(prog)s now. More details follow.")` with `ctx = Context(cmd, info_name="sync")`, `cmd.get_short_help_str(ctx=ctx)` returns `Run sync now.`

## Group command listings and completion

When a `Group` lists its subcommands in `--help`, each subcommand's short help is computed with a context for that subcommand. The context's `info_name` is the name under which the subcommand is listed, and its parent is the group's context. As a result, `%(prog)s` in a subcommand's derived short help expands to the group's command path followed by the subcommand name.

For example, take group `mytool` with a subcommand `sync` whose `help` is `Example: %(prog)s --all`. Running `mytool --help` lists:

```
  sync  Example: mytool sync --all
```

Take a subcommand `old` with `help="Use %(prog)s."` and `deprecated="use %(prog)s-new"`. Running `mytool old --help` shows the help line `  Use mytool old. (DEPRECATED: use mytool old-new)`. The listing in `mytool --help` shows `  old  Use mytool old. (DEPRECATED: use mytool old-new)`.

Shell completion help for subcommand names is computed the same way.

## Example

```python
@click.command("mytool", help="Example: %(prog)s sync --all",
               epilog="See '%(prog)s --help' for details.")
def cli():
    pass
```

`mytool --help` prints:

```
Usage: mytool [OPTIONS]

  Example: mytool sync --all

Options:
  --help  Show this message and exit.

  See 'mytool --help' for details.
```

## Backwards compatibility

- Existing calls such as `get_short_help_str()` and `get_short_help_str(limit)` keep working unchanged.
- Help output for text without `%(prog)s` is byte-for-byte identical to today.
