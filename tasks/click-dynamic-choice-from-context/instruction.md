# Allow `click.Choice` to compute its choices from a callable at use time

Some CLIs have valid choices that depend on runtime state, such as entries in a config file, files in a project directory, or the value of an earlier option. Today the author has to write a custom `ParamType` for this, and in doing so loses everything `Choice` already provides: case-insensitive normalisation, the `[a|b|c]` metavar, shell completion and the standard invalid-choice error. `Choice` should accept a callable that produces the choices whenever they are needed.

## API

### `click.Choice(choices, case_sensitive=True)`

`choices` may now be either of the following:

- **An iterable**, as before. Behaviour is unchanged. An iterable that is also callable is still treated as static choices. The main example is an `enum.Enum` class.
- **A callable** `fn(ctx: Context | None) -> Iterable` that is not itself iterable. This makes the `Choice` *dynamic*.

For a dynamic `Choice`, the static `choices` attribute is an empty tuple. Use `get_choices` to get the choices that are in effect.

### `Choice.get_choices(ctx: Context | None) -> tuple`

This is a new public method.

- **Static `Choice`:** returns `self.choices`.
- **Dynamic `Choice`:** calls `fn(ctx)` and returns `tuple(result)`. The callable may return any iterable, including a generator.
- **No caching:** the callable is called again on every use. If state changes between two calls, the second result reflects the change. This also applies across separate invocations of the same command. For example, if an option `--pick` uses a callable that returns a shared list, and `"two"` is removed from that list after a successful `--pick two` run, the next `--pick two` invocation exits with status 2 and reports `Invalid value for '--pick': 'two' is not 'one'.`
- **Exceptions:** anything the callable raises propagates unchanged, with its original type and message. It is not wrapped in `BadParameter` or any other Click exception. For example, if the callable raises `RuntimeError("config missing")`, then `convert` raises that same `RuntimeError` whose message is exactly `config missing`.

### `Choice.to_info_dict()`

For a dynamic `Choice`, `"choices"` is `None`. All the other keys are unchanged. For example, `Choice(fn, case_sensitive=False).to_info_dict()` returns:

```python
{"param_type": "Choice", "name": "choice", "choices": None, "case_sensitive": False}
```

The output for a static `Choice` is unchanged. In the typing, the `choices` key of `ChoiceInfoDict` now allows `None`. `Choice[...]` and `ChoiceInfoDict[...]` keep working for static choices.

## Behaviour

Validation, invalid-choice messages, the help metavar, shell completion and prompts all use the choices currently in effect, as returned by `get_choices` for the context available at that point. Each is described below.

### Conversion

- `convert(value, param, ctx)` validates against `get_choices(ctx)`. When `ctx` is `None`, for example in a direct `convert("x", None, None)` call, the callable receives `None`.
- With `case_sensitive=False`, normalisation is applied to the choices returned for that call. The converted value is the original, un-normalised choice. For example, with choices `["Alpha", "Beta"]`, the input `bETA` converts to `Beta`.

### Context passed to the callable

The callable receives the `Context` of the parameter being processed. `ctx.params` therefore holds the parameters that have already been processed.

Click processes eager parameters first and then the remaining parameters in command-line order. Suppose `--target` uses a callable that reads `ctx.params["env"]`. Then `--env prod --target db` works even if `--target` is declared before `--env` in the decorators.

### Invalid-choice messages

The wording is unchanged and is computed from the choices returned for that call:

- **Several choices:** `"{value!r} is not one of {choices}."`, for example `Invalid value for '--target': 'db' is not one of 'web', 'cache'.`
- **Exactly one choice:** `"{value!r} is not {choice}."`, for example `'x' is not 'only'.`, or on the command line `Invalid value for '--pick': 'two' is not 'one'.`
- **No choices:** if the callable returns an empty iterable, `get_choices` returns `()` and every value fails with a normal `BadParameter`. Its message is `'x' is not one of .`

### Help metavar

The metavar is computed from the current choices. When help is rendered, the callable receives the real `Context`. For example, `--fruit [apple|avocado|banana]` appears in `--help`.

### Shell completion

`shell_complete(ctx, param, incomplete)` completes against the current choices, passing `ctx` to the callable. When called with `ctx=None`, the callable receives `None`. For example, with choices `apple`, `avocado` and `banana`, the incomplete value `"a"` yields `apple` and `avocado`.

### Prompts

With `show_choices=True` (the default), `click.prompt` lists the current choices.

- **Inside a command:** the callable receives that command's `Context`. For example, an option `--mode` with `prompt=True` and choices `x` and `y` displays the prompt `Mode (x, y): `. When the user enters `y`, the echoed prompt line reads `Mode (x, y): y`.
- **Outside any command:** the callable receives `None`. For example, `click.prompt("Pick", type=Choice(fn))` displays `Pick (a, b): `.

Static `Choice` prompts are unchanged.

### Handling `None`

The callable is called with `ctx=None` whenever no context is available, so it must tolerate `None`.

## Example

```python
TARGETS = {"prod": ["db", "web"], "dev": ["web", "cache"]}

@click.command()
@click.option("--env", type=click.Choice(["prod", "dev"]))
@click.option(
    "--target",
    type=click.Choice(lambda ctx: TARGETS[ctx.params["env"]] if ctx else []),
)
def deploy(env, target):
    click.echo(f"{env}:{target}")
```

`deploy --env dev --target db` fails with:

`Error: Invalid value for '--target': 'db' is not one of 'web', 'cache'.`
