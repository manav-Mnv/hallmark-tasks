## Public API (top-level exports)
Abort (click.exceptions), Argument (click.core), BOOL (click.types), BadArgumentUsage (click.exceptions), BadOptionUsage (click.exceptions), BadParameter (click.exceptions), Choice (click.types), ClickException (click.exceptions), Command (click.core), CommandCollection (click.core), Context (click.core), DateTime (click.types), FLOAT (click.types), File (click.types), FileError (click.exceptions), FloatRange (click.types), Group (click.core), HelpFormatter (click.formatting), INT (click.types), IntRange (click.types), MissingParameter (click.exceptions), NoSuchCommand (click.exceptions), NoSuchOption (click.exceptions), Option (click.core), ParamType (click.types), Parameter (click.core), ParameterSource (click.core), Path (click.types), STRING (click.types), Tuple (click.types), UNPROCESSED (click.types), UUID (click.types), UsageError (click.exceptions), argument (click.decorators), clear (click.termui), command (click.decorators), confirm (click.termui), confirmation_option (click.decorators), custom_version_option (click.decorators), echo (click.utils), echo_via_pager (click.termui), edit (click.termui), format_filename (click.utils), get_app_dir (click.utils), get_current_context (click.globals), get_pager_file (click.termui), getchar (click.termui), group (click.decorators), help_option (click.decorators), launch (click.termui), make_pass_decorator (click.decorators), open_file (click.utils), option (click.decorators), pass_context (click.decorators), pass_obj (click.decorators), password_option (click.decorators), pause (click.termui), progressbar (click.termui), prompt (click.termui), secho (click.termui), style (click.termui), unstyle (click.termui), version_option (click.decorators), wrap_text (click.formatting)

## Source modules
### src/click/__init__.py — Click is a simple Python module inspired by the stdlib optparse to make
### src/click/_compat.py
- def is_ascii_encoding(encoding: str) -> bool — Checks if a given encoding is ascii.
- def get_best_encoding(stream: t.IO[t.Any]) -> str — Returns the default stream encoding if not found.
- def get_binary_stdin() -> t.BinaryIO
- def get_binary_stdout() -> t.BinaryIO
- def get_binary_stderr() -> t.BinaryIO
- def get_text_stdin(encoding: str | None=None, errors: str | None=None) -> t.TextIO
- def get_text_stdout(encoding: str | None=None, errors: str | None=None) -> t.TextIO
- def get_text_stderr(encoding: str | None=None, errors: str | None=None) -> t.TextIO
- def open_stream(filename: str | os.PathLike[str], mode: str='r', encoding: str | None=None, errors: str | None='strict', atomic: bool=False) -> tuple[t.IO[t.Any], bool]
- def strip_ansi(value: str) -> str
- def should_strip_ansi(stream: t.IO[t.Any] | None=None, color: bool | None=None) -> bool
- def term_len(x: str) -> int
- def isatty(stream: t.IO[t.Any]) -> bool
### src/click/_termui_impl.py — This module contains implementations for the termui module. To keep the
- class ProgressBar(t.Generic[V])
  methods: __init__, render_finish, pct, time_per_iteration, eta, format_eta, format_pos, format_pct, format_bar, format_progress_line, render_progress, make_step, update, finish, generator
- def get_pager_file(color: bool | None=None) -> t.Generator[t.TextIO, None, None] — Context manager.
- class Editor()
  methods: __init__, get_editor, edit_files, edit, edit, edit
- def open_url(url: str, wait: bool=False, locate: bool=False) -> int
### src/click/_textwrap.py
- class TextWrapper(textwrap.TextWrapper) — ``textwrap.TextWrapper`` variant that measures widths by visible
  methods: extra_indent, indent_only
### src/click/_utils.py
- class Sentinel(enum.Enum) — Enum used to define sentinel values.
### src/click/_winconsole.py
- class ConsoleStream()
  methods: __init__, name, write, writelines, isatty
