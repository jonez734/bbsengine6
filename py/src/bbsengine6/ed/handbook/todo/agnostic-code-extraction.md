# candidates for shared bbsengine6 utilities

This list tracks possible shared utilities. Keep editor behavior stable and
promote a helper only when another caller needs the same contract or the helper
clearly belongs in the shared IO layer.

## Candidate extractions

- [x] **Terminal cell text helpers** — `bbsengine6.io.terminal` owns
  `char_width`, `display_width`, `expand_tabs`, and `slice_cells`. The editor
  renderer, buffer wrapping, and Markdown renderer share the helpers. Tests pin
  tab stops, combining marks, wide/full-width characters, offsets through wide
  glyphs, and clipping/padding behavior.
- [ ] **Multi-key sequence dispatch** — consider extracting key-name
  normalization, sequence registration, prefix tracking/timeouts, and unknown
  sequence handling from `ed/common/commands.py` to `bbsengine6.io` if another
  terminal app needs chords. Keep editor callbacks, `EditorState`, buffer
  snapshots, undo/redo, and command-specific preview restrictions in `ed`.
- [ ] **Bottom-bar text prompts** — consider a reusable IO helper for the shared
  parts of `_prompt_text()` and `_prompt_filename()`: save/restore the bar scope,
  place the input cursor after the label, cap input to the remaining bar width,
  and restore state on cancel/error. Keep filename expansion, validation, and
  editor-specific prompt wording in their owning layers.

## Existing shared facilities

- `bbsengine6.io.markdown` owns Markdown-to-terminal rendering; `ed` consumes it
  for Markdown Preview.
- `bbsengine6.io.terminal` owns display-cell measurement, tab expansion,
  and cell slicing for terminal renderers.
- `bbsengine6.util.inputfilename()` owns filename completion and path expansion;
  editor modes should call it rather than reimplementing filename input.
- `bbsengine6.bottombar` owns the shared fragment registry and screen lifecycle;
  embedded editors must continue to restore only their own bar scope.

## Keep editor-specific

Do not move `BufferLine`/`EditorBuffer`, file size/newline policy, dirty-buffer
prompts, undo history, block/search operations, or pane/session behavior into
generic IO utilities without a separate use case. Those APIs encode editor
semantics rather than terminal primitives.
