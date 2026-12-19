# ed keybindings and editing behavior

## Block commands

- [x] Ctrl-K B marks the beginning of a block.
- [x] Ctrl-K K marks the end of a block.
- [x] Ctrl-K C copies the marked block to the cursor position.
- [x] Ctrl-K M moves the marked block to the cursor position.
- [x] Ctrl-K B can reposition the block start while retaining the end marker;
  Ctrl-K K sets/repositions the end marker. Coincident endpoints clear the
  block and show a timed bottom-bar confirmation.
- [x] Define and test reversed endpoints, cursor-at-boundary behavior, and
  read-only lines for block operations.

## File and search commands

- [x] Ctrl-K X saves and exits, with an unsaved-changes decision when needed.
- [x] Ctrl-K S saves, prompting for a filename when the buffer has no path.
- [x] Ctrl-K E prompts for a file to edit/open.
- [x] Ctrl-K F starts find and offers ignore-case (I), replace (R), backwards
  (B), and current-block scope (K) options.
- [x] The replace flow prompts for replacement text, then offers replace-all
  or individual-match mode. Individual mode asks replace/skip (Y/N) per match.
- [x] Ctrl-C during individual replacement stops only the replacement loop;
  already-applied replacements remain and the editor stays open.
- [x] Ctrl-K L goes to a line number; a number past EOF lands on the last line.
- [x] Define cancellation behavior for filename, search, replacement, and
  confirmation prompts.

## Cursor and basic editing

- [x] Ctrl-A and Ctrl-E move to the beginning and end of the current line.
- [x] Cursor movement across hard line boundaries never edits or merges text.
- [x] Backspace/Delete behavior at line boundaries is explicit and tested;
  navigation must remain separate from joining lines.
- [x] Add an insert/overwrite mode toggle and display its state. Insert is a
  candidate toggle key; confirm its binding before implementation.
- [x] Add undo and redo for text edits, block operations, and replacements.
  Choose bindings that do not conflict with Ctrl-Y, already used for yank in
  the IO input layer.
- [x] Confirm the editor leaves a usable cursor position after edits at the
  start/end of a line, empty buffers, and EOF.

## Windows and generic key dispatch

- [x] Keep a list of editor windows so more than one file can be open at once.
- [x] Ctrl-K N selects the next window; Ctrl-K P selects the previous window.
- [x] Ctrl-K O splits the current window horizontally into stacked top/bottom
  panes and focuses the new pane, which starts with an empty buffer.
- [x] Ctrl-K W closes the active pane after save/discard/cancel protection;
  closing the last pane exits the editor.
- [x] Ctrl-K E opens another file in the active pane.
- [x] Refuse to load files larger than 1 MiB, with an explicit user-visible
  message (exactly 1 MiB remains allowed).
- [x] Implement key sequences through an editor-local, data-driven dispatcher:
  register sequences and callbacks in a table rather than adding a hard-coded
  branch for each Ctrl-K command.
- [x] Treat Ctrl-K as a prefix in the editor layer, read the next key with the
  existing `io.getch(timeout=...)` API, and normalize the raw Ctrl-K character
  there. Do not change `bbsengine6.io` unless a shared named key token proves
  necessary for other callers.
- [x] Make prefix timeout, unknown sequence, cancellation, registration, and
  cleanup behavior explicit and testable; unknown sequences must not insert
  control characters into the buffer.
- [x] Protect modified buffers when opening another file, changing/closing a
  window, or exiting; offer save, discard, and cancel without losing work.

## Verification

- [x] Add automated tests for command registration/cleanup, prefix timeout,
  unknown sequences, Ctrl-C replacement cancellation, and command callbacks.
- [x] Test block operations, multi-window navigation, dirty-buffer prompts,
  and line-number navigation at empty-file and EOF boundaries.

## Redraw and teardown regression

- [x] Use the supported `{cls}` runtime variable, not `{clear}`, when redrawing
  or leaving editor screens.
- [x] Draw rows without relying on implicit `echo()` endings or wrapping; use
  `end=""`, `wordwrap=False`, and explicit cursor positions.
- [x] Distinguish standalone CLI teardown from embedded module teardown: CLI
  exit shuts down the whole bottom bar; embedded exit removes/restores only the
  editor-owned bar state and leaves host-owned margins/fragments intact.
- [x] Add PTY coverage for visible typing on both sides of Enter and for each
  teardown path.

## Raw / Markdown render toggle

- [x] F3 cycles the visual session through literal Raw source, read-only Markdown
  Preview, and read-only Echo Preview without changing source or undo history.
- [x] Raw mode bypasses BBS brace-command and emoji interpretation so source is
  shown literally.
- [x] Reject content mutations in both preview modes while allowing navigation,
  window management, save/exit, and the F3 cycle.
- [x] Show the available F3 action and preview position in the bottom bar.
- [x] Parse complete Markdown documents using the terminal renderer shared with
  `io.echo(markdown=True)` and preserve the source on preview/toggle/save.
- [x] Echo Preview interprets style-only commands and leaves cursor/screen
  commands visible and inert.
- [x] Echo Preview expands runtime variables recursively under the same safe
  command policy.
