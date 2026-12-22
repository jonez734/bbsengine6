# bbsengine6.io.inputstring Specification

## Overview

`inputstring.py` is a terminal-based line input module with cursor editing, cut/yank, and tab completion. It provides a readline-like editing experience within the terminal.

## Dependencies

- `echo.py`: Terminal output with command processing
- `getch.py`: Raw character input
- `common.py`: Terminal state and cursor position
- `terminal.py`: Terminal size detection
- `util.py`: Logging

## Global State

- `yank_buffer`: Clipboard for cut/yank operations
- `KEY_ACTIONS`: Dictionary mapping key names to handler functions

## Completer Class

```python
class Completer:
    """Callable class for tab completion."""
    
    def __init__(self, get_matches=None, **kwargs):
        """Initialize with optional get_matches function and kwargs.
        
        Args:
            get_matches: Function that takes prefix and returns list of matches.
            **kwargs: Arbitrary parameters (e.g., conn, pool) passed to get_matches.
        """
        
    def get_matches(self, prefix, **kwargs):
        """Override this in subclass to provide completions.
        
        Args:
            prefix: The text prefix to match against.
            **kwargs: Additional parameters (e.g., conn, pool) passed from inputstring.
            
        Returns:
            List of matching strings.
        """
        
    def __call__(self, buffer, **kwargs) -> list[str]:
        """Called by inputstring with the word under the cursor, curpos as a keyword."""
```

`Completer` is defined in `inputstring.py`. It is not the same class as
`InputCompleter` in `inputcompleter.py`, which wraps a database connection in a
readline-style `completer(text, state)` and is documented in its own spec.

### Usage Examples

**Database-backed (override get_matches):**
```python
class PlayerCompleter(Completer):
    def get_matches(self, prefix, **kwargs):  # noqa: PLE
        return db.query("SELECT name FROM players WHERE name LIKE ?", prefix + "%", **kwargs)

inputstring("Select player: ", completer=PlayerCompleter(conn=db_conn))
```

**Function passed to constructor with kwargs:**
```python
def name_completer(prefix, conn=None):
    return db.query("...", prefix, conn)

inputstring("Name: ", completer=Completer(name_completer, conn=db_conn))

```

## Public API

### Main Function

```python
inputstring(prompt="> ", oldvalue="", /, history=False, pagesize=10, beep_on_error=True,
            f1_help=None, help=None, function_key_handlers=None, **kwargs) -> str
```

Reads one line with line editing. Returns the entered text. `prompt` and
`oldvalue` are positional-only.

**Parameters:**
- `prompt`: String to display before input (default: `"> "`)
- `oldvalue`: Pre-fill the buffer with this value (default: `""`)
- `history`: Enable UP/DOWN history for this call (default: False)
- `pagesize`: Characters jumped by PAGE UP / PAGE DOWN (default: 10)
- `beep_on_error`: Beep on errors such as Delete at end of line (default: True)
- `f1_help`: Help text (str) or callable returning it, shown on F1 (default: None)
- `help`: Alias for `f1_help`
- `function_key_handlers`: Dict mapping `KEY_F2`..`KEY_F12` to handlers
- `max_len`: Maximum number of characters accepted in the input buffer (default: 255, via `**kwargs`);
  must be a non-negative integer. An overlong `oldvalue` is truncated, typed characters beyond the
  limit are rejected, and pasted text is truncated with a beep. This is independent of the display
  width. Use this parameter when a command buffer must accept more text than the default.
- `max_width`: Width in terminal columns of the redraw window (default: `terminal.columns()`, via
  `**kwargs`). The visible input window is reduced by the prompt's visible width when the prompt
  shares the row. It controls how much of the buffer is displayed/redrawn; it does not limit how
  many characters the buffer accepts. Leave it unset for normal terminal-width redraws. Setting it
  wider than the terminal can wrap redraw output onto later rows. A configured terminal width (for
  example `BBSENGINE_MAX_WIDTH`) is honoured through `terminal.columns()`.

