import os

import pytest

import click
from click.shell_completion import CompletionItem


def _summary(items):
    return [(item.value, item.type, item.help) for item in items]


def test_complete_none_args_lists_visible_subcommands_with_help(runner):
    @click.group()
    def cli():
        pass

    @cli.command(short_help="Say hello to someone.")
    def greet():
        pass

    @cli.command(short_help="Wave goodbye.")
    def bye():
        pass

    @cli.command(hidden=True, short_help="Not for you.")
    def secret():
        pass

    items = runner.complete(cli)
    assert type(items) is list
    assert all(isinstance(item, CompletionItem) for item in items)
    assert _summary(items) == [
        ("bye", "plain", "Wave goodbye."),
        ("greet", "plain", "Say hello to someone."),
    ]


def test_complete_options_exclude_hidden_and_carry_help(runner):
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--name", help="Who to greet.")
    @click.option("--loud", is_flag=True, help="Shout.")
    @click.option("--debug", is_flag=True, hidden=True, help="Internal.")
    def greet(name, loud, debug):
        pass

    items = runner.complete(cli, ["greet"], "--")
    assert _summary(items) == [
        ("--name", "plain", "Who to greet."),
        ("--loud", "plain", "Shout."),
        ("--help", "plain", "Show this message and exit."),
    ]


def test_complete_string_and_list_args_are_equivalent(runner):
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--color", type=click.Choice(["red", "green", "blue"]))
    def paint(color):
        pass

    from_string = runner.complete(cli, "paint --color")
    assert [item.value for item in from_string] == ["red", "green", "blue"]

    args = ["paint", "--color"]
    from_list = runner.complete(cli, args, "g")
    assert [item.value for item in from_list] == ["green"]
    assert args == ["paint", "--color"]


def test_complete_string_args_are_split_with_shlex(runner):
    def complete_title(ctx, param, incomplete):
        return [CompletionItem(f"{ctx.params['name']}-{incomplete}")]

    @click.command()
    @click.argument("name")
    @click.argument("title", shell_complete=complete_title)
    def cli(name, title):
        pass

    items = runner.complete(cli, "'Ada Lovelace'", "dr")
    assert [item.value for item in items] == ["Ada Lovelace-dr"]


def test_complete_env_is_visible_and_restored(runner, monkeypatch):
    monkeypatch.delenv("APP_ZONE", raising=False)
    monkeypatch.delenv("APP_SUFFIX", raising=False)

    def complete_region(ctx, param, incomplete):
        return [CompletionItem(f"{ctx.params['zone']}/{os.environ['APP_SUFFIX']}")]

    @click.command()
    @click.option("--zone", envvar="APP_ZONE")
    @click.argument("region", shell_complete=complete_region)
    def cli(zone, region):
        pass

    items = runner.complete(cli, env={"APP_ZONE": "eu", "APP_SUFFIX": "west"})
    assert [item.value for item in items] == ["eu/west"]
    assert "APP_ZONE" not in os.environ
    assert "APP_SUFFIX" not in os.environ


def test_complete_honours_context_settings(runner):
    @click.command(context_settings={"help_option_names": ["-h", "--assist"]})
    @click.option("--verbose", is_flag=True, help="Talk more.")
    def cli(verbose):
        pass

    items = runner.complete(cli, None, "--")
    assert _summary(items) == [
        ("--verbose", "plain", "Talk more."),
        ("--assist", "plain", "Show this message and exit."),
    ]


def test_complete_prog_name_default_and_override(runner):
    def complete_prog(ctx, param, incomplete):
        return [CompletionItem(ctx.find_root().info_name)]

    @click.command()
    @click.argument("target", shell_complete=complete_prog)
    def tool(target):
        pass

    assert [item.value for item in runner.complete(tool)] == ["tool"]
    items = runner.complete(tool, prog_name="custom")
    assert [item.value for item in items] == ["custom"]


def test_complete_callback_exception_propagates_unchanged(runner, monkeypatch):
    monkeypatch.delenv("APP_TOKEN", raising=False)
    error = LookupError("no completions for 'x'")

    def complete_fail(ctx, param, incomplete):
        raise error

    @click.command()
    @click.argument("item", shell_complete=complete_fail)
    def cli(item):
        pass

    with pytest.raises(LookupError) as exc_info:
        runner.complete(cli, [], "x", env={"APP_TOKEN": "secret"})

    assert exc_info.value is error
    assert str(exc_info.value) == "no completions for 'x'"
    assert "APP_TOKEN" not in os.environ