### src/click/core.py
- def batch(iterable: cabc.Iterable[V], batch_size: int) -> list[tuple[V, ...]]
- def augment_usage_errors(ctx: Context, param: Parameter | None=None) -> cabc.Generator[None] — Context manager that attaches extra information to exceptions.
- def iter_params_for_processing(invocation_order: cabc.Sequence[Parameter], declaration_order: cabc.Sequence[Parameter]) -> list[Parameter] — Returns all declared parameters in the order they should be processed.
- class ParameterSource(enum.IntEnum) — This is an :class:`~enum.IntEnum` that indicates the source of a
- class Context() — The context is a special internal object that holds state relevant
  methods: __init__, protected_args, to_info_dict, scope, meta, make_formatter, with_resource, call_on_close, close, command_path, find_root, find_object, ensure_object, lookup_default, lookup_default, lookup_default, fail, abort, exit, get_usage, get_help, invoke, invoke, invoke, forward, set_parameter_source, get_parameter_source
- class Command() — Commands are the basic building block of command line interfaces in
  methods: __init__, to_info_dict, get_usage, get_params, format_usage, collect_usage_pieces, get_help_option_names, get_help_option, make_parser, get_help, get_short_help_str, format_help, format_help_text, format_options, format_arguments, format_epilog, make_context, parse_args, invoke, shell_complete, main, main, main
- class Group(Command) — A group is a command that nests other commands (or more groups).
  methods: __init__, to_info_dict, add_command, command, command, command, group, group, group, result_callback, get_command, list_commands, collect_usage_pieces, format_options, format_commands, parse_args, invoke, resolve_command, shell_complete
- class CommandCollection(Group) — A :class:`Group` that looks up subcommands on other groups. If a command
  methods: __init__, add_source, get_command, list_commands
- class Parameter(ABC) — A parameter to a command comes in two versions: they are either
  methods: __init__, to_info_dict, human_readable_name, make_metavar, get_default, get_default, get_default, add_to_parser, consume_value, type_cast_value, value_is_missing, process_value, resolve_envvar_value, value_from_envvar, handle_parse_result, get_help_record, get_usage_pieces, get_error_hint, shell_complete
- class Option(Parameter) — Options are usually optional values on the command line and
  methods: __init__, is_bool_flag, flag_activation_value, to_info_dict, get_default, get_error_hint, add_to_parser, get_help_spec, get_help_record, get_help_extra, prompt_for_value, resolve_envvar_value, value_from_envvar, consume_value, process_value
- class Argument(Parameter) — Arguments are positional parameters to a command.  They generally
  methods: __init__, human_readable_name, make_metavar, get_usage_pieces, get_help_record, get_error_hint, add_to_parser