For example, `inputstring("Command: ", max_len=240)` accepts a command up to 240 characters while
keeping its redraw window sized to the terminal. Do not pass `max_width=240` to increase the
accepted command length; `max_width` is the display/redraw width.
- `mask`: one rule for every redraw (`_field_text`): `None` (the default) shows the text as typed; `""` shows
  nothing: the field is not cleared or written, and the cursor stays at the field's start (it does not follow the typed keys); a character (e.g. `mask="*"`)
  shows that character once per typed character.
- `completer`: Tab completion callback; see Tab Completion
- `verify`: Validation callback `verify(buffer, **kwargs) -> bool`, run on Enter
- `args`: Application args namespace (passed to verify and completer)
- `pool`: Database connection pool (passed to completer via kwargs)
- `insert_tabs`: If True, a tab inside pasted text is inserted as `\t`
  (for an editor). Default False: a pasted tab is shown as a space. A typed Tab
  is always completion, regardless of this flag.
- `noneok`: Allow empty input (default: `True`). With `noneok=False`, Enter on an
  empty line beeps and reprompts; the caller gets input only once something is typed.
- `allowed`: String of characters accepted while typing and pasting (default: `None`,
  no restriction). Any other character beeps and is dropped.
- `filter`: Regular expression the whole buffer must match on Enter (default: `None`).
  A non-matching value beeps and reprompts, as a failed `verify` does. The pattern is
  checked on Enter only, not per keystroke, so a partial value such as `-` can be typed.
  An invalid pattern raises `re.error` from the call; the terminal is restored first.
- `**kwargs`: Remaining arguments are passed to the `completer` callback.

**Terminal state during the call:**
- The INS/OVR mode is a bottom-bar fragment, not part of the input line. The prompt
  registers it when it starts, redraws the bar when the mode changes, and removes it
  and redraws the bar when it returns. A plain bottom-bar update uses `{savecursor}` /
  `{restorecursor}` to save and restore the cursor, which queries the cursor position first.
  Pass `bottombar=False` to skip these repaints (see `bottombar.md`).
- The tty is held in raw mode for the whole prompt (`begin_raw_session()`), and
  restored on return, exception, and Ctrl-C (see `io_getch.spec`).
- The terminal's mouse-reporting modes (1000, 1002, 1003, 1006) are reset for the prompt
  (tracking is off during editing) and, on exit, only the modes the terminal reported as on
  are turned back on. The mode query (DECRQM) is withheld from the terminals on the blocklist in
  `io/data/decrqm_blocklist.json`, and `inputstring()` never sends it or any probe itself (see
  `io_common.md`, Mouse state). `common.MOUSE_STATE_MANAGED = False` disables all of this.

**Concurrency:** the module-level key table `KEY_ACTIONS` is shared by all
callers. Key handlers are looked up under `_key_actions_lock` and run outside it.
A redraw runs outside `_current_stream_lock` because `echo()` takes that lock.

**Per-call keys.** A prompt installs its own closures for `KEY_ENTER`, `KEY_UP`,
`KEY_DOWN`, `KEY_DELETE`, `KEY_PAGEUP`, `KEY_PAGEDOWN`, `KEY_F1` and `KEY_F2`-`KEY_F12`.
It snapshots the entries it replaces and restores them when it returns, raises or is
interrupted, so a later prompt does not inherit them.


---

### Key Mapping Functions

```python
add_key_mapping(key_string, action_lambda)
remove_key_mapping(key_string)
```

`add_key_mapping()` replaces the handler for a key in the shared `KEY_ACTIONS`
table and records the handler it replaced. `remove_key_mapping()` undoes the most
recent add for that key by restoring the earlier handler. If the key had no
handler before the add, the key is removed. This lets an editor take over
`KEY_LEFT`, `KEY_BACKSPACE`, and others and give them back, so later prompts keep
the defaults.

---

### Helper Functions

```python
move_cursor(row, col)
```

Move cursor to specified position.

---

```python
get_current_word(buffer, curpos) -> (prefix, word_start, word_end)
```

Find the word at the current cursor position.

**Returns:**
- `prefix`: Text before the word
- `word_start`: Starting index of the word
- `word_end`: Ending index of the word

Words are defined as alphanumeric sequences (`\w+`).

---

```python
common_prefix(matches) -> str
```

Return the common prefix of a list of strings.

