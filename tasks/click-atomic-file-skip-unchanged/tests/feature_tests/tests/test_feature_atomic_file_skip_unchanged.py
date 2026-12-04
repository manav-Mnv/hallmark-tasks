import os

import pytest

import click
from click._compat import open_stream
from click.utils import _LazyFile

# An mtime far in the past. Any replacement of the target gets a fresh
# mtime from the temp file, so an unchanged value proves it was untouched.
OLD_NS = 1_000_000_000
MESSAGE = "'skip_unchanged' requires 'atomic=True'."


def _make_old(path):
    os.utime(path, ns=(OLD_NS, OLD_NS))
    return os.stat(path)


def _no_leftovers(path):
    assert sorted(os.listdir(path.parent)) == [path.name]


def test_identical_binary_content_leaves_target_untouched(tmp_path):
    path = tmp_path / "out.bin"
    path.write_bytes(b"\x00generated\xff")
    before = _make_old(path)

    with click.open_file(path, "wb", atomic=True, skip_unchanged=True) as f:
        f.write(b"\x00generated\xff")

    after = os.stat(path)
    assert after.st_mtime_ns == OLD_NS
    assert after.st_ino == before.st_ino
    assert path.read_bytes() == b"\x00generated\xff"
    _no_leftovers(path)


def test_identical_text_content_leaves_target_untouched(tmp_path):
    path = tmp_path / "out.txt"
    path.write_text("h\u00e9llo\nworld\n", encoding="utf-8")
    before = _make_old(path)

    with click.open_file(
        path, "w", encoding="utf-8", atomic=True, skip_unchanged=True
    ) as f:
        f.write("h\u00e9llo\nworld\n")

    after = os.stat(path)
    assert after.st_mtime_ns == OLD_NS
    assert after.st_ino == before.st_ino
    _no_leftovers(path)


def test_text_compared_on_encoded_bytes(tmp_path):
    path = tmp_path / "out.txt"
    path.write_text("\u00e9", encoding="utf-8")
    _make_old(path)

    with click.open_file(
        path, "w", encoding="latin-1", atomic=True, skip_unchanged=True
    ) as f:
        f.write("\u00e9")

    assert path.read_bytes() == b"\xe9"
    assert os.stat(path).st_mtime_ns != OLD_NS
    _no_leftovers(path)


@pytest.mark.parametrize(
    "new",
    [b"generatEd\n", b"generated\n\n", b"generated", b""],
    ids=["same-size", "longer", "shorter", "empty"],
)
def test_changed_content_replaces_target(tmp_path, new):
    path = tmp_path / "out.bin"
    path.write_bytes(b"generated\n")
    _make_old(path)

    with click.open_file(path, "wb", atomic=True, skip_unchanged=True) as f:
        f.write(new)

    assert path.read_bytes() == new
    assert os.stat(path).st_mtime_ns != OLD_NS
    _no_leftovers(path)


def test_missing_target_is_created(tmp_path):
    path = tmp_path / "out.bin"

    with click.open_file(path, "wb", atomic=True, skip_unchanged=True) as f:
        f.write(b"fresh")

    assert path.read_bytes() == b"fresh"
    _no_leftovers(path)


@pytest.mark.parametrize("lazy", [True, False])
def test_file_type_skips_identical_output(runner, tmp_path, lazy):
    path = tmp_path / "out.txt"
    path.write_text("generated\n", encoding="utf-8")
    before = _make_old(path)

    @click.command()
    @click.argument(
        "output",
        type=click.File(
            "w", encoding="utf-8", lazy=lazy, atomic=True, skip_unchanged=True
        ),
    )
    def cli(output):
        output.write("generated\n")

    result = runner.invoke(cli, [str(path)])
    assert result.exit_code == 0, result.output
    after = os.stat(path)
    assert after.st_mtime_ns == OLD_NS
    assert after.st_ino == before.st_ino
    _no_leftovers(path)


@pytest.mark.parametrize("lazy", [True, False])
def test_file_type_replaces_changed_output(runner, tmp_path, lazy):
    path = tmp_path / "out.txt"
    path.write_text("old\n", encoding="utf-8")
    _make_old(path)

    @click.command()
    @click.argument(
        "output",
        type=click.File(
            "w", encoding="utf-8", lazy=lazy, atomic=True, skip_unchanged=True
        ),
    )
    def cli(output):
        output.write("new\n")

    result = runner.invoke(cli, [str(path)])
    assert result.exit_code == 0, result.output
    assert path.read_text(encoding="utf-8") == "new\n"
    assert os.stat(path).st_mtime_ns != OLD_NS
    _no_leftovers(path)


@pytest.mark.parametrize(
    "opener",
    [
        lambda p: click.open_file(p, "w", skip_unchanged=True),
        lambda p: click.open_file(p, "w", lazy=True, skip_unchanged=True),
        lambda p: click.File("w", skip_unchanged=True),
        lambda p: open_stream(p, "w", skip_unchanged=True),
        lambda p: _LazyFile(p, "w", skip_unchanged=True),
    ],
    ids=["open_file", "open_file-lazy", "File", "open_stream", "_LazyFile"],
)
def test_skip_unchanged_requires_atomic(tmp_path, opener):
    path = tmp_path / "out.txt"

    with pytest.raises(ValueError) as exc_info:
        opener(path)

    assert str(exc_info.value) == MESSAGE
    assert not path.exists()


def test_file_attribute_and_info_dict():
    file_type = click.File("w", encoding="utf-8", atomic=True, skip_unchanged=True)
    assert file_type.skip_unchanged is True
    assert file_type.to_info_dict() == {
        "param_type": "File",
        "name": "filename",
        "mode": "w",
        "encoding": "utf-8",
        "skip_unchanged": True,
    }

    default = click.File("w")
    assert default.skip_unchanged is False
    assert default.to_info_dict() == {
        "param_type": "File",
        "name": "filename",
        "mode": "w",
        "encoding": None,
    }


def test_open_stream_default_plain_write_is_unaffected(tmp_path):
    explicit = tmp_path / "explicit.txt"

    f, should_close = open_stream(
        explicit, "w", encoding="utf-8", skip_unchanged=False
    )
    assert should_close is True

    with f:
        f.write("data")

    assert explicit.read_text(encoding="utf-8") == "data"
    explicit.unlink()

    path = tmp_path / "out.txt"

    f, should_close = open_stream(path, "w", encoding="utf-8")
    assert should_close is True

    with f:
        f.write("data")

    assert path.read_text(encoding="utf-8") == "data"
    _no_leftovers(path)


def test_open_stream_atomic_default_replaces_identical_content(tmp_path):
    path = tmp_path / "out.bin"
    path.write_bytes(b"generated\n")
    _make_old(path)

    f, should_close = open_stream(path, "wb", atomic=True, skip_unchanged=True)
    assert should_close is True

    with f:
        f.write(b"generated\n")

    assert path.read_bytes() == b"generated\n"
    assert os.stat(path).st_mtime_ns == OLD_NS
    _no_leftovers(path)

    f, should_close = open_stream(path, "wb", atomic=True)
    assert should_close is True

    with f:
        f.write(b"generated\n")

    assert path.read_bytes() == b"generated\n"
    assert os.stat(path).st_mtime_ns != OLD_NS
    _no_leftovers(path)
