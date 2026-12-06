# Deprecate util.filedisplay() as an alias for io.echo_file() (planned)

Source: `py/src/bbsengine6/util.py`, `filedisplay()` (around line 984).

## Today

- `filedisplay(res, **kw)` takes a file object. It reads the whole file, writes a temp file, and calls
  `io.echo_file(tmp, page_size=0 or PAGINATION_PAGE_SIZE, wordwrap=False)`.
- `more=False` echoes `{/all}{f6}` afterwards. `width` is read and never used.
- Callers outside empyre: `murdermotel/src/murdermotel/play.py` (4 calls) and `lobby.py` (2 calls). Left for
  murdermotel's owner; they keep working through the alias.
- `bbsengine5` has its own `filedisplay`, unaffected.

## Decisions (owner)

- `filedisplay` becomes an alias for `echo_file`, assuming the signatures match. They do not (a file object versus a
  path), so the alias accepts the old call form and delegates. Depends on `echo-file-file-objects.md`.

## Plan

1. Failing tests: `filedisplay` emits `DeprecationWarning`; the old call form (file object, `more=`, `width=`) works;
   output matches the old implementation.
2. Thin wrapper: warn, then delegate to `echo_file` with the mapped `page_size`. Keep `wordwrap=False` and the
   `more=False` trailer. Accept and ignore `width`.
3. Docstring: `.. deprecated::` in the style of `verifyDirExistsWritable`.
4. Run the bbsengine6 suite. Review before commit.

## Open

- [ ] Convert murdermotel's `filedisplay` calls to `echo_file` (murdermotel owner).
- [ ] Decide whether `width` is removed in a later release.