### src/click/decorators.py
- def pass_context(f: t.Callable[te.Concatenate[Context, P], R]) -> t.Callable[P, R] — Marks a callback as wanting to receive the current context
- def pass_obj(f: t.Callable[te.Concatenate[T, P], R]) -> t.Callable[P, R] — Similar to :func:`pass_context`, but only pass the object on the
- def make_pass_decorator(object_type: type[T], ensure: bool=False) -> t.Callable[[t.Callable[te.Concatenate[T, P], R]], t.Callable[P, R]] — Given an object type this creates a decorator that will work
- def pass_meta_key(key: str, *, doc_description: str | None=None) -> t.Callable[[t.Callable[te.Concatenate[T, P], R]], t.Callable[P, R]] — Create a decorator that passes a key from
- def command(name: _AnyCallable) -> Command
- def command(name: str | None, cls: type[CmdType], **attrs: t.Any) -> t.Callable[[_AnyCallable], CmdType]
- def command(name: None=None, *, cls: type[CmdType], **attrs: t.Any) -> t.Callable[[_AnyCallable], CmdType]
- def command(name: str | None=..., cls: None=None, **attrs: t.Any) -> t.Callable[[_AnyCallable], Command]
- def command(name: str | _AnyCallable | None=None, cls: type[CmdType] | None=None, **attrs: t.Any) -> Command | t.Callable[[_AnyCallable], Command | CmdType] — Creates a new :class:`Command` and uses the decorated function as
- def group(name: _AnyCallable) -> Group
- def group(name: str | None, cls: type[GrpType], **attrs: t.Any) -> t.Callable[[_AnyCallable], GrpType]
- def group(name: None=None, *, cls: type[GrpType], **attrs: t.Any) -> t.Callable[[_AnyCallable], GrpType]
- def group(name: str | None=..., cls: None=None, **attrs: t.Any) -> t.Callable[[_AnyCallable], Group]
- def group(name: str | _AnyCallable | None=None, cls: type[GrpType] | None=None, **attrs: t.Any) -> Group | t.Callable[[_AnyCallable], Group | GrpType] — Creates a new :class:`Group` with a function as callback.  This
- def argument(*param_decls: str, cls: type[Argument] | None=None, **attrs: t.Any) -> t.Callable[[FC], FC] — Attaches an argument to the command.  All positional arguments are
- def option(*param_decls: str, cls: type[Option] | None=None, **attrs: t.Any) -> t.Callable[[FC], FC] — Attaches an option to the command.  All positional arguments are
- def confirmation_option(*param_decls: str, **kwargs: t.Any) -> t.Callable[[FC], FC] — Add a ``--yes`` option which shows a prompt before continuing if
- def password_option(*param_decls: str, **kwargs: t.Any) -> t.Callable[[FC], FC] — Add a ``--password`` option which prompts for a password, hiding
- def version_option(version: str | None=None, *param_decls: str, package_name: str | None=None, prog_name: str | None=None, message: str | None=None, **kwargs: t.Any) -> t.Callable[[FC], FC] — Add a ``--version`` option which immediately prints the version
- def custom_version_option(callback: t.Callable[[Context], str], *param_decls: str, **kwargs: t.Any) -> t.Callable[[FC], FC] — Add a ``--version`` option whose output is produced by ``callback``.
- def help_option(*param_decls: str, **kwargs: t.Any) -> t.Callable[[FC], FC] — Pre-configured ``--help`` option which immediately prints the help page
### src/click/exceptions.py
- class ClickException(Exception) — An exception that Click can handle and show to the user.
  methods: __init__, format_message, show
- class UsageError(ClickException) — An internal exception that signals a usage error.  This typically
  methods: __init__, show
- class BadParameter(UsageError) — An exception that formats out a standardized error message for a
  methods: __init__, format_message
- class MissingParameter(BadParameter) — Raised if click required an option or argument but it was not
  methods: __init__, format_message
- class NoSuchOption(UsageError) — Raised if Click attempted to handle an option that does not exist.
  methods: __init__, format_message
- class NoSuchCommand(UsageError) — Raised if Click attempted to handle a command that does not exist.
  methods: __init__, format_message
- class BadOptionUsage(UsageError) — Raised if an option is generally supplied but the use of the option
  methods: __init__
- class BadArgumentUsage(UsageError) — Raised if an argument is generally supplied but the use of the argument
- class NoArgsIsHelpError(UsageError)
  methods: __init__, show
- class FileError(ClickException) — Raised if a file cannot be opened.
  methods: __init__, format_message
- class Abort(RuntimeError) — An internal signalling exception that signals Click to abort.
- class Exit(RuntimeError) — An exception that indicates that the application should exit with some
  methods: __init__
### src/click/formatting.py
- def measure_table(rows: cabc.Iterable[tuple[str, str]]) -> tuple[int, ...]
- def iter_rows(rows: cabc.Iterable[tuple[str, str]], col_count: int) -> cabc.Iterator[tuple[str, ...]]
- def wrap_text(text: str, width: int=78, initial_indent: str='', subsequent_indent: str='', preserve_paragraphs: bool=False) -> str — A helper function that intelligently wraps text.  By default, it
- class HelpFormatter() — This class helps with formatting text-based help pages.  It's
  methods: __init__, write, indent, dedent, write_usage, write_heading, write_paragraph, write_text, write_dl, section, indentation, getvalue
