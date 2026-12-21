# bbsengine6.io.echo Specification

## Overview

`echo.py` is a terminal output module that provides enhanced text rendering with inline commands, colors, cursor control, and formatting. It processes text containing curly-brace commands (e.g., `{yellow}`, `{f6}`, `{curpos:10,5}`) and converts them to terminal control sequences.

## Core Architecture

### Token System

The module uses a **token-based pipeline**:

1. **Tokenization** (`tokenize()`): Parses input text into `Token` objects
2. **Handling** (`_handle_*` functions): Transform tokens into output strings
3. **Writing** (`_write_token()`): Writes processed output to stream

### Token Types

| Kind | Description |
|------|-------------|
| `WORD` | Regular text content |
| `WHITESPACE` | Spaces, tabs, newlines |
| `COMMAND` | Curly-brace commands like `{yellow}`, `{f6}` |
| `EMOJI` | Colon-wrapped emoji like `:smile:` |
| `F6` | Hard newline (`\n`) |
| `COLOR` | ANSI color sequence |
| `ATTR` | Text attributes (bold, italic, etc.) |
| `ACS` | Alternate Character Set (box-drawing) |
| `UNKNOWN` | Fallback for unrecognized input |

### Command Syntax

```
{command}
{command:arg1,arg2}
{command:key=value}
{/command}  (for closing attributes)
```

## Features

### 1. Color Palettes

- **ANSI palette**: Standard 8 colors + 8 light colors
- **C64 palette**: Commodore 64 color scheme (default)
- Background colors via `bg` prefix: `{bggray}`, `{bgwhite}`, etc.
- RGB colors: `{rgb:#RRGGBB}`, `{rgb:RRGGBB}`, or `{rgb:r,g,b}`, each optionally prefixed with `fg,` or `bg,`

### 2. Text Attributes

| Command | Effect |
|---------|--------|
| `{bold}` | Bold text |
| `{italic}` | Italic text |
| `{underline}` | Underlined text |
| `{strike}` | Strikethrough |
| `{inverse}` | Inverse video |
| `{/bold}` | Close attribute |

### 3. Cursor Control

| Command | Description |
|---------|-------------|
| `{curpos:y,x}` | Move cursor to row y, column x (1-based) |
| `{cuu:n}` / `{cup:n}` / `{cursorup:n}` | Move cursor up n rows |
| `{cud:n}` / `{cursordown:n}` | Move cursor down n rows |
| `{cuf:n}` / `{cursorforward:n}` / `{cursorright:n}` | Move cursor forward n columns |
| `{cub:n}` / `{cursorback:n}` / `{cursorleft:n}` | Move cursor back n columns |
| `{home}` | Move cursor to home (1,1) |
| `{cha:n}` | Cursor horizontal absolute (column n, 1-based) |
| `{savecursor}` / `{decsc}` | Save cursor position, colour and attributes |
| `{restorecursor}` / `{decrc}` | Restore cursor position, and re-emit the saved colour and attributes |

Relative cursor moves (the names in the table above) and `{cha:n}` also update the tracked
cursor, so the engine knows where the terminal cursor is after them. The moves are recorded on
the token by their handler and applied once, in the token writer (`_write_token`), so a move
is never applied twice even though the handler can run more than once per command. A relative move changes the tracked row or column by its
count. `{cha:n}` sets the tracked column to `n` (1-based, like `{curpos}`). Every move is clamped
to the terminal's size when that size is known; with no terminal, the position is moved but not
clamped. The tracked update happens once per written move (in the token writer), so a move is
not applied twice.

`{f6}` is a hard line break. It moves the tracked cursor down one row per break
(`repeat` breaks move it `repeat` rows) and resets the tracked column to the indent
(0 by default). The tracked row and column are what `inputstring` reads to place
input after a prompt (see `io_inputstring.md`, Input origin).

`{decsc}` sends the terminal's own save-cursor sequence (`ESC 7`, VT10x DECSC), and
`{decrc}` sends its restore (`ESC 8`). Neither asks the terminal for a position, so a save
never waits for a reply. The engine also keeps its own copy of the cursor and colour
(`_terminal_state_stack`) so later code can read the saved state back. `{savecursor}` and
`{decsc}` are the same tag, and so are `{restorecursor}` and `{decrc}`.

