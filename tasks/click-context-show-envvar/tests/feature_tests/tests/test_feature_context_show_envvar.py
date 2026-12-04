import pytest

import click


def test_context_show_envvar_attribute_and_option_default():
    cmd = click.Command("cli")
    assert click.Context(cmd).show_envvar is None
    assert click.Context(cmd, show_envvar=True).show_envvar is True
    assert click.Context(cmd, show_envvar=False).show_envvar is False
    assert click.Option(["--name"]).show_envvar is None


@pytest.mark.parametrize("parent_value", [True, False])
def test_context_show_envvar_inherited_from_parent(parent_value):
    parent = click.Context(click.Group("cli"), show_envvar=parent_value)
    child = click.Context(click.Command("sub"), parent=parent, info_name="sub")
    assert child.show_envvar is parent_value

    override = click.Context(
        click.Command("sub"), parent=parent, info_name="sub", show_envvar=False
    )
    assert override.show_envvar is False


@pytest.mark.parametrize(
    ("option_value", "ctx_value", "expected"),
    [
        (None, True, ("--name TEXT", "[env var: NAME]")),
        (None, False, ("--name TEXT", "")),
        (None, None, ("--name TEXT", "")),
        (False, True, ("--name TEXT", "")),
        (True, False, ("--name TEXT", "[env var: NAME]")),
    ],
)
def test_help_record_resolution(option_value, ctx_value, expected):
    opt = click.Option(["--name"], envvar="NAME", show_envvar=option_value)
    ctx = click.Context(click.Command("cli"), show_envvar=ctx_value)
    assert opt.get_help_record(ctx) == expected


def test_context_settings_show_envvar_in_help(runner):
    @click.command(context_settings={"show_envvar": True})
    @click.option("--name", envvar="APP_NAME", help="Your name.")
    @click.option("--port", envvar=["APP_PORT", "PORT"], show_envvar=False)
    def cli(name, port):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "--name TEXT  Your name.  [env var: APP_NAME]" in result.output
    assert "APP_PORT" not in result.output
    assert "[env var" not in result.output.split("--port")[1]


def test_group_context_settings_inherited_by_subcommand_help(runner):
    @click.group(context_settings={"show_envvar": True})
    def cli():
        pass

    @cli.command()
    @click.option("--token", envvar="TOKEN")
    def sub(token):
        pass

    result = runner.invoke(cli, ["sub", "--help"])
    assert result.exit_code == 0, result.output
    assert "--token TEXT  [env var: TOKEN]" in result.output


def test_auto_envvar_prefix_follows_context_setting():
    opt = click.Option(["--name"])
    cmd = click.Command("cli", params=[opt])
    ctx = click.Context(cmd, auto_envvar_prefix="app", show_envvar=True)
    assert opt.get_help_extra(ctx) == {"envvars": ("APP_NAME",)}

    hidden = click.Option(["--name"], show_envvar=False)
    assert hidden.get_help_extra(ctx) == {}


def test_error_hint_follows_context_setting():
    opt = click.Option(["--name"], envvar=["NAME", "ALT_NAME"])
    ctx = click.Context(click.Command("cli"), show_envvar=True)
    assert opt.get_error_hint(ctx) == "'--name' (env var: 'NAME', 'ALT_NAME')"
    assert opt.get_error_hint(None) == "'--name'"

    explicit_off = click.Option(["--name"], envvar="NAME", show_envvar=False)
    assert explicit_off.get_error_hint(ctx) == "'--name'"


def test_missing_option_error_lists_envvar_from_context(runner):
    @click.command(context_settings={"show_envvar": True})
    @click.option("--name", envvar="NAME", required=True)
    def cli(name):
        pass

    result = runner.invoke(cli, [], env={"NAME": None})
    assert result.exit_code == 2
    assert "Error: Missing option '--name' (env var: 'NAME')." in result.output


@pytest.mark.parametrize("envvar", [[], ""])
def test_empty_envvar_not_shown_with_context_setting(runner, envvar):
    @click.command(context_settings={"show_envvar": True})
    @click.option("--name", envvar=envvar, required=True)
    def cli(name):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "--name TEXT  [required]" in result.output
    assert "env var" not in result.output

    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert "Error: Missing option '--name'." in result.output


def test_info_dict_does_not_report_show_envvar():
    opt = click.Option(["--name"], envvar="NAME")
    ctx = click.Context(click.Command("cli", params=[opt]), show_envvar=True)
    info = ctx.to_info_dict()
    (param_info,) = [p for p in info["command"]["params"] if p["name"] == "name"]
    assert "show_envvar" not in param_info
    assert param_info["envvar"] == "NAME"
