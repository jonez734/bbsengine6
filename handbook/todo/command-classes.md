# Command classes and a generic output filter

Status: built (`py/src/bbsengine6/io/filter.py`, `py/tests/test_command_classes.py`).

## Goal

Every io command belongs to a class (COLOUR, ATTR, CURSOR, SCREEN, LAYOUT, RUNTIME, ACS, EMOJI). A generic filter
removes the classes a caller names and keeps everything else. It is the basis for plain-text fallbacks (search,
debugging) and for any client that cannot render terminal codes.

## Decisions

- Command table entries carry a class. `_command_handlers` keeps its name-to-pattern shape, and a separate
  `COMMAND_CLASS` map names each command's class. Dispatch (`_compiled_command_handlers`) is unchanged.
- Attributes (`ANSI_ATTRS`, the `Attr` records) are class ATTR. `attr` (the generic form) is ATTR.
- `{/all}`, `{reset}`, `{/fgcolor}`, `{/bgcolor}` are COLOUR, so classes stay whole.
- `{f6}` is LAYOUT. `strip` removes by class for both forms of a command: the `COMMAND` token and the `F6` token kind.
  The fallback never lists LAYOUT, so `{f6}` survives and wrapping is unaffected.
- **Unknown commands have no class and are kept.** An unrecognised command is never silently dropped.
- Whitespace, words and unknown runs are never removed. Whitespace around a removed command is kept as written.
- `strip` works on tokens from the existing tokenizer, not on regexes.

## Classes

| Class | Commands |
|-------|----------|
| COLOUR | named colours, `rgb`, `slashfgcolor`, `slashbgcolor`, `slashall`, `reset` |
| ATTR | `bold`, `italic`, `underline`, `strike`, `code`, `inverse`, `rvon`, `attr` |
| CURSOR | `cuu`, `cud`, `cuf`, `cub`, `curpos`, `cha`, `decsc`, `decrc` |
| SCREEN | `ed`, `elo`, `decstbm`, `decdhl`, `bel` |
| LAYOUT | `f6`, `indent`, `literalopen`, `literalclose` |
| RUNTIME | `var` |
| ACS | `acs`, `ACS_ON`, `ACS_OFF` tokens |
| EMOJI | `EMOJI` tokens (`:name:`) |

## Build notes

- `Token` gains `span`, the `(start, end)` of the source text the token came from. `tokenize` stamps it on every token,
  through `_with_span`. The field defaults to None, so existing callers and the 19 `Token(...)` construction sites are
  unaffected.
- `strip` builds its output from source spans, not by joining token text. A run of whitespace is one `WHITESPACE`
  token with `value` set to the character and `repeat` set to the run length (`a   b` gives `value=" "`, `repeat=3`,
  and a span covering all three spaces). Joining the token `text` does not reproduce the run: `_handle_whitespace`
  emits one token per run, and its `text` is one character, so joining token text returns one space. Spans carry the
  true length, so `strip` copies the source exactly.
- Attribute tokens are `ATTR` and colour-reset tokens are `COLOR`; `strip` classes them directly. Named colours arrive
  as `COMMAND` tokens and are classed by name.
- `ACS_CHAR` is ACS.
- **Terminal state leaks into tokenize.** `tokenize("{acs:hline}")` leaves `_terminal_state.acs` set, and the next
  whitespace run emits an extra `ACS_OFF` token with no source text. `strip` skips these state-only tokens, so the
  output equals the source. The tokenizer itself is unchanged, because its ACS tracking is correct for real output.
  The leak is recorded here as a known hazard for any caller that tokenizes for analysis rather than output.

## API

- `io/filter.py`: `command_class(name) -> str | None`, `strip(text, classes) -> str`.
- `strip(text, classes)` tokenizes `text`, drops tokens whose class is in `classes`, and returns the rest as text.
- `PLAIN_TEXT_CLASSES = frozenset({COLOUR, ATTR, CURSOR, SCREEN, ACS})` is the default for plain-text fallbacks.

## Steps

1. Tests (`py/tests/test_command_classes.py`): each class is removed when listed; each class is kept when not listed;
   an unknown command is kept; `{f6}` survives the fallback and is removed only when LAYOUT is listed; both `{f6}`
   token forms are removed under LAYOUT; whitespace around a removed command is kept (`a {red} b` becomes `a  b`);
   `{bold}` is ATTR; `{/all}` is COLOUR.
2. `io/filter.py` and the class table in `echo.py`.
3. Run the bbsengine6 io tests; no regressions against the baseline.
4. Commit: the span support in `tokenize`, the filter, then the tests.
