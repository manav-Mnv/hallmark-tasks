import pytest

import click
from click.exceptions import BadParameter


def test_get_choices_calls_callable_and_returns_tuple():
    received = []

    def choices(ctx):
        received.append(ctx)
        return (c for c in ["a", "b"])

    choice = click.Choice(choices)
    assert choice.get_choices(None) == ("a", "b")
    assert received == [None]


def test_get_choices_is_not_cached(runner):
    state = ["one"]
    choice = click.Choice(lambda ctx: state)

    assert choice.get_choices(None) == ("one",)
    state.append("two")
    assert choice.get_choices(None) == ("one", "two")

    @click.command()
    @click.option("--pick", type=choice)
    def cli(pick):
        click.echo(f"pick={pick}")

    result = runner.invoke(cli, ["--pick", "two"])
    assert result.exit_code == 0, result.output
    assert result.output == "pick=two\n"

    state.remove("two")
    result = runner.invoke(cli, ["--pick", "two"])
    assert result.exit_code == 2
    assert "Invalid value for '--pick': 'two' is not 'one'." in result.output


def test_choices_depend_on_earlier_option(runner):
    targets = {"prod": ["db", "web"], "dev": ["web", "cache"]}

    def target_choices(ctx):
        return targets[ctx.params["env"]]

    @click.command()
    @click.option("--target", type=click.Choice(target_choices))
    @click.option("--env", type=click.Choice(["prod", "dev"]))
    def cli(target, env):
        click.echo(f"{env}:{target}")

    result = runner.invoke(cli, ["--env", "prod", "--target", "db"])
    assert result.exit_code == 0, result.output
    assert result.output == "prod:db\n"

    result = runner.invoke(cli, ["--env", "dev", "--target", "db"])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--target': 'db' is not one of 'web', 'cache'."
        in result.output
    )


def test_case_insensitive_returns_original_choice(runner):
    @click.command()
    @click.option(
        "--name",
        type=click.Choice(lambda ctx: ["Alpha", "Beta"], case_sensitive=False),
    )
    def cli(name):
        click.echo(name)

    result = runner.invoke(cli, ["--name", "bETA"])
    assert result.exit_code == 0, result.output
    assert result.output == "Beta\n"


def test_invalid_messages_single_and_empty():
    single = click.Choice(lambda ctx: ["only"])
    with pytest.raises(BadParameter) as exc_info:
        single.convert("x", None, None)
    assert exc_info.value.message == "'x' is not 'only'."

    empty = click.Choice(lambda ctx: [])
    assert empty.get_choices(None) == ()
    with pytest.raises(BadParameter) as exc_info:
        empty.convert("x", None, None)
    assert exc_info.value.message == "'x' is not one of ."


def test_callable_exception_propagates_unchanged():
    def broken(ctx):
        raise RuntimeError("config missing")

    choice = click.Choice(broken)
    with pytest.raises(RuntimeError, match="^config missing$") as exc_info:
        choice.convert("a", None, None)
    assert not isinstance(exc_info.value, BadParameter)


def test_to_info_dict_dynamic():
    choice = click.Choice(lambda ctx: ["a"], case_sensitive=False)
    assert choice.to_info_dict() == {
        "param_type": "Choice",
        "name": "choice",
        "choices": None,
        "case_sensitive": False,
    }


def test_help_metavar_and_shell_complete_without_context(runner):
    received = []

    def choices(ctx):
        received.append(ctx)
        return ["apple", "avocado", "banana"]

    choice = click.Choice(choices)

    @click.command()
    @click.option("--fruit", type=choice)
    def cli(fruit):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "--fruit [apple|avocado|banana]" in result.output
    assert all(isinstance(c, click.Context) for c in received)

    received.clear()
    items = choice.shell_complete(None, click.Option(["--fruit"]), "a")
    assert [item.value for item in items] == ["apple", "avocado"]
    assert received == [None]


def test_prompt_shows_dynamic_choices_with_context(runner):
    received = []

    def choices(ctx):
        received.append(ctx)
        return ["x", "y"]

    @click.command()
    @click.option("--mode", prompt=True, type=click.Choice(choices))
    def cli(mode):
        click.echo(f"mode={mode}")

    result = runner.invoke(cli, input="y\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Mode (x, y): y\nmode=y\n"
    assert received
    assert all(isinstance(c, click.Context) for c in received)


def test_prompt_without_context_passes_none(monkeypatch):
    received = []
    shown = []

    def choices(ctx):
        received.append(ctx)
        return ["a", "b"]

    def fake_input(text):
        shown.append(text)
        return "b"

    monkeypatch.setattr(click.termui, "visible_prompt_func", fake_input)
    result = click.prompt("Pick", type=click.Choice(choices))
    assert result == "b"
    assert shown == ["Pick (a, b): "]
    assert received and all(c is None for c in received)


def test_dynamic_metavar_without_show_choices_matches_static(runner):
    def make_cli(choice_type):
        @click.command()
        @click.option("--mode", type=choice_type, show_choices=False)
        def cli(mode):
            pass

        return cli

    static_result = runner.invoke(make_cli(click.Choice(["x", "y"])), ["--help"])
    dynamic_result = runner.invoke(
        make_cli(click.Choice(lambda ctx: ["x", "y"])), ["--help"]
    )

    assert static_result.exit_code == 0, static_result.output
    assert dynamic_result.exit_code == 0, dynamic_result.output
    assert dynamic_result.output == static_result.output


def test_dynamic_metavar_without_show_choices_receives_context(runner):
    received = []

    def choices(ctx):
        received.append(ctx)
        return [1, 2]

    @click.command()
    @click.option("--level", type=click.Choice(choices), show_choices=False)
    def cli(level):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert received
    assert all(isinstance(c, click.Context) for c in received)