- def join_options(options: cabc.Iterable[str]) -> tuple[str, bool] — Given a list of option strings this joins them in the most appropriate
### src/click/globals.py
- def get_current_context(silent: t.Literal[False]=False) -> Context
- def get_current_context(silent: bool=...) -> Context | None
- def get_current_context(silent: bool=False) -> Context | None — Returns the current click context.  This can be used as a way to
- def push_context(ctx: Context) -> None — Pushes a new context to the current stack.
- def pop_context() -> None — Removes the top level from the stack.
- def resolve_color_default(color: bool | None=None) -> bool | None — Internal helper to get the default value of the color flag.  If a
### src/click/parser.py — This module started out as largely a copy paste from the stdlib's
### src/click/shell_completion.py
- def shell_complete(cli: Command, ctx_args: cabc.MutableMapping[str, t.Any], prog_name: str, complete_var: str, instruction: str) -> t.Literal[0, 1] — Perform shell completion for the given CLI program.
- class CompletionItem(t.Generic[_ValueT_co]) — Represents a completion value and metadata about the value. The
  methods: __init__
- class ShellComplete() — Base class for providing shell completion support. A subclass for
  methods: __init__, func_name, source_vars, source, get_completion_args, get_completions, format_completion, complete
- class BashComplete(ShellComplete) — Shell completion for Bash.
  methods: source, get_completion_args, format_completion
- class ZshComplete(ShellComplete) — Shell completion for Zsh.
  methods: get_completion_args, format_completion
- class FishComplete(ShellComplete) — Shell completion for Fish.
  methods: get_completion_args, format_completion
- class PowerShellComplete(ShellComplete) — Shell completion for PowerShell (Windows PowerShell 5.1+ and pwsh 7+).
  methods: get_completion_args, format_completion
- def add_completion_class(cls: type[_ShellCompleteT], name: str | None=None) -> type[_ShellCompleteT] — Register a :class:`ShellComplete` subclass under the given name.
- def get_completion_class(shell: t.Literal['bash']) -> type[BashComplete]
- def get_completion_class(shell: t.Literal['fish']) -> type[FishComplete]
- def get_completion_class(shell: t.Literal['zsh']) -> type[ZshComplete]
- def get_completion_class(shell: str) -> type[ShellComplete] | None
- def get_completion_class(shell: str) -> type[ShellComplete] | None — Look up a registered :class:`ShellComplete` subclass by the name
- def split_arg_string(string: str) -> list[str] — Split an argument string as with :func:`shlex.split`, but don't
### src/click/termui.py
- def hidden_prompt_func(prompt: str) -> str
- def prompt(text: str, default: str | None=None, hide_input: bool=False, confirmation_prompt: bool | str=False, type: None=None, value_proc: None=None, prompt_suffix: st...) -> str
- def prompt(text: str, default: V | str | None=None, hide_input: bool=False, confirmation_prompt: bool | str=False, type: ParamType[V, str] | type[V] | None=None, value_...) -> V
- def prompt(text: str, default: V | str | None=None, hide_input: bool=False, confirmation_prompt: bool | str=False, type: ParamType[V, str] | type[V] | None=None, value_...) -> V — Prompts a user for input.  This is a convenience function that can
- def confirm(text: str, default: bool | None=False, abort: bool=False, prompt_suffix: str=': ', show_default: bool=True, err: bool=False) -> bool — Prompts for confirmation (yes/no question).
- def get_pager_file(color: bool | None=None) -> t.ContextManager[t.TextIO] — Context manager.
- def echo_via_pager(text_or_generator: cabc.Iterable[str] | t.Callable[[], cabc.Iterable[str]] | str, color: bool | None=None) -> None — This function takes a text and shows it via an environment specific
- def progressbar(*, length: int, label: str | None=None, hidden: bool=False, show_eta: bool=True, show_percent: bool | None=None, show_pos: bool=False, fill_char: str='#', em...) -> ProgressBar[int]
- def progressbar(iterable: cabc.Iterable[V] | None=None, length: int | None=None, label: str | None=None, hidden: bool=False, show_eta: bool=True, show_percent: bool | None=N...) -> ProgressBar[V]
- def progressbar(iterable: cabc.Iterable[V] | None=None, length: int | None=None, label: str | None=None, hidden: bool=False, show_eta: bool=True, show_percent: bool | None=N...) -> ProgressBar[V] — This function creates an iterable context manager that can be used
- def clear() -> None — Clears the terminal screen.  This will have the effect of clearing
- def style(text: t.Any, fg: int | tuple[int, int, int] | str | None=None, bg: int | tuple[int, int, int] | str | None=None, bold: bool | None=None, dim: bool | None=Non...) -> str — Styles a text with ANSI styles and returns the new string.  By
- def unstyle(text: str) -> str — Removes ANSI styling information from a string.  Usually it's not
- def secho(message: t.Any | None=None, file: t.IO[t.AnyStr] | None=None, nl: bool=True, err: bool=False, color: bool | None=None, **styles: t.Any) -> None — This function combines :func:`echo` and :func:`style` into one
- def edit(text: bytes | bytearray, editor: str | None=None, env: cabc.Mapping[str, str] | None=None, require_save: bool=False, extension: str='.txt') -> bytes | None
- def edit(text: str, editor: str | None=None, env: cabc.Mapping[str, str] | None=None, require_save: bool=True, extension: str='.txt') -> str | None
- def edit(text: None=None, editor: str | None=None, env: cabc.Mapping[str, str] | None=None, require_save: bool=True, extension: str='.txt', filename: str | os.PathLik...) -> None
- def edit(text: str | bytes | bytearray | None=None, editor: str | None=None, env: cabc.Mapping[str, str] | None=None, require_save: bool=True, extension: str='.txt', ...) -> str | bytes | bytearray | None — Edits the given text in the defined editor.  If an editor is given
- def launch(url: str, wait: bool=False, locate: bool=False) -> int — This function launches the given URL (or filename) in the default
- def getchar(echo: bool=False) -> str — Fetches a single character from the terminal and returns it.  This
- def raw_terminal() -> AbstractContextManager[int]
- def pause(info: str | None=None, err: bool=False) -> None — This command stops execution and waits for the user to press any
### src/click/testing.py
- class EchoingStdin()
  methods: __init__, read, read1, readline, readlines
