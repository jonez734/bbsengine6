# bbsengine6.util Specification

> Status: canonical. Updated 2026-09-04.

`bbsengine6.util` is the catch-all utility module: display formatting,
date/time operations, logging, input helpers, file/directory verification,
range operations, SQL resource loading, password hashing, and ANSI
stripping. This document merges the canonical spec with the
`handbook/util.md` function index.

## Thread safety

### Safe

| Function | Notes |
| --- | --- |
| `logentry()` | Handler registration guarded by `threading.Lock` (`_log_lock`). Default `SysLogHandler` lazily initialized on first call. |
| `diceroll()` | Uses `random.SystemRandom()` (`_dice_rng`); thread-safe. |
| `hr()`, `heading()`, `draw_box()`, `oxfordcomma()`, `pluralize()` | Pure functions. |
| `expandrange()`, `collapserange()`, `rangestr()`, `printr()` | Pure functions. |
| `checksum()` | Pure function. |
| `ltree_to_path()`, `chop_last_element()`, `strip_ansi()`, `path_to_ltree()` | Pure string functions. |
| `serialize_datetimes()`, `tobool()` | Pure functions. |
| `getremoteaddr()`, `remoteaddr_source()`, `current_account()` | Read utmp (the terminal's login record) and the process environment; no shared state. |
| `getcurrentloginid()` | Reads the process environment; no shared state. |
| `verify_dir_exists_writable()`, `verify_file_exists_readable()`, `verify_file_exists_readable_writable()` | Stateless filesystem checks. |
| `timedeltastr()` | Pure function. |
| `encryptpassword()` | Pure (no I/O; bcrypt is internally thread-safe). |

### Not thread-safe

| Function | Notes |
| --- | --- |
| `init()` | Calls `locale.setlocale()` and `time.tzset()`, which mutate global process state. Call once at application startup from the main thread. |

## Locales

`init()` calls `locale.setlocale(locale.LC_ALL, "")`, which reads the
user's locale from `LC_ALL` / `LC_CTYPE` / `LANG`. This drives:

- Date and time formatting via `strftime()` codes like `%x` and `%X`.
- Number formatting (decimal separators, thousands separators).
- Locale-aware string sorting and comparison.

Set the locale **before** any date/time formatting that relies on
locale-specific codes.

On Debian/Ubuntu, install locale packages with:

```bash
apt install locales
dpkg-reconfigure locales
```

## Frames: a box with boxes inside it

`draw_box` draws one box. `draw_frame` draws a frame with child boxes stacked under its title and returns the
geometry, so a caller can place a field inside it. `extend_frame` grows a drawn frame with one more child.

```python
@dataclass
class Child:    title: str = ""; height: int = 1; gap: int = 1
@dataclass
class Frame:    title: str; width: int; top: int; bottom: int; children: list[ChildPlace]; height: int = 1; cursor_at: int = 0
@dataclass
class ChildPlace:  title: str; top: int; bottom: int; column: int
```

- `Frame.top` and `Frame.bottom` are the frame's rows (0 is the top of the frame). `ChildPlace.top` and
  `bottom` are a child's rows; `column` is where its text starts (3: the left edge is column 1, one space is column 2, text starts at column 3).
- `draw_frame` leaves the cursor on the frame's bottom edge. It does not end with `{f6}`: a line break there
  would move the tracked cursor a row below the frame.
- `Frame.place_child(index)` moves the cursor from the bottom edge to a child's field with relative moves
  (`{cursorup:n}{cha:col}`), then resets the character set (`{acs:off}`), and records the row it is on in
  `cursor_at`. `Frame.place_field()` does the same for a one-row frame's interior.
- `draw_frame(..., height=N)` gives the frame's own interior `N` rows (default 1, which draws exactly the bytes it always
  did). `Frame.interior_rows()` lists them, top to bottom.
- `Frame.paint_label(i, text)` writes a label on interior row `i` at the field column and returns the cursor to where it was.
  A form paints every child's label before the first read, then `place_row(0)` moves back to the first child.
