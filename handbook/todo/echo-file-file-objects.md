# io.echo_file() accepts a file object (planned)

Source: `py/src/bbsengine6/io/echo.py`, `echo_file()` (around line 1458).

## Today

- `echo_file(filepath, ...)` calls `open(filepath)`, so it accepts only a path string.
- `util.filedisplay(res)` accepts a file object (`with res as r: r.read()`). Callers that hold a file object, such as
  empyre's `data.get()`, cannot pass it to `echo_file` directly.

## Decisions (owner)

- The caller owns a file object. `echo_file` does not close it.
- This step covers `echo_file` only. The `filedisplay` deprecation is a separate todo (`filedisplay-deprecation.md`).

## Plan

1. Failing tests in `py/tests/test_echo_file_pager.py`:
   - `echo_file(fileobj, page_size=N)` pages the same as `echo_file(path, page_size=N)`.
   - A path argument still works.
   - `echo_file` does not close a file object it was given.
2. Implementation: if the argument has a `read` attribute, use it as the line source directly. Otherwise open the path as
   today. The pager loop is unchanged.
3. Docstring: `filepath` accepts a path or a file-like object; the caller owns and closes a file object.
4. Run the pager tests, then the bbsengine6 suite. Review before commit.

## Open

- [ ] Commit and pointer bump in empyre after review (empyre depends on this only once `filedisplay` is retired).