**Colour and attributes are saved too.** Each save also records the SGR state in effect
at that point: the foreground, the background, and the attributes (bold, italic,
underline, inverse, strike). The engine keeps this state current as escape text is
written (`TerminalState.sgr`, parsed by `io/sgr_state.py`). A restore sends `ESC 8` (the
terminal puts the cursor back) and then re-emits the saved state as one SGR sequence
(`ESC[0;...m`), so the text written next
is drawn in the colour that was active at the save, not the colour written last.

- `{red}A{decsc}B{green}{decrc}C`: `C` is drawn red. The restore writes the saved SGR
  before `C`.
- A save with no colour or attribute in effect records nothing, and a restore emits
  nothing extra.
- The state covers the 16 basic colours, 256-colour and truecolour (`38;5;n`,
  `38;2;r;g;b`), and the attributes above. `{/all}` clears it.

### 4. Display Control

| Command | Description |
|---------|-------------|
| `{erasedisplay}` / `{ed}` | Clear the display |
| `{cls}` | Runtime variable, not a command: expands to `{erasedisplay}{home}` |
| `{eraseline}` / `{elo}` | Erase the current line |
| `{bell}` / `{bel}` | Sound the terminal bell |

### 5. Scroll Regions

| Command | Description |
|---------|-------------|
| `{decstbm:top,bottom}` | Set scroll region |

### 6. ACS Characters (Box Drawing)

Box-drawing characters using DEC Alternate Character Set:

- `{ulcorner}`, `{urcorner}`, `{llcorner}`, `{lrcorner}`
- `{hline}`, `{vline}`
- `{ttee}`, `{btee}`, `{ltee}`, `{rtee}`, `{plus}`
- `{diamond}`, `{bullet}`, etc.

`{acs:on}` and `{acs:off}` switch the character set (`ESC(0` and `ESC(B`). They write no glyph. Before this
fix `{acs:off}` fell through to the glyph path and printed a `?` under the DEC charset.
`{acs:off}` after a `{acs:on}` leaves the tracked cursor where it was.

### 7. Runtime Variables

```python
setvar("myname", "{bold}John{/bold}")
echo("Hello {myname}")  # Expands to Hello John (bold)
```

Predefined variables in `_skin` dict for UI theming. `shadowcolor` defaults to `#000000`; the shared Listbox uses it as
the background color for spaces in its optional drop shadow. Set it to an RGB literal such as `#RRGGBB` or echo markup
such as `{darkgreen}` with `setvar("shadowcolor", value)`; foreground values are combined with `{inverse}` to display as
the background.

The Listbox palette is also provided by `_skin`: `listbox.boxcolor`, `listbox.titlecolor`, and the three
`listbox.item.*` variables style its frame, title, and items. `listbox.outsidecolor` and `listbox.insidecolor` default to
empty strings, disabling optional backgrounds for exterior and non-item interior spaces. The older `listbox.bgcolor` is
retained as a fallback for `listbox.insidecolor` when the latter is empty. `listbox.outercolor` also defaults to empty; when
set before constructing a Listbox, it colors solid-block glyphs in the optional outer padding around the complete Listbox
and its shadow. The padding width is configured with the Listbox's `outerpadding` argument.

### 8. Emojis

Colon-wrapped emoji names: `:smile:`, `:fire:`, `:warning:`, etc. (100+ emojis defined)

### 9. Unicode Symbols

- `{arrow}`, `{arrow_left}`, `{arrow_up}`, `{arrow_down}`
- `{dblhline}`, `{dblvline}`, etc.

### 10. Fullwidth Text

| Command | Description |
|---------|-------------|
| `{fullwidth}` | Enable double-width text (alias of `{decdhl}`) |
| `{/fullwidth}` | Disable double-width text |

### 11. Window Title

`terminal.title(t)` sets the window title. **There is no `{settitle}` command:**
`echo("{settitle:My Window}")` writes the literal text `{settitle:My Window}` to the
terminal. Use `terminal.title()` to set the title.

### 12. Markdown and literal rendering

Markdown is opt-in. The default echo pipeline continues to process bbsengine6
brace commands and emoji shortcuts. `echo(..., markdown=True)` uses the
installed Python-Markdown `extra` extension and maps supported HTML output to
safe terminal styles and rows. Document text is escaped before it is sent
through the brace-command parser. Raw HTML is never executed: recognized
structural wrappers provide layout, and unsupported tags are displayed as
text. Markdown mode cannot be combined with `raw=True` or `literal=True`.