---

## Key Bindings

| Key | Action |
|-----|--------|
| `KEY_LEFT` | Move cursor left |
| `KEY_RIGHT` | Move cursor right |
| `KEY_HOME` / `Ctrl+A` | Move to line start |
| `KEY_END` / `Ctrl+E` | Move to line end |
| `KEY_BACKSPACE` | Delete character before cursor |
| `KEY_CTRL_W` | Cut previous word (Ctrl+W) |
| `KEY_CUTTOBOL` | Cut to beginning of line |
| `KEY_YANK` | Paste from yank buffer |
| `KEY_F1` | Show `f1_help` inline |
| `KEY_ENTER` | Accept input |
| `KEY_TAB` | Tab completion (see Tab Completion) |

`KEY_INSERT` toggles insert and overwrite mode; the bottom bar shows `[INS]` or `[OVR]`.
The toggle is local to each call. Ctrl+W (`\x17`) produces `KEY_CTRL_W`
and Ctrl+Y (`\x19`) produces `KEY_YANK` in the reader.

## Handler Functions

All handlers follow the signature:
```python
def handler(buffer, curpos, scroll_offset, max_width) -> (buffer, curpos, scroll_offset)
```

### Built-in Handlers

- `handle_left`: Move cursor left (bell if at start)
- `handle_right`: Move cursor right (bell if at end)
- `handle_home`: Jump to line start
- `handle_end`: Jump to line end
- `handle_backspace`: Delete character before cursor
- `handle_cuttobol`: Cut from cursor to beginning of line
- `handle_cutpreviousword`: Cut previous word (word boundary: `\w`)
- `handle_yank`: Paste yank buffer at cursor
- `handle_help`: Stub handler (logs trace)
- `handle_key_enter`: Process Enter key with optional verification

## Display Functions

```python
redraw_line(prompt, buffer, max_len, start_row, start_col, curpos, scroll_offset, max_width,
            mask=None, insert_mode=True)
```

Clear and redraw the input line. Handles both regular and masked input. The line
holds the prompt and the text only; the INS/OVR mode is not drawn on it (see
Terminal state during the call).

With an empty mask (`mask=""`) the redraw writes nothing for the field: it does not clear it with
spaces and does not write the masked text. It only moves the cursor to the typed position
(`6744ff4` and `52b8fd6`). Without this, an empty mask still showed a moving row of spaces.

### Input origin

The input line starts where the prompt left the cursor. `inputstring` draws the prompt, reads the
engine's tracked cursor, and uses it as the origin for the text and the cursor. The origin is read
before the bottom bar paints, since the bar saves and restores the cursor around its paint.

If the terminal does not answer the cursor query (`get_cursor_position`), the origin is row 1, column 1
and the field still starts. A timeout does not fail the read (`6744ff4`).

- A prompt with no `{f6}`: the tracked position after the prompt, including any `{curpos}`, ACS
  box drawing, or other cursor move the prompt made.
- A prompt with `{f6}` (for example `status{f6}input: `): the input starts on the row below the
  last break, at the tracked column (the indent, 0 by default). `{f6}` advances the tracked row.
- Relative cursor moves inside a drawing
- The origin, window and text column are computed by the shared rule in
  `bbsengine6/io/inputorigin.py` (`input_origin`), which `inputstring`, `inputchoice` and
  `inputboolean` all use. The rule reads the tracked position before the prompt is measured,
  since measuring a prompt can move the tracked cursor (an `{f6}` in the prompt).
 (for example `{cursorup}{cha:1}{cursorright:2}` after a
  box) are tracked (see `io_echo.md`, Cursor Control), so a prompt drawn inside a box starts its
  input inside the box.
- The text window and the text column use the input origin. Without a break the window is
  `max_width` minus the prompt's visible width, since the prompt shares the input row. After an
  `{f6}` the input is on its own row, so the window is the full `max_width` and the text starts at
  the origin; the prompt above does not shrink it.
- If the tracked position is not usable, the origin falls back to the start position plus the
  prompt's width (`rendered_length`). `rendered_length` counts visible text only, so it is not
  used when the tracked position is available.