- class BytesIOCopy(io.BytesIO) — Patch ``io.BytesIO`` to let the written stream be copied to another.
  methods: __init__, flush, write
- class StreamMixer() — Mixes `<stdout>` and `<stderr>` streams.
  methods: __init__
- def make_input_stream(input: str | bytes | t.IO[t.Any] | None, charset: str) -> t.BinaryIO
- class Result() — Holds the captured result of an invoked CLI script.
  methods: __init__, output, stdout, stderr
- class CliRunner() — The CLI runner provides functionality to invoke a Click command line
  methods: __init__, get_default_prog_name, make_env, isolation, invoke, isolated_filesystem
### src/click/types.py
- class ParamTypeInfoDict(t.TypedDict)
- class ParamType(t.Generic[_ValueT_co, _InputT_contra], abc.ABC) — Represents the type of a parameter. Validates and converts values
  methods: to_info_dict, get_metavar, get_missing_message, convert, split_envvar_value, fail, shell_complete
- class CompositeParamType(ParamType[_ValueT_co])
  methods: arity
- class FuncParamType(ParamType[_ValueT_co], t.Generic[_ValueT_contra, _ValueT_co])
  methods: __init__, to_info_dict, convert
- class UnprocessedParamType(ParamType[t.Any])
  methods: convert
- class StringParamType(ParamType[str])
  methods: convert
- class Choice(ParamType[_ValueT_co], t.Generic[_ValueT_co]) — The choice type allows a value to be checked against a fixed set
  methods: __init__, to_info_dict, normalize_choice, get_metavar, get_missing_message, convert, get_invalid_choice_message, shell_complete
- class DateTimeInfoDict(ParamTypeInfoDict)
- class DateTime(ParamType[datetime]) — The DateTime type converts date strings into `datetime` objects.
  methods: __init__, to_info_dict, get_metavar, convert