`echo(..., literal=True)` displays text literally without interpreting brace
commands, runtime variables, or emoji aliases. C0/C1 controls other than line feed
are rendered as visible control pictures/text, not sent as terminal commands.
`raw=True` remains the legacy
raw-token output mode. This distinction allows editors to show source such as
`{red}`, `:smile:`, and `**bold**` without interpreting it.

`echo(..., style_only=True)` interprets palette colors, RGB color commands,
text attributes (including their closing forms), literal-brace escapes, and
runtime variables. Variable values are tokenized recursively under the same
policy, so unsafe commands in an expanded value remain visible text. Other
commands are emitted as visible source text rather than dispatched. This
includes cursor movement, screen/scroll-region control, hard-line commands,
ACS, and unknown commands. `style_only` cannot be combined with `raw=True` or
`literal=True`; emoji shortcuts remain controlled by `emoji=`.

The terminal Markdown subset includes headings, emphasis, strikethrough,
inline/fenced code, links, lists, blockquotes, horizontal rules, tables, and
image alt text. The editor uses the same Markdown-to-terminal formatter for its
read-only preview.

## Public API

### Functions

```python
echo(text="", *, flush=True, end=ECHO_END, width=None, wordwrap=True,
     raw=False, literal=False, markdown=False, style_only=False, emoji=True,
     palette=None, level=None)
```

Print text with command processing.

---

```python
echo_iter(text, width=None, wordwrap=True, palette=None, vars=None,
          raw=False, literal=False, markdown=False, style_only=False, emoji=True)
```

Generator yielding tokens for rendering.

---

```python
echo_file(filepath, page_size=20, raw=False, wordwrap=True, end="")
```

Print file contents with paging.

---

```python
rendered_length(text, **kwargs) -> int
```

Calculate rendered text length (excluding control sequences). The length is the
total visible width of the text: an `{f6}` adds no width, but the text on either side
of it is counted as if on one line. It is not the column of the cursor after a line
break; `inputstring` does not use it for that (see `io_inputstring.md`, Input origin).

---

```python
echo_traceback(message="Traceback (most recent call last):", level="error")
```

Print exception traceback with formatting.

---

```python
setvar(name, value)
setoption(opt, value)
getvar(name, default=None)
getoption(opt, default=None)
```

## Configuration

### Global State

- `_terminal_state`: Current cursor position, wordwrap, color state, ACS mode
- `_terminal_state_stack`: Stack for save/restore cursor
- `_terminal_state_stack_enabled`: If False (default), save/restore uses VT sequences (ESC 7/8) and behaves as single slot (peek, don't pop). If True, uses Python stack (pop on restore).
- `_runtime_vars`: User-defined variables
- `_current_palette`: Active color palette

### Options

- `wordwrap`: Enable/disable word wrapping
- `raw`: If True, treat commands as literal text

## Dependencies

- `common.py`: Token class, stream management, terminal state
- `palette.py`: Color definitions (ANSI, C64)
- `const.py`: Terminal constants (ESC, CSI, BEL, etc.)
- `terminal.py`: Terminal size detection

## Output side effects

Every escape the engine writes passes through `write_current_output_stream`, which records the
SGR state (`TerminalState.sgr`) from the text. The tracked cursor is updated by the token writer
for relative moves and `{cha}`, and by `{curpos}`, text, `{f6}` and the save/restore pair. This is
what lets `inputstring` place input correctly after a prompt that was drawn with cursor moves
(see `io_inputstring.md`, Input origin).

`{/all}` resets the SGR state (`ESC[0m`) and clears the tracked colour. Code that paints
temporarily and must leave the caller's colour alone should restore with `{decrc}` (or
`{restorecursor}`) and not follow it with `{/all}`; the bottom bar's paint was changed for this.

## Known defects

- `{settitle:...}` is documented in earlier versions of this spec. It is not
  implemented; the text is written as-is. `terminal.title()` is the working call.
- Fixed (`186bb4c`): `{decsc}` no longer queries the terminal, so a save no longer waits for
  a reply on a terminal that does not answer. It emits `ESC 7` (see above).

The earlier debug-print and dead-code items were fixed in the module and are no longer
open; they are removed from this list.