The colour and attributes in effect when the prompt is drawn are preserved across the input line,
and the input is drawn in the colour the caller set (see `io_echo.md`, Colour and attributes).

The input starts where the prompt left the cursor. `inputstring` draws the prompt, then
reads the engine's tracked cursor (`common._terminal_state`) before the bottom bar is
painted, and uses that position as the origin for the text and the cursor:

- A prompt with no `{f6}`: the origin is the tracked position after the prompt, which
  includes any `{curpos}`, ACS box drawing, or other cursor moves the prompt makes.
- A prompt with `{f6}`: the origin is the row below the last break, at the tracked
  column, which is the indent (0 by default). `{f6}` advances the tracked row (see
  `io_echo.md`, Cursor Control).
- The origin is read before the bottom bar paints, because the bar saves and restores the
  cursor around its paint.
- If the tracked position is not usable, the origin falls back to the start position
  plus the prompt's width (`rendered_length(prompt)`).

The tracked column is 0-based at the start of a row, and `{curpos}` takes 1-based
columns; the origin is returned as a 1-based column.

---

```python
print_matches(matches) -> int
```

Print tab completion matches in columns. Returns number of lines printed.

## Tab Completion

`handle_tab_manager` processes Tab. Its behavior, by word under the cursor:

- **Non-empty word, one match**: the word is replaced by the match.
- **Non-empty word, several matches**: the buffer is unchanged; the matches are
  listed on a second press of Tab on the same word.
- **Non-empty word, no matches**: bell; the buffer is unchanged.
- **Empty word**: Tab lists every completion. A further Tab on the same list
  rings the bell.
- **Repeated Tab on a single match**: bell.

A Tab only updates completion state; it does not reach the character-insert
branch, which clears that state.

A typed Tab is one keypress and always goes to completion. Tab inside pasted
text is handled by the paste path (see Paste Input).

**Scrolling Logic:**
When matches are printed, the terminal may scroll. `handle_tab_manager` detects this and updates `start_row` to ensure `redraw_line` draws at the correct screen position.

**Callback signature:**
```python
def completer(word, curpos=..., **kwargs) -> list[str]
```

**Behavior:**
- The completer receives the **word under the cursor**, not the whole line. For
  a second word, `hello ban` + Tab passes `ban`, and the result is `hello banana`.
  The word is `""` when the cursor is not on a word.
- `curpos` is passed by keyword.
- Additional `**kwargs` passed to `inputstring` are forwarded to the completer.
- A completer with the attribute `accepts_full_buffer = True` additionally
  receives `full_buffer`, `word_start`, and `word_end`. This opt-in context lets
  filename completers resolve directory prefixes containing punctuation such
  as `/`, `$`, or `~`; completion results still replace only the current word.
- Returns the list of matching strings (replacement words for the word under the cursor).
- The test script `tests/tab_complete_check.py` checks these cases on a pty.


## Paste Input

A paste delivers several characters at once. When two or more keys are queued,
`_take_paste_burst()` takes the leading run of text and inserts it as text:

- Printable characters are inserted literally. A newline or carriage return ends
  the entry, as Enter does.
- A tab is paste text only when printable text follows it in the queue. A Tab
  with nothing but Tabs (or nothing) after it is left for completion, so a typed
  Tab or double Tab still completes.
- Backspace (`\x7f`, `\x08`) stops the batch and runs as a key.
- Other control bytes are dropped from paste text.
- An escape sequence at the head of the queue is a real key; it is not batched.
- Paste text is truncated at `max_len`; a paste that is cut beeps once.
- A paste moves the cursor and scrolls the window to keep it visible, as typing does.

**Bracketed paste.** For the duration of the prompt, `inputstring()` asks the
terminal to wrap pastes in `ESC[200~` ... `ESC[201~` (`ESC[?2004h`), and turns the
mode off on return, exception or Ctrl-C. The reader returns the body between the
markers as one `PASTE:` key, and the prompt puts that text back on the queue so
the paste-batch rules above apply. A newline inside a bracketed paste ends the
entry, as Enter does; the text after it stays queued for the next read. Terminals
that ignore the mode still paste as plain keys. `common.BRACKETED_PASTE_MANAGED`
set to False disables the mode request.