- class IntParamType(_NumberParamTypeBase[t.SupportsInt | t.SupportsIndex, int])
- class IntRange(_NumberRangeBase[int, int], IntParamType) — Restrict an :data:`click.INT` value to a range of accepted
- class FloatParamType(_NumberParamTypeBase[t.SupportsFloat | t.SupportsIndex, float])
- class FloatRange(_NumberRangeBase[float, float], FloatParamType) — Restrict a :data:`click.FLOAT` value to a range of accepted
  methods: __init__
- class BoolParamType(ParamType[bool])
  methods: str_to_bool, convert
- class UUIDParameterType(ParamType[uuid.UUID])
  methods: convert
- class FileInfoDict(ParamTypeInfoDict)
- class File(ParamType[t.IO[t.Any]]) — Declares a parameter to be a file for reading or writing.  The file
  methods: __init__, to_info_dict, resolve_lazy_flag, convert, shell_complete
- class PathInfoDict(ParamTypeInfoDict)
- class Path(ParamType[_PathT_co, str | os.PathLike[str]], t.Generic[_PathT_co]) — The ``Path`` type is similar to the :class:`File` type, but
  methods: __init__, to_info_dict, coerce_path_result, convert, shell_complete
- class TupleInfoDict(ParamTypeInfoDict)
- class Tuple(CompositeParamType[tuple[t.Any, ...]]) — The default behavior of Click is to apply a type on a value directly.
  methods: __init__, to_info_dict, name, arity, convert
- def convert_type(ty: None, default: None=None) -> StringParamType
- def convert_type(ty: type | ParamType[t.Any], default: t.Any | None=None) -> ParamType[t.Any]
- def convert_type(ty: t.Any | None, default: t.Any | None=None) -> ParamType[t.Any]
- def convert_type(ty: t.Any | None=None, default: t.Any | None=None) -> ParamType[t.Any] — Find the most appropriate :class:`ParamType` for the given Python
- class OptionHelpExtra(t.TypedDict)
### src/click/utils.py
- def make_str(value: t.Any) -> str — Converts a value into a valid string.
- def echo(message: object=None, file: t.IO[t.Any] | None=None, nl: bool=True, err: bool=False, color: bool | None=None) -> None — Print a message and newline to stdout or a file. This should be
- def open_file(filename: str | os.PathLike[str], mode: str='r', encoding: str | None=None, errors: str | None='strict', lazy: bool=False, atomic: bool=False) -> t.IO[t.Any] — Open a file, with extra behavior to handle ``'-'`` to indicate
- def format_filename(filename: str | bytes | os.PathLike[str] | os.PathLike[bytes], shorten: bool=False) -> str — Format a filename as a string for display. Ensures the filename can be
- def get_app_dir(app_name: str, roaming: bool=True, force_posix: bool=False) -> str — Returns the config folder for the application.  The default behavior

## Existing test files (test count)
tests/test_abort_interrupt.py (4), tests/test_arguments.py (43), tests/test_basic.py (42), tests/test_chain.py (9), tests/test_command_decorators.py (5), tests/test_commands.py (29), tests/test_compat.py (12), tests/test_context.py (25), tests/test_custom_classes.py (6), tests/test_defaults.py (17), tests/test_deprecations.py (4), tests/test_exceptions/test_FileError.py (1), tests/test_formatting.py (23), tests/test_imports.py (1), tests/test_info_dict.py (8), tests/test_normalization.py (3), tests/test_options.py (106), tests/test_parser.py (3), tests/test_shell_completion.py (38), tests/test_stream_lifecycle.py (27), tests/test_termui.py (65), tests/test_testing.py (42), tests/test_types/test_Choice.py (1), tests/test_types/test_File.py (1), tests/test_types/test_FloatRange.py (3), tests/test_types/test_FuncParamType.py (1), tests/test_types/test_IntRange.py (2), tests/test_types/test_ParamType.py (2), tests/test_types/test_Path.py (6), tests/test_types/test_convert_type.py (5), tests/test_utils/test_KeepOpenFile.py (1), tests/test_utils/test_LazyFile.py (1), tests/test_utils/test__detect_program_name.py (1), tests/test_utils/test__expand_args.py (1), tests/test_utils/test_confirm.py (3), tests/test_utils/test_echo.py (6), tests/test_utils/test_echo_via_pager.py (3), tests/test_utils/test_format_filename.py (1), tests/test_utils/test_make_default_short_help.py (1), tests/test_utils/test_open_file.py (8), tests/test_utils/test_prompt.py (6), tests/test_utils/test_sentinel.py (3), tests/test_utils/test_style.py (4)

