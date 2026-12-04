import click
from click.shell_completion import ShellComplete


def test_help_text_prog_replaced_with_invoked_name(runner):
    @click.command("mytool", help="Example: %(prog)s sync --all")
    def cli():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Usage: mytool [OPTIONS]\n"
        "\n"
        "  Example: mytool sync --all\n"
        "\n"
        "Options:\n"
        "  --help  Show this message and exit.\n"
    )


def test_epilog_prog_replaced(runner):
    @click.command("mytool", epilog="See '%(prog)s --help' for details.")
    def cli():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Usage: mytool [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --help  Show this message and exit.\n"
        "\n"
        "  See 'mytool --help' for details.\n"
    )


def test_subcommand_uses_full_command_path(runner):
    @click.group("mytool")
    def cli():
        pass

    @cli.group()
    def remote():
        pass

    @remote.command(help="Example: %(prog)s --all", epilog="Try %(prog)s -h.")
    def sync():
        pass

    result = runner.invoke(cli, ["remote", "sync", "--help"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert "  Example: mytool remote sync --all" in lines
    assert "  Try mytool remote sync -h." in lines
    assert "%(prog)s" not in result.output


def test_derived_short_help_in_group_listing(runner):
    @click.group("mytool")
    def cli():
        pass

    @cli.command(help="Example: %(prog)s --all")
    def sync():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "  sync  Example: mytool sync --all" in result.output.splitlines()


def test_get_short_help_str_with_ctx():
    cmd = click.Command("sync", help="Run %(prog)s now. More details follow.")
    ctx = click.Context(cmd, info_name="sync")
    assert cmd.get_short_help_str(ctx=ctx) == "Run sync now."


def test_no_parent_uses_command_name():
    cmd = click.Command("tool", help="Use %(prog)s and %(prog)s again.")
    ctx = click.Context(cmd, info_name=cmd.name)
    formatter = ctx.make_formatter()
    cmd.format_help_text(ctx, formatter)
    # A fresh formatter writes no leading blank line for the first paragraph.
    assert formatter.getvalue() == "  Use tool and tool again.\n"


def test_other_percent_characters_untouched_and_never_raise(runner):
    @click.command("mytool", help="100% of %(prog)s: %d %s %(name)s %")
    def cli():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exception is None
    assert result.exit_code == 0
    assert "  100% of mytool: %d %s %(name)s %" in result.output.splitlines()


def test_double_percent_is_not_an_escape(runner):
    @click.command("mytool", help="Literal %%(prog)s here.")
    def cli():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "  Literal %mytool here." in result.output.splitlines()


def test_substitution_after_deprecation_label(runner):
    @click.group("mytool")
    def cli():
        pass

    @cli.command(help="Use %(prog)s.", deprecated="use %(prog)s-new")
    def old():
        pass

    result = runner.invoke(cli, ["old", "--help"])
    assert result.exit_code == 0, result.output
    assert (
        "  Use mytool old. (DEPRECATED: use mytool old-new)"
        in result.output.splitlines()
    )

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert (
        "  old  Use mytool old. (DEPRECATED: use mytool old-new)"
        in result.output.splitlines()
    )


def _completions(cli, args, incomplete):
    comp = ShellComplete(cli, {}, cli.name, "_CLICK_COMPLETE")
    return comp.get_completions(args, incomplete)


def test_group_completion_help_substitutes_prog():
    @click.group("mytool")
    def cli():
        pass

    @cli.command(help="Example: %(prog)s --all")
    def sync():
        pass

    items = _completions(cli, [], "sy")
    assert [(item.value, item.help) for item in items] == [
        ("sync", "Example: mytool sync --all")
    ]


def test_get_short_help_str_default_limit_is_45():
    help_text = "Synchronise every remote branch with the host!"
    assert len(help_text) == 46
    cmd = click.Command("sync", help=help_text)
    assert cmd.get_short_help_str() == cmd.get_short_help_str(45)
    ctx = click.Context(cmd, info_name="sync")
    assert cmd.get_short_help_str(ctx=ctx) == cmd.get_short_help_str(45, ctx=ctx)


def test_chained_group_completion_help_substitutes_prog():
    @click.group("mytool", chain=True)
    def cli():
        pass

    @cli.command()
    def first():
        pass

    @cli.command(help="Example: %(prog)s --all")
    def sync():
        pass

    items = _completions(cli, ["first"], "sy")
    assert [(item.value, item.help) for item in items] == [
        ("sync", "Example: mytool sync --all")
    ]


def test_get_short_help_str_without_ctx_unchanged():
    cmd = click.Command("sync", help="Run %(prog)s now. More details follow.")
    expected = cmd.get_short_help_str()
    assert "%(prog)s" in expected
    assert cmd.get_short_help_str(ctx=None) == expected
    assert cmd.get_short_help_str(45, ctx=None) == cmd.get_short_help_str(45)