- `Frame.place_row(i)` moves to interior row `i` with relative moves from `cursor_at`, and records it. The frame reads no
  terminal state: `cursor_at` is the only input. After `draw_frame` it is the bottom edge.
- `Frame.after_field()` records that a field's read ended with its line break: the cursor is one row below the field, so
  `cursor_at` moves down one. Call it after each `inputstring`/`inputpassword` on a frame row.
- `Frame` fields `height` and `cursor_at` come after `children`, so the positional order of `title, width, top, bottom,
  children` is unchanged. Golden bytes and geometry for `draw_frame` without `height` are pinned by
  `test_frame_compatibility.py` (captured from HEAD before this change).
- `extend_frame` paints the join from the cursor. After the field's Enter the cursor is on the frame's bottom border
  (the line break leaves it there), so the join replaces that row: a column reset (`{cha:1}`), then the join. No save,
  restore, or absolute move. The child's top edge is drawn on the row below the join. It always draws the join,
  whatever the child's `gap`.
- `Child.gap` applies to `draw_frame`: a gap of `n` puts `n` blank rows between stacked children, and a gap of 0
  stacks a child flush on the previous one. `extend_frame` does not read `gap`.
- Near the bottom of the screen, `extend_frame` scrolls the screen first when the child will not fit, and moves
  the frame's rows up by the rows scrolled, so the join still lands on the frame's bottom row. The screen height
  is read from `io/terminal.py` (`size()`).

## Public API

### Display and formatting

```python
hr(acs=True, width=None, end="\n", color="{boxcolor}") -> bool
heading(title: str, **kwargs) -> None
draw_box(title: str = "", width: int = 25, height: int = 1) -> None
draw_frame(title: str = "", width: int = 25, *, height: int = 1, children: Iterable[Child] = ()) -> Frame
Frame.place_child(index: int) -> None   # relative move to child's field, resets charset, records cursor_at
Frame.place_row(index: int) -> None     # relative move to interior row `index`, from cursor_at
Frame.after_field() -> None             # a field's read left the cursor one row below the field
Frame.interior_rows() -> list[int]
extend_frame(frame: Frame, child: Child, *, width: int) -> Frame
pluralize(amount: int, singular: str, plural: str, quantity=True, emoji="", determiner="a", **kw) -> str
oxfordcomma(seq, conjunction="and") -> Optional[str]
filedisplay(res, **kw) -> None
```

### Date and time

```python
datestamp(t=None, format="%Y-%m-%d %I:%M%P %Z (%a)") -> str
timedeltastr(delta) -> str
```

The full specification, with examples run across local zones, is `datestamp.md` (`datestamp` is the canonical formatter for
Python, PHP, and Smarty).

`timedeltastr` (formerly `timedelta_`) converts a `datetime.timedelta`
to a compact duration string with only the non-zero units, zero-padded
to two digits:

```python
>>> from datetime import timedelta
>>> timedeltastr(timedelta(days=2, hours=3, minutes=15, seconds=30))
'02d03h15m30s'
```

### Logging

```python
logentry(message, *, level=logging.INFO, handler=None, formatter=None, logger_name="bbsengine6") -> None
```

The default handler is a lazily-initialized `SysLogHandler`. The first
call from a given thread may pay the setup cost; subsequent calls are
fast. String level aliases (`"debug"`, `"info"`, `"warning"`,
`"error"`) are accepted for convenience.

### Input

```python
inputpassword(prompt="password: ", *, mask="", **kwargs) -> str
inputfilename(args, prompt: str, default: str, verify=None, **kwargs) -> Optional[str]
```

`inputpassword` shows nothing by default: a typed password is not shown, not even as spaces or `X`
characters. `mask` is keyword-only and takes three forms:

- `""` (default): nothing. The field is not written and the cursor stays where the field starts.
- one character (`mask="*"`): that character once per keystroke.
- `None`: the typed text itself, for accessibility. Use this only when the user needs to see the password.

Any other value (a longer string) raises `ValueError`.