## Recent changelog entries
## Version 8.5.1

Released 2026-11-09

- Fix `copy.deepcopy()` and `pickle` on a `Parameter`, `Option` or `Command`. {pr}`3805`
- A `KeyboardInterrupt` arriving while `Command.main()` reports an abort or an error,
  or while it exits, no longer escapes as an unhandled traceback. The command still
  exits with the intended code; only the message may be lost. {issue}`3802`
- Add {meth}`Option.get_help_spec`, which returns the option's left help
  column even when the option is hidden. {meth}`Option.get_help_record` still
  returns `None` for hidden options, so help screens are unchanged. {pr}`3821`
- The `Positional arguments` help section lists every argument of the command,
  not only the documented ones. An argument with no `help` gets an empty
  description, the same way an option with no `help` does. {pr}`3860`
- {meth}`Argument.get_help_record` always returns a tuple. It used to return
  `None` for an argument with no `help`. {pr}`3860`
- Document which types are inferred from `default`, and what an unrecognized
  `type` callable does to a command-line value. {issue}`3036` {pr}`3808`
- `path_type` narrows the converted value's type for `convert` and `prompt`.
  {issue}`3822` {pr}`3858`
- {class}`Parameter` accepts a new `help` argument and {class}`Option` and {class}`Argument`
  inherits it. {meth}`Parameter.to_info_dict` now reports `help` for every kind of parameter.
  {pr}`3861`
- A command's short help no longer stops at an abbreviation such as `vs.` or `e.g.`
  inside the first sentence. A period ends the sentence only when it closes the text
  or the next word does not start in lowercase. {pr}`3865`
- With `show_envvar=True`, an option's error message now prints all variables of an
  `envvar` sequence instead of the `repr` of the sequence. {pr}`3884`
- An empty `envvar`, such as `[]` or `""`, shows the same help and error message as
  no `envvar` when `show_envvar=True`. The help screen used to show `[env var: ]`.
  {pr}`3884`
- Align command's deprecated help text to options and arguments: do not translate the
  command's own help text, only the `(DEPRECATED)` label. {pr}`3901`

## Version 8.5.0

Released 2026-08-24

- Add built-in shell completion support for PowerShell (Windows PowerShell
  5.1+ and pwsh 7+) alongside the existing `bash`, `zsh`, and `fish`
  completers. Use `_FOO_BAR_COMPLETE=powershell_source foo-bar` to generate
  the completion script. {issue}`2672` {pr}`3637`
- Supported versions of Windows enable ANSI terminal styles by default.
  Colorama is no longer a dependency and is not used. {issue}`2986` {pr}`3505`
- {class}`Argument` accepts a `help` parameter, and help output includes
  a `Positional arguments` section when argument help is available. {issue}`2983` {pr}`3473`
- `confirm()` and `prompt()` strip ANSI color and style codes from the
  prompt when the output stream does not support them, matching `echo()`.
  This stripping was lost in `8.4.0` when {pr}`2969` began writing the
  prompt with `input()` directly. {issue}`3572` {pr}`3653`
- Fix test failures when using pytest >= 9.1. {pr}`3656`
- {class}`Path` with `allow_dash=True` no longer triggers a `BytesWarning`,
  an error under `python -bb`, when checking a value against the `-`
  convention. {issue}`2877` {pr}`3642`
- Add {func}`custom_version_option`, a `--version` option whose output is
  produced by a callback, covering cases {func}`version_option` intentionally
  does not. The feature set of {func}`version_option` is now frozen. {pr}`3581`
- `style()` and `secho()` no longer silently drop the 256-color index `0`
  (black) passed as `fg` or `bg`, and now validate color arguments. Invalid
  colors raise a `ValueError` instead of a `TypeError`. {pr}`3677`