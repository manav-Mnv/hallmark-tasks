# Add `skip_unchanged` to atomic file writes so identical content leaves the target untouched

Build and codegen tools often write their outputs with `click.File(..., atomic=True)` or `click.open_file(..., atomic=True)`. Today an atomic write always replaces the target on close, even when the new content is byte-for-byte identical to what is already on disk. The target therefore gets a fresh modification time and a new inode. That needlessly triggers `make`, file watchers and `rsync`. An opt-in flag should let atomic writes leave the target alone when nothing would change.

## API

Add a new keyword-only parameter `skip_unchanged: bool = False` to each of the following:

- `click.File.__init__`. Store it as the public attribute `File.skip_unchanged`, which is `False` by default.
- `click.open_file`, which covers both the lazy and non-lazy paths.
- `click._compat.open_stream`.
- `click.utils._LazyFile`.

Each of these must pass the flag through, so that the resulting atomic file honours it on close. This applies whether the file is opened directly, through `open_file(..., lazy=True)`, or through a `File` parameter type with `lazy=True` or `lazy=False`.

## Behaviour on close

These rules apply when an atomic file opened with `skip_unchanged=True` is closed:

- **Target exists, same bytes.** If the target exists and its bytes are exactly equal to the bytes that were written, remove the temporary file and do not touch the target. The target's `os.stat(...).st_mtime_ns` and `st_ino` must stay the same, and so must its content.
- **Target exists, different bytes.** If the target exists and its bytes differ, replace the target as atomic writes do today. Its content becomes the new bytes and its mtime changes. All of these cases count as changed:
  - content of the same length with different bytes
  - longer content
  - shorter content
  - empty content
- **Target missing.** If the target does not exist, create it as today.
- **No leftovers.** In every case, no temporary file may remain in the target's directory after close.
- **Text mode.** Text mode is supported. The comparison is made on the encoded bytes as written to disk, not on the text. For example, suppose the target holds `"é"` encoded as UTF-8, and `"é"` is then written with `encoding="latin-1"`. The bytes differ, so the target is replaced and ends up containing `b"\xe9"`.

## Validation

Passing `skip_unchanged=True` without `atomic=True` raises `ValueError` with exactly this message:

`'skip_unchanged' requires 'atomic=True'.`

The check is performed in each of these places:

- `open_stream`
- `open_file`, including when `lazy=True`
- `File.__init__`, so the error is raised at construction and not when a value is converted
- `_LazyFile`, on construction

The error must be raised before any file is created. The target path must not exist afterwards if it did not exist before.

## `File.to_info_dict()`

When `skip_unchanged` is enabled, `to_info_dict()` includes the key `"skip_unchanged": True` in addition to the existing keys. For example:

```python
click.File("w", encoding="utf-8", atomic=True, skip_unchanged=True).to_info_dict()
# {"param_type": "File", "name": "filename", "mode": "w",
#  "encoding": "utf-8", "skip_unchanged": True}
```

When `skip_unchanged` is `False`, the key is omitted. The dict must then be exactly what it is today, for example `{"param_type": "File", "name": "filename", "mode": "w", "encoding": None}`.

## Backwards compatibility

- With the default `skip_unchanged=False`, all behaviour is identical to today.
- Existing positional parameters keep their order.
- `open_stream` continues to reject atomic `a` and `x` modes as it does today.

## Example

```python
@click.command()
@click.argument(
    "output",
    type=click.File("w", encoding="utf-8", atomic=True, skip_unchanged=True),
)
def generate(output):
    output.write(render())  # target's mtime is kept if the output is identical
```
