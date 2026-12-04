# Add a context-level `show_envvar` setting inherited by options

Some CLIs have dozens of options, and each one reads an environment variable. To list those variables in `--help`, authors currently have to write `show_envvar=True` on every option. Defaults already have a context-wide switch: `context_settings={"show_default": True}` shows defaults for every option, and subcommands inherit it. Environment variables should work the same way. One setting on a command or group would document every variable, and individual options could still opt out.

## API

### `click.Context`

- `Context.__init__` gains a keyword parameter `show_envvar: bool | None = None`.
- The value is stored as the public attribute `ctx.show_envvar`.
- Inheritance follows the same rule as `show_default`:
  - If `show_envvar` is `None` and a parent context exists, the context takes the parent's `show_envvar` value.
  - An explicit `True` or `False` on the child is kept as given. For example, a child created with `show_envvar=False` under a `True` parent has `False`.
  - With no parent and no value, `ctx.show_envvar` is `None`.
- The setting can be passed through `context_settings={"show_envvar": True}` on `@click.command` and `@click.group`. A group's setting applies to its subcommands' contexts.

### `click.Option`

- The default of the `show_envvar` parameter changes from `False` to `None`.
  - `click.Option(["--name"]).show_envvar` is `None`.
  - `None` means "defer to the context".
- An explicit `True` or `False` on the option always overrides the context setting.

### Resolution rule

An option's env var is shown when either of these holds:

- the option's `show_envvar` is `True`, or
- the option's `show_envvar` is `None` and the context's `show_envvar` is `True`.

In every other case it is not shown. This includes a context value of `False` or `None`, and a missing context (`ctx` is `None`).

## Where the rule applies

### `Option.get_help_extra(ctx)` and `Option.get_help_record(ctx)`

Help output uses the existing format. For `click.Option(["--name"], envvar="NAME")`:

- When shown, `get_help_record(ctx)` returns `("--name TEXT", "[env var: NAME]")`.
- When not shown, it returns `("--name TEXT", "")`.

### Auto-prefixed env vars

Env vars derived from `auto_envvar_prefix` follow the same rule. Take `click.Option(["--name"])` in a context created with `auto_envvar_prefix="app", show_envvar=True`:

- `get_help_extra(ctx)` returns `{"envvars": ("APP_NAME",)}`.
- The same option with `show_envvar=False` returns `{}`.

### `Option.get_error_hint(ctx)`

This applies to options with an explicit `envvar`. For `envvar=["NAME", "ALT_NAME"]` in a context with `show_envvar=True`:

- The hint is `'--name' (env var: 'NAME', 'ALT_NAME')`.
- `get_error_hint(None)` returns `'--name'`.
- An option with explicit `show_envvar=False` returns `'--name'` even when the context enables the setting.

For example, consider a required option `--name` with `envvar="NAME"` on a command with `context_settings={"show_envvar": True}`. When it is invoked without the option and without `NAME` in the environment, it exits with code 2 and prints `Error: Missing option '--name' (env var: 'NAME').`

## Unchanged behaviour

- **Empty `envvar` (`[]` or `""`):** no env var is shown, even when the context enables `show_envvar`. For a required `--name` option with an empty `envvar`:
  - Help shows `--name TEXT  [required]` and contains no `env var` text.
  - Invoking without the option prints `Error: Missing option '--name'.`
- **Nothing set anywhere:** behaviour is the same as before. No env vars appear in help or error hints.
- **`Option.to_info_dict`:** unchanged. It does not gain a `show_envvar` key, and still reports `envvar` as before.

## Example

```python
@click.group(context_settings={"show_envvar": True})
def cli():
    pass

@cli.command()
@click.option("--name", envvar="APP_NAME", help="Your name.")
@click.option("--port", envvar=["APP_PORT", "PORT"], show_envvar=False)
@click.option("--token", envvar="TOKEN")
def sub(name, port, token):
    pass
```

`cli sub --help` shows:

- `--name TEXT  Your name.  [env var: APP_NAME]`
- `--token TEXT  [env var: TOKEN]`
- The `--port` line has no env var annotation, and `APP_PORT` does not appear anywhere in the output.

Applying the same `context_settings` directly to a single `@click.command` produces the same result.