`inputfilename()` delegates to `io.inputstring()` and provides filename-aware
Tab completion by default:

- Completion lists filesystem entries in the current directory or typed parent
  directory. Directories are completed with a trailing path separator; hidden
  entries are omitted for an empty component and appear when the component
  begins with `.`.
- Completion lookup expands environment variables wherever they occur in a
  path and a leading tilde-user component, while preserving the spelling typed
  by the user. For example, `$HOME/Doc` can complete to `$HOME/Documents/`.
- After Enter, the returned path and the value passed to `verify` are expanded
  with `os.path.expandvars()` and `os.path.expanduser()`. A result that names a
  directory receives a trailing separator. Unknown environment variables and
  unknown `~user` names remain unexpanded according to the Python path helpers.
- A provided `verify` callback is called as `verify(expanded_filename, **kw)`.
  This allows `verify_file_exists_readable()` and
  `verify_dir_exists_writable()` to validate typed `$HOME`/`~user` paths. A
  caller-supplied `completer=` overrides the default filesystem completer.
- The helper never changes the process working directory.

Filename completion needs the directory portion of a path even though
`inputstring` normally passes only the `\w+` word under the cursor. The default
filename completer opts in with `accepts_full_buffer = True`; for that
completer only, `inputstring` also passes `full_buffer`, `word_start`, and
`word_end`. Other completers retain their original word/`curpos` contract. See
[`io_inputstring.md`](./io/io_inputstring.md#tab-completion).

### Range operations

```python
collapserange(lst: list) -> list
expandrange(txt: str) -> list
rangestr(ranges) -> str
printr(ranges) -> None
```

`expandrange("1-3,5,7-9")` returns `[1, 2, 3, 5, 7, 8, 9]`. The
`collapserange` / `rangestr` round-trip is the canonical wire format
for page ranges and similar.

### Filesystem

```python
verify_dir_exists_writable(dirname, **kw) -> bool
verify_file_exists_readable(filename, **kw) -> bool
verify_file_exists_readable_writable(filename, **kw) -> bool
```

The legacy camelCase aliases (`verifyDirExistsWritable`,
`verifyFileExistsReadable`, `verifyFileExistsReadableWritable`) remain
as `DeprecationWarning`-emitting shims that call the snake_case forms.

### Password hashing

```python
encryptpassword(plaintextpassword: str) -> str
```

Compute a bcrypt hash locally. Thin wrapper around
`bbsengine6.password.hash_password`. Returns a `$2b$06$...` string of
length 60. This is the single source of truth for new password hashes;
both `member.setpassword` and the legacy alias route through it.

```python
getencryptedpassword(args, plaintextpassword) -> Optional[str]
```

Compatibility wrapper kept as a thin shim over `encryptpassword`. The
`args` parameter is accepted but ignored; new code should call
`encryptpassword` directly.

### Random

```python
diceroll(sides=6, count=1, mode="single")
```

Backed by `random.SystemRandom()`; cryptographically strong.

### Locale init

```python
init(args=None, **kw) -> None
```

Set locale from environment. Call once at application startup, before
any locale-dependent formatting.

### Hashing and string ops

```python
checksum(data: bytes) -> str
tobool(value) -> bool
strip_ansi(s: str) -> str
serialize_datetimes(data: dict) -> dict
```

### ltree helpers

```python
ltree_to_path(ltree: str) -> str
path_to_ltree(path: str) -> str
chop_last_element(ltree: str) -> str
pathToLtree(path: str) -> str
```

`pathToLtree` is a legacy camelCase alias for `path_to_ltree` and is
scheduled for removal; new code should use `path_to_ltree`.

### Environment / runtime

```python
getremoteaddr() -> Optional[str]
remoteaddr_source() -> Optional[str]      # "utmp" | "ssh_env" | None
current_account() -> str | None           # the effective account of this process
getcurrentloginid(args, **kwargs) -> str | None
```

`getremoteaddr()` returns the client address for this session, IPv4 or IPv6 text:

1. The address on the live utmp record for this terminal (`bbsengine6.utmp.current_origin`). This
   covers every login method sshd handled, and `remoteaddr_source()` returns `"utmp"`.
2. Otherwise the address in `SSH_CLIENT`, then `SSH_CONNECTION`, validated as an IP address.
   `remoteaddr_source()` returns `"ssh_env"`. These are client-reported and not verified.
3. Otherwise `None` (for example a local console has no client address). `remoteaddr_source()`
   returns `None`.

When utmp and the SSH environment both give an address and they differ, the mismatch is logged at
warning level and utmp is kept.

`current_account()` returns the account the process runs as (its effective uid), not the login name.
Use it to reason about group membership. `getcurrentloginid()` reads the login record and the
environment, so it can report the wrong account under `sudo` or in a service.

### Path and SQL resource loading

```python
get_safe_path(args, *components, **kwargs) -> str
load_sql(args, resource_name, *, package: Optional[str] = None) -> str
```

`load_sql` reads a `.sql` resource from `bbsengine6.sql` (default) or
the package named in `package=`.

### Encryption (at-rest helpers)

```python
get_encryption_key() -> bytes
encrypt_password(plaintext: str) -> str
decrypt_password(ciphertext_b64: str) -> str
```

These are the at-rest encryption helpers used by the message queue and
similar subsystems; they are distinct from the bcrypt password hashing
above.

### Argv sanitization

```python
sanitize_args(argv)
safe_main(...)
```

`safe_main` wraps `main()` with the canonical argv sanitization pass
that strips DB credentials from `--psql-*` and similar arguments before
they appear in process listings.

## Reference: function index

The names exported from `bbsengine6.util`, mirroring the short index in
`handbook/util.md` (with current names; legacy aliases noted where they
appear in the public surface).

| Function | Purpose |
| --- | --- |
| `hr()`, `heading()`, `draw_box()`, `pluralize()`, `filedisplay()` | Display formatting |
| `datestamp()`, `timedeltastr()` | Date/time |
| `inputpassword()` | Masked password prompt |
| `inputfilename()` | Tab-completing filename prompt with path expansion |
| `oxfordcomma()` | List-to-prose join |
| `logentry()` | Syslog logging |
| `collapserange()`, `expandrange()`, `rangestr()`, `printr()` | Range operations |
| `diceroll()` | Cryptographically strong dice rolls |
| `timedeltastr()` | Human-readable `timedelta` rendering |
| `encryptpassword()` | bcrypt hash (canonical) |
| `init()` | Locale init |
| `checksum()` | Byte-level hash |
| `ltree_to_path()`, `path_to_ltree()`, `chop_last_element()` | ltree conversions |
| `tobool()` | Coerce truthy strings to `bool` |
| `getremoteaddr()`, `remoteaddr_source()` | utmp read, then environment fallback |
| `current_account()`, `getcurrentloginid()` | Process identity / environment reads |
| `get_safe_path()`, `load_sql()` | Path / SQL resource loading |
| `serialize_datetimes()` | JSON-friendly datetime flattening |
| `strip_ansi()` | ANSI escape stripping |
| `getencryptedpassword()` | Legacy alias of `encryptpassword` |
| `verify_dir_exists_writable()`, `verify_file_exists_readable()`, `verify_file_exists_readable_writable()` | Filesystem checks |
| `get_encryption_key()`, `encrypt_password()`, `decrypt_password()` | At-rest encryption |

## Dependencies

- `logging`, `logging.handlers` -- Syslog logging
- `os`, `re`, `random`, `threading` -- Standard library utilities
- `datetime` -- Date/time handling
- `dateutil` -- Timezone-aware datetime parsing
- `bcrypt` -- Password hashing (via `bbsengine6.password`)
- `.io`, `.database`, `.input`, `.password` -- Internal BBS engine modules

## Known issues

1. `datestamp()` calls `time.tzset()` on every invocation, which is
   redundant and modifies global state. The init path should set the
   timezone once.
2. `logentry()` string level aliases (`"debug"`, `"info"`, etc.) are
   accepted but an enum would be more type-safe.
