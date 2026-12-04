# Add `CliRunner.complete()` to get shell completion items in tests

To test the completions of a Click application today, I have to set the `_PROG_COMPLETE` environment variable, invoke the command, and parse shell-specific output. The alternative is to reach into the shell completion machinery myself. Both approaches are brittle and noisy. `CliRunner` already makes invoking commands easy, so it should make completion easy too. I want to call `runner.complete(cli, "sub --na")` and get the completion items back directly, so I can assert on them.

## API

Add a new public method to `click.testing.CliRunner`:

```python
def complete(
    self,
    cli: Command,
    args: str | cabc.Sequence[str] | None = None,
    incomplete: str = "",
    *,
    env: cabc.Mapping[str, str | None] | None = None,
    prog_name: str | None = None,
) -> list[CompletionItem[t.Any]]: ...
```

- `cli`: the command or group to complete.
- `args`: the arguments that come before the word being completed.
  - A sequence of strings is used as given. The caller's sequence must not be mutated.
  - A string is split with `shlex.split`, so `"'Ada Lovelace'"` becomes the single argument `Ada Lovelace`. For example, if a command takes a `name` argument followed by a `title` argument whose `shell_complete` callback returns `f"{ctx.params['name']}-{incomplete}"`, then completing args `"'Ada Lovelace'"` with incomplete `"dr"` yields the single value `Ada Lovelace-dr`.
  - `None` is treated as an empty list.
- `incomplete`: the partial word being completed. Defaults to `""`.
- `env`: environment overrides. It is keyword-only and uses the same semantics as the `env` argument of `CliRunner.invoke`.
- `prog_name`: the program name used as the root context's `info_name`. It is keyword-only. When omitted, it defaults to `self.get_default_prog_name(cli)`, so for a command named `tool` the root context's `info_name` is `"tool"`.

The method returns a plain `list` (exactly `list`, not a subclass or generator) of `click.shell_completion.CompletionItem` objects. The result does not depend on any shell or output format. Add a docstring with `.. versionadded:: 8.6`.

## Behaviour

- **Same results as real completion.** Results must match what Click's real shell completion produces for the same command line. This has the following consequences:
  - Items appear in the same order as real completion. Subcommands are listed in sorted name order. Options are listed in declaration order, with the help option last. Choice values keep their declared order.
  - Hidden commands and hidden options are excluded.
  - Each item's `type` is filled in as in real completion, for example `"plain"`.
  - Each item's `help` is filled in as in real completion. For a subcommand, it comes from the command's short help, for example `"Say hello to someone."`. For an option, it comes from the option's `help`. The built-in help option gets `"Show this message and exit."`.
  - Choice completion works. Completing `paint --color` with incomplete `"g"` yields only `green`.
  - Values of earlier arguments are available to callbacks through `ctx.params`.
- **Context settings are honoured.** `cli.context_settings` is applied. For example, with `context_settings={"help_option_names": ["-h", "--assist"]}`, completing `"--"` offers `--assist` (help `"Show this message and exit."`) after the command's own options.
- **Environment.** The `env` overrides are in effect for the duration of the call.
  - Envvar-backed option defaults apply. For an option declared with `envvar="APP_ZONE"` and `env={"APP_ZONE": "eu"}`, `ctx.params["zone"] == "eu"` inside a `shell_complete` callback.
  - `os.environ` reflects `env` while completing.
  - After the call returns, the environment is restored, and variables that were added are no longer present. This also holds when the call raises.
- **Exceptions propagate unchanged.** Any exception raised by a user `shell_complete` callback propagates out of `complete()` as the very same exception object, with no wrapping or conversion. For example, if a callback raises `LookupError("no completions for 'x'")`, calling `complete()` raises that same `LookupError` instance, and its message is still `no completions for 'x'`. `complete()` has no `catch_exceptions` parameter.

## Backwards compatibility

Existing `CliRunner` methods (`invoke`, `isolation`, `get_default_prog_name`, and so on) and the existing shell completion behaviour are unchanged.

## Example

```python
from click.testing import CliRunner

@click.group()
def cli():
    pass

@cli.command()
@click.option("--name", help="Who to greet.")
def greet(name):
    pass

runner = CliRunner()
items = runner.complete(cli, ["greet"], "--na")
assert [(i.value, i.help) for i in items] == [("--name", "Who to greet.")]
```
