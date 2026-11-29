# getch(): one rule for the help key (open, not started)

## Today

- `io.getch` is `getch_str` (`py/src/bbsengine6/io/getch.py`). It returns `KEY_F1` for `ESC O P`, via `resolve_escape_sequence` and `KEY_MAP` (`io/keymap.py`). It does not return `KEY_HELP`.
- `KEY_HELP` appears on the event path only: `EVENT_KEY_ALIASES` maps `KEY_F1` to `KEY_HELP` for fired key events.
- `io/input.py` has its own `getch` with a separate map (`"OP": "KEY_HELP"`). Nothing outside `input.py` imports it.
- Callers handle help differently:
  - `inputchoice.py:62` accepts `KEY_HELP` or `KEY_F1`.
  - `inputstring.py:1564-1578` binds `KEY_F1` to `help_handler` per call.
  - `input.py:306` accepts `KEY_HELP` or `?`.
  - The new pager (`io/pager.py`) accepts `?`, `KEY_F1` and `KEY_HELP`, until this todo is done.

## Plan

1. Decide the single name `getch` returns for F1 (`KEY_HELP` is the existing alias, so prefer it), and for `?` (returned as `?` today).
2. Make `getch_str` return that name for `ESC O P`, with a test pinning it.
3. Update `inputchoice`, `inputstring`, and `input.py` to match the one name. Keep accepting `KEY_F1` for one release.
4. Run the bbsengine6 suite against the HEAD failure set (exact diff).
5. Commit. Then remove the duplicate map entry in `input.py`.

## Open

- [ ] Decide between returning `KEY_HELP` and keeping `KEY_F1` as the raw name with `KEY_HELP` as the event alias.
- [ ] Check `ed/common/keys.py:104`, which binds `KEY_F1` directly.