**Overflow.** A typed key that cannot fit within `max_len` beeps once and is
dropped. In overwrite mode a full buffer still accepts keys, so there is no beep.
(`max_len` is the entry limit. The visible window is separate; see `max_width`.)

Pasted tabs become a space unless `insert_tabs=True`.

## Input Verification

The `verify` callback is called when Enter is pressed:

```python
def verify(buffer, **kwargs) -> bool
```

- `buffer`: The current input string
- `kwargs`: Contains `args`, `pool`, and other optional params passed to `inputstring()`
- Return `True` to accept input
- Return `False` to reject (bell sounds, input remains)
- Can raise exception to handle errors

## Display Logic

The main loop manages display:

1. Check `_input_dirty` flag → refresh if needed
2. Compare display string → update if changed
3. Position cursor
4. Read key input
5. Process through handlers
6. Update scroll offset

### Scroll Handling

- Input scrolls horizontally when `curpos >= scroll_offset + window`, where `window`
  is `max_width` less the prompt and indicator width. A paste scrolls the same way
  as a typed key.
- Scroll offset adjusts to keep cursor visible

## Recent Fixes (bbsengine6, 2026)

- **Empty Enter**: `noneok` now controls it (default accepts; `noneok=False` reprompts).
- **`filter` and `allowed`**: implemented as documented in Public API.
- **Enter in a paste batch**: an Enter at the head of a batch is a command and waits
  for the key path, so `noneok` and `filter` apply to it. Text typed after a rejected
  Enter is kept.
- **Key handler run under a lock**: handlers now run outside `_key_actions_lock`;
  they write to the terminal, which takes another lock.

- **Arrow keys leaked as `^[[D`**: fixed by the raw session (tty stays raw during the prompt).
- **Click-drag selection broken in the prompt tab**: mouse modes were reset even when
  the terminal did not answer DECRQM. Now only modes reported on are changed.
- **Pasted characters dropped, Tab and Ctrl-A in paste**: the paste batch inserts text
  literally (see Paste Input).
- **Second-word completion**: the completer receives the word under the cursor.
- **Double Tab on empty input printed nothing**: a Tab fell into the insert branch and
  cleared completion state. Fixed; a double Tab lists all completions.
- **Default key handlers lost after an editor session**: `remove_key_mapping()` now
  restores the handler an override replaced.
- **Self-deadlock on redraw**: a redraw ran under `_current_stream_lock` and `echo()`
  re-acquired it. The redraw now runs outside the lock.

## Recent Fixes (May 2026)

### Lock Contention with getch()
- **Problem**: Lock was acquired immediately before `getch()` call, causing contention
- **Solution**: Removed unnecessary lock acquisition right before `getch()`
- **Result**: `getch()` can now properly manage locks without external interference

### Cursor Positioning Echo Codes
- **Problem**: `{curpos:...}` escape codes in echo() were interfering with getch() input processing
- **Solution**: Replaced `{curpos:...}` echo calls with raw ANSI escape sequences (CSI codes)
- **Benefit**: Avoids echo's command processing which was consuming input or corrupting terminal state
- **Result**: KEY_ENTER and all key processing now works correctly in inputstring()

## Known Issues / TODOs

0. **Not built from the plan** (documented so the gaps are visible):
   - Per-call keys are restored on exit, but the table is still one shared dict; two
     prompts running at the same time in different threads would still interfere.
   - Asimov has its own copy of `inputstring` and `inputinteger`
     (`asimov/src/asimov/io/`). It is a separate submodule and is not updated here;
     its `noneok` default is still `False`, and it ignores `filter` and `allowed`.
   - `inputinteger` validates a single integer. Its regex does not accept a list of
     values (`1 2`), although the function can return a list.
1. ~~`get_current_word()` is a stub~~ - now properly finds word at cursor position using alphanumeric boundaries
2. ~~Some echo calls use inconsistent escaping~~ (FIXED - standardized to `"{command}"` for static commands)
3. ~~Lock contention between inputstring() and getch()~~ (FIXED - removed unnecessary lock acquisition)
4. ~~Cursor positioning interfering with input~~ (FIXED - use raw ANSI codes instead of echo commands)
