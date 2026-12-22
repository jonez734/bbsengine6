# bbsengine6.ed — terminal text editor

> Status: canonical description of the current `bbsengine6.ed` implementation. The editor has a visual mode and a legacy
> line mode. The installed `ed` command starts visual mode; `--mode line` selects line mode.

`bbsengine6.ed` is the package's terminal text editor. It owns a document buffer, cursor and viewport state, file
operations, key-sequence dispatch, and a bottom-bar/screen lifecycle that can be used either by the standalone CLI or by
an embedded BBS module.

## Contents

- [Package and entry points](#package-and-entry-points)
- [Runtime architecture](#runtime-architecture)
- [Buffer and cursor model](#buffer-and-cursor-model)
- [Input and key dispatch](#input-and-key-dispatch)
- [Visual-mode bindings](#visual-mode-bindings)
- [Block, find, and replace](#block-find-and-replace)
- [File behavior](#file-behavior)
- [Visual screen and bottom bar](#visual-screen-and-bottom-bar)
- [Line mode](#line-mode)
- [Lifecycle and embedding](#lifecycle-and-embedding)
- [Tests and known limitations](#tests-and-known-limitations)

## Package and entry points

The implementation lives in `py/src/bbsengine6/ed/` and is included by the package's `bbsengine6*` setuptools package
discovery rule.

| Entry point | Contract |
|---|---|
| `ed` console script | Registered by `[project.scripts]` as `bbsengine6.ed.cli:main`. Accepts an optional filename and `--mode visual|line`; defaults to visual mode. |
| `py/src/ed.py` | Compatibility launcher that delegates to `bbsengine6.ed.cli.main`. |
| `bbsengine6.ed.run(args, moniker, mode="visual", filepath=None, input_func=None, test_mode=False, standalone=False)` | Runs one editor mode and returns the final buffer as a string, or `None` when no result is available. `input_func` substitutes for key input in tests. |
| `bbsengine6.ed.main(args, **kw)` | BBS module callback. Uses `kw["kind"]` as the mode (default `visual`), and optional `filepath` and `moniker`; returns a boolean. It runs embedded (`standalone=False`). |

The package also exposes the conventional module callbacks `init`, `access`, `buildargs`, and `help`. `buildargs` accepts no
editor-specific arguments. The CLI's `main(argv=None)` returns status `0` when the editor returns a string and `1` when it
returns `None`.

`standalone` describes screen ownership, not the editor mode. A standalone invocation initializes and shuts down the
bottom-bar screen. An embedded invocation preserves the host's terminal margins and restores only the editor's
bottom-bar registry scope.

## Runtime architecture

| Module | Responsibility |
|---|---|
| `ed/common/state.py` | `BufferLine`, `EditorBuffer`, `BufferSnapshot`, `EditorState`, `EditorSession`, and state construction. |
| `ed/common/buffer.py` | Cursor-aware character insertion/deletion, hard-line split/join, and soft word wrapping. |
| `ed/common/fileops.py` | UTF-8 loading, atomic saving, clean-baseline tracking, and content extraction. |
| `ed/common/commands.py` | Editor-local sequence registry and callbacks for cursor/editing, files, search, blocks, windows, undo/redo, and prompts. |
| `ed/common/keys.py` | Public `handle_key` entry point and compatibility helpers. Printable characters not consumed by a command are inserted into the active buffer. |
| `ed/common/ui.py` | Help/notification screens, bottom-bar fragment registration, status text, and legacy exit prompt. |
| `ed/visual/` | Visual-mode event loop and cell-aware screen renderer. |
| `ed/line/` | Legacy line-oriented editor and its dot commands. |
| `ed/cli.py` | Standalone CLI parser and full bottom-bar shutdown. |

The visual editor owns an `EditorSession`, which contains independent `EditorState` objects for open panes and tracks the
active pane, test input callback, CLI args, moniker, clipboard, exit request, and the session-wide render mode
(`raw`/`markdown`). `EditorState` holds one pane's document, cursor, viewport, preview scroll offset, dirty state, block
markers, history, and transient/status messages.

## Buffer and cursor model

### Data structures

- `EditorBuffer.lines` is an ordered list of `BufferLine` rows. Each row has `text`, `justify`, `read_only`, `soft_wrap`,
  and optional `group_id` fields.
- `EditorBuffer.newline`, `final_newline`, and `encoding` retain file-level format. The current supported encoding is
  UTF-8.
- `EditorState.cursor_y` and `cursor_x` are zero-based line and character offsets. Rendering maps `cursor_x` to terminal
  cells (including tabs and wide characters) for the physical cursor column.
- `scroll_offset` is the vertical viewport origin; `scroll_x` is the horizontal cell offset for long rows.
- `clean_snapshot` records the last loaded/saved document. Edits set `modified`; undoing back to the clean snapshot clears
  the modified marker.

### Hard and soft line breaks

A hard Enter is represented internally by a trailing `{f6}` marker on the preceding row and a new row after it. The
marker is stripped from display and serialized text; it is not part of user-visible content. `split_line` moves the text
after the cursor to a new hard line. Backspace at column zero joins with the previous row; Delete at the visible end of a
row joins the next row. Left/Right navigation across a row boundary changes the cursor without joining text.

Soft wrapping is represented by additional `BufferLine` rows with `soft_wrap=True` and a shared `group_id`. The renderer
labels continuation rows with suffixes (`1a:`, `1b:`); a hard line uses its actual line number even when it retains a group
id from a prior split. The wrap width is terminal width minus the rendered line-number prefix. It is measured in display
cells; tabs advance to the next eight-column tab stop, combining marks take zero cells, and East Asian wide/full-width
characters take two cells.

When a word reaches the right text boundary, the break space and the remaining suffix are moved onto a continuation row.
The cursor is translated by the removed space and remains after the portion of the word already typed. This preserves
the word and any following suffix in document order. If no breakable space exists in the wrapping region, the row is not
hard-split; horizontal scrolling keeps the cursor visible.

`recalculate_wrap` currently identifies the soft-wrap group but does not reflow it. Automatic soft wrapping is performed
by insertion at the wrap boundary; deleting text does not yet rebuild all affected continuation rows.

### Editing and history

- Insert mode inserts characters; Insert toggles overwrite mode. Tab inserts a literal tab, displayed at an eight-cell
  tab stop.
- Enter splits a hard line. Backspace/Delete behavior at line ends is described above.
- Undo/redo use per-state snapshots of lines, newline/EOF metadata, and cursor position. Consecutive typed characters
  share one undo unit until a one-second pause, navigation, or another command; command-level block/replacement edits
  remain individual undo units. A successful save updates the clean baseline and clears undo/redo history, so undo
  cannot cross a save boundary.
- Read-only rows reject character insert/delete and hard-line split/join. Copy can read such rows; moving a block that
  contains a read-only row is refused.

## Input and key dispatch

The visual editor uses `common.commands.COMMANDS`, a mapping from tuples of normalized key names to callbacks. Single-key
and multi-key bindings use the same registry. Registering and unregistering a command is editor-local and does not change
the shared `bbsengine6.io.inputstring` key map.

The default Ctrl-K prefix is the raw control byte `\x0b`, normalized to `KEY_CTRL_K`. Letter suffixes are case-insensitive.
The dispatcher stores partial sequences in `EditorState.pending_keys`; the visual loop waits up to 0.8 seconds for a
suffix. An unknown suffix rings the bell and is consumed. A prefix timeout clears the pending sequence and keeps the
editor open. Normal idle reads use a two-second timeout so the visual loop can refresh terminal dimensions.

`handle_key` first offers the key to the sequence dispatcher, then inserts an unconsumed printable one-character key.
Ctrl-Z and Ctrl-_ normalize to undo; Ctrl-R normalizes to redo; Ctrl-L repeats the last search forward. Consecutive
typed characters within one second share a single undo unit, with navigation or any command ending the group. Ctrl-C is
normally the input layer's interrupt; during individual replacement it is caught locally and cancels only the replacement
loop.

## Visual-mode bindings

| Key | Action |
|---|---|
| Arrow keys | Move by character or row. Left/Right cross line boundaries without editing. Up/Down keep the current logical column where possible. |
| Home / Ctrl-A; End / Ctrl-E | Move to beginning/end of the current row. |
| Page Up / Page Down | Move by a viewport-sized number of rows and scroll. |
| Backspace | Delete before the cursor; at column zero join the previous row. |
| Delete | Delete at the cursor; at the visible row end join the next row. |
| Enter | Insert a hard line break. |
| Tab | Insert a tab character. |
| Insert | Toggle insert/overwrite mode. |
| Ctrl-_ / Ctrl-Z / Ctrl-R | Undo on Ctrl-_ or Ctrl-Z; redo on Ctrl-R. |
| Ctrl-L | Find the next match forward, reusing the last query, case setting, and block scope; does not wrap. |
| F1 / F2 | Show editor help / notifications for the session moniker. |
| F3 | Cycle Raw source → Markdown Preview → Echo Preview → Raw for the whole session. |
| Ctrl-K+B | Set or reposition the block beginning. Retains the current end marker. |
| Ctrl-K+K | Set or reposition the block end. |
| Ctrl-K+C / Ctrl-K+M | Copy / move the inclusive line block to the cursor row. |
| Ctrl-K+X | Exit after save/discard/cancel handling for modified buffers. |
| Ctrl-K+W | Close the active pane after dirty-buffer handling; closing the last pane exits. |
| Ctrl-K+S / Ctrl-K+E | Save (prompting for a name when needed) / open a file in the active pane. |
| Ctrl-K+F | Find or replace; see [Block, find, and replace](#block-find-and-replace). |
| Ctrl-K+L | Go to a positive 1-based line number; values past EOF select the last line. |
| Ctrl-K+N / Ctrl-K+P | Activate next / previous pane. |
| Ctrl-K+O | Create and focus a new empty pane in a horizontal split (panes stacked top/bottom). |

The active window state is independent of other panes. Ctrl-K+O starts an empty buffer; Ctrl-K+E can open a file there.
The renderer refuses new splits when the screen is too short for the additional pane.

Raw is the default mode and displays source text literally, including Markdown punctuation, brace-delimited strings, and
emoji shortcuts. The visual renderer calls `io.echo(..., literal=True)` for source rows so text is not interpreted as BBS
markup. Markdown Preview parses the complete document, hides Markdown delimiters according to the supported syntax, and
is read-only. Echo Preview interprets palette/RGB colors, text attributes, and runtime variables recursively under a
style-only policy. Cursor movement, screen/scroll-region controls, hard-line controls, ACS, and unknown commands remain
visible as source, including when nested in a variable. Echo Preview is also read-only. Arrow/Page keys scroll previews;
content mutation commands and printable input are rejected. F3 returns to Raw without changing the source buffer, cursor,
modified state, or undo history. The render mode is session-wide across all panes. The bottom bar shows the next F3 mode
and the current preview position.

## Block, find, and replace

### Blocks

Block markers store `(line, column)` positions. Repositioning the beginning retains the end so a user can adjust the
selection before an operation. Endpoints are order-independent; operations select whole lines inclusively between their
line numbers. Columns are retained as markers but do not trim the first or last line.

- Marking both endpoints at exactly the same line and column clears both markers and displays a transient “Block
  cleared” bottom-bar notice.
- Ctrl-K+C inserts a deep copy of the selected `BufferLine` rows at the current cursor row and stores a copy in the
  session's internal line clipboard. It is an insertion operation, not a system clipboard integration.
- Ctrl-K+M removes and reinserts the selected rows. It refuses read-only source rows and targets inside or immediately
  after the selected block.
- A successful marker/copy operation posts a transient bottom-bar notice (three-second monotonic-clock timeout).

### Find and replace

Ctrl-K+F prompts for a literal search term, then for an option string. The options can be combined:

| Letter | Meaning |
|---|---|
| `I` | Case-insensitive matching. |
| `R` | Replace; prompts for replacement text and then `A` (all) or `I` (individual). |
| `B` | Search backward from the current cursor. |
| `K` | Limit the operation to the marked block's inclusive line range; requires both markers. |

Search is line-based, literal (the query is escaped before regex matching), and does not wrap at EOF. Forward search
starts at the current cursor; backward search selects the prior match. Read-only rows can be searched but are skipped by
replacement.

Ctrl-L repeats the most recent query forward, retaining its case-insensitive and block-scope options. It advances beyond
the current match while allowing overlapping matches. The active match is highlighted with inverse video; Ctrl-L clears
that highlight before advancing, then highlights the next result. If no result remains, the old highlight is cleared. It
stays exhausted on repeated Ctrl-L rather than returning to the final result. It reports “No previous search” until
Ctrl-K+F has set a query.

- Replace-all reports the number of replacements.
- Individual replacement visits matches in the chosen direction and asks `Y/n` for each one. Ctrl-C stops the loop;
  replacements already applied remain. Undo treats a replacement command as one unit.
- Search/replace scope uses line bounds, not character-column bounds, for the current block.

### Filename/search prompts

Visual filename prompts use `bbsengine6.util.inputfilename(args, prompt, default, ...)`; the editor supplies the args
object and an empty default. The label is temporarily displayed in the bottom bar, and the input cursor starts
immediately after its visible text on that row. The field width is limited to the remaining bar width, preventing
inputstring's initial clear/redraw from wrapping the label onto another row. The prior bottom-bar state is restored after
the prompt returns or errors. Line-mode Save As/Read prompts also use `inputfilename`, with their label supplied as the
utility prompt. Search, replacement, line-number, and choice prompts are not filenames and use `io.inputstring` or
`io.getch`. Empty/cancelled filename prompts do not open or save a file.

`inputfilename` uses Tab completion for directory entries. Completion lookup expands environment variables and leading
tilde-user components while preserving the spelling already typed in the field; the accepted result is expanded with
`expandvars` and `expanduser`. Expansion applies across the path, including a component such as `/foo/$HOME/bar`.
Directory completions end in a separator, and an accepted path that resolves to a directory is returned with a trailing
separator. A custom completer may be supplied to override filesystem completion.

## File behavior

- `MAX_FILE_SIZE` is 1 MiB (1,048,576 bytes). Exactly 1 MiB is accepted; larger files are refused before or during a
  bounded read. `FileTooLargeError` is a `ValueError` subclass.
- Files decode as strict UTF-8. Missing/unreadable paths and invalid UTF-8 are surfaced to the caller; an initial visual
  open failure displays a message and leaves a new buffer rather than silently treating bad data as a successful load.
- Loading records a newline style (`CRLF`, else `CR`, else `LF`) and whether the file ended in a newline. Line breaks
  normalize in memory; saving emits the detected style and final-newline state. Mixed newline styles are normalized to
  the detected style, not preserved per line. `get_content()` returns `\n`-joined logical text without a final newline.
- An explicit Ctrl-K+E for a missing path starts a new empty buffer associated with that path. Other read failures do not
  become empty buffers.
- Save writes a same-directory temporary file, flushes/fsyncs it, retains existing permission bits when replacing, and
  atomically replaces the resolved path. Symlink targets are updated rather than replacing the symlink. Existing files
  with no write permission bits are refused. Failed writes leave the original intact and keep the buffer modified.
- A new file uses UTF-8 and the buffer's newline setting. Empty buffers serialize to an empty file; a nonempty buffer
  emits a final newline only when `final_newline` is set.
- Dirty buffers are protected before opening another file, closing a pane, or exiting. Interactive choices are save,
  discard, or cancel; failed/cancelled saves do not discard the buffer.

The line-mode `.r` command accepts an empty file and reports read errors. Both modes use the shared file operations.

## Visual screen and bottom bar

Visual rendering erases/homes with the supported `{cls}` echo variable, then explicitly positions each screen row and
writes it with `end=""`, `wordwrap=False`. This avoids implicit output newlines and terminal autowrap shifting the
rendered content. The active cursor is positioned after the rows; bottom-bar rendering saves/restores that cursor.

The left bottom-bar area shows insert/overwrite state, filename, modified marker, and a filename-derived syntax label
(Markdown, Python, PHP, JavaScript, JSON, TOML, C, Makefile, or generic Text). This is an indicator only; it is not
syntax highlighting. The right area shows 1-based row and column. Transient block notices temporarily replace the left
status and expire automatically.

Tabs expand to 8-cell stops. Combining marks and East Asian wide/full-width characters are accounted for when clipping,
justifying, scrolling, and placing the cursor. Long rows scroll horizontally to keep the cursor visible. Terminal size is
rechecked during periodic idle redraws. Multiple panes share the terminal width and are stacked vertically, with a
divider and active-pane indicator.

## Line mode

Line mode is selected with `--mode line` or `run(..., mode="line")`. It lists numbered rows and accepts a line number to
edit or `.` followed by a single-letter command:

| Command | Action |
|---|---|
| `.h` | Help. |
| `.x` | Exit with dirty-buffer confirmation. |
| `.s` | Save; prompts for a filename when new. |
| `.l` | List rows. |
| `.r` | Read/open a file, with dirty-buffer confirmation. |
| `.n` | Create a new empty buffer, with dirty-buffer confirmation. |
| `.i` | Insert a blank row at a 1-based line. |
| `.d` | Delete a row or inclusive range such as `2-4`. |
| `.e` or a line number | Edit a row's text. |

F1 and `?` show help. Enter appends a blank row. Dot-command cancellation by Enter/Backspace returns to the main prompt.
Line mode shares file safety and CLI/embedded cleanup rules but does not implement the visual mode's block/search command
table or pane model.

## Lifecycle and embedding

### Standalone CLI

`ed.cli.main` passes `standalone=True` into `run`. The selected mode initializes the bottom-bar screen. On return, the CLI
calls `bottombar.shutdown()` in `finally`, clearing the screen/bar and resetting the terminal's scroll region, even if the
editor exits with an exception.

### Embedded BBS module

`bbsengine6.ed.main` invokes `run` with the default `standalone=False`. Visual and line modes push the existing bottom-bar
registry state, register the editor fragment, then unregister and pop that scoped state on exit. Embedded cleanup does
not initialize or reset host margins and does not globally shut down unrelated bar fragments. The host remains
responsible for repainting its screen after the editor returns.

### Test mode

`test_mode=True` avoids real terminal initialization/rendering, uses fixed dimensions (visual 80×24, line 80×15), and
accepts `input_func` for deterministic key sequences. Passing no input callback causes the test-mode prompt helper to
return `None` rather than block.

## Tests and known limitations

Focused coverage lives in:

- `py/tests/test_ed.py` — buffer primitives and state basics.
- `py/tests/test_ed_line.py` — line-mode commands and lifecycle.
- `py/tests/test_ed_integration.py` — visual key sequences and editor behavior.
- `py/tests/test_ed_features.py` — dispatch, block/search/file/window behavior, Unicode rendering, and boundaries.
- `py/tests/test_ed_cli.py` — console script argument/status/shutdown behavior.
- `py/tests/test_ed_visual_pty.py` — real terminal redraw, bottom-bar prompts, wrapping, and teardown.
- `py/tests/test_echo_markdown.py` — opt-in Markdown formatting and literal echo output.

Current limitations:

- Soft wrapping is space-based. A word with no usable preceding space is not split; horizontal scrolling is used instead.
- `recalculate_wrap` is currently a no-op, so edits/deletions inside an existing soft-wrap group do not fully reflow that
  group. Insertion wrapping is the implemented path.
- Blocks operate on whole lines. Stored endpoint columns are used for equality/clear semantics, not partial-line selection.
- The internal block clipboard is not an operating-system clipboard, and there is no general Ctrl-V paste binding.
- Search operates within a single line and does not wrap around the file. Syntax labels do not imply syntax-aware editing.
- Markdown Preview is an output mode, not syntax highlighting; editing is done in Raw mode. Preview formatting is limited
  to the terminal Markdown subset described in `io_echo.md`. Markdown mode is not used by line mode.
- Undo history is in-memory and per window; it is not persisted and is not explicitly size-bounded.
