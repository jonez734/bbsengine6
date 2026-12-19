# IO code deduplication review

This checklist records the read-only review and the implementation plan. Share
repeated mechanics only; keep behavior distinct where timeout, parsing, or
state-ownership contracts differ.

## Implementation checklist

- [x] **Centralize terminal-reply recognition.** Keep DA1/DA2 and XTGETTCAP
  grammars in one module, including the nameless `DCS 0 + r ST` negative
  response. Use that source from `common.py` and `getch.py`; retain the
  incremental DCS prefix recognizer needed while bytes arrive in pieces.
- [x] **Share terminal-query lifecycle mechanics.** Factor stream draining,
  raw-mode ownership, and guaranteed tty restoration used by DSR, generic
  terminal queries, and mouse-mode queries. Preserve each caller's distinct
  parser, timeout/settle policy, quiet interval, and leftover-input policy.
- [x] **Share inputstring editing calculations.** Deduplicate delete behavior
  and page cursor/scroll movement while preserving the legacy unconditional
  delete beep, per-call `beep_on_error`, and configurable `pagesize`.
- [x] **Remove dead query code.** `_read_terminal_response()` has no live
  callers; its only other reference is commented-out legacy code. Remove it
  rather than adapting the old fixed-read behavior to the live query APIs.
- [x] **Factor common PTY test lifecycle.** Share PTY creation, interaction
  stream swapping, and guaranteed cleanup. Keep per-suite feed timing, output
  capture, and fake-terminal behavior local to tests that need them.
- [x] **Terminal cell text is already shared.** `terminal.py` owns the display
  width, tab expansion, and cell slicing used by editor, buffer, and Markdown
  renderers; do not create another width module.

## Keep separate

- [x] `getch_str` and `getch_utf8` remain different reader strategies; only
  common sequence recognition should be shared.
- [x] Prompt-owned raw sessions and per-read tty restoration have different
  ownership/nesting contracts; share their low-level restore mechanics, not
  their lifetimes.
- [x] RGB input validation and XTGETTCAP hex decoding have different data
  contracts and should remain separate.
- [x] Generic `inputstring` filters, integer parsing, and date parsing have
  different accepted-value and return contracts.

## Adjacent candidates outside `io/`

The legacy date implementations in `bbsengine6/input.py` and
`bbsengine6/getdate.py`, and path expansion in `bbsengine6/util.py`, also have
overlap. They are outside this `io/` dedup pass and should be reviewed
separately before consolidation.
