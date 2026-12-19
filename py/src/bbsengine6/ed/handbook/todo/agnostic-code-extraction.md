# candidates for shared bbsengine6 utilities

This is an investigation list, not a request to refactor immediately. Keep editor
behavior stable and promote a helper only when another caller needs the same
contract or the helper clearly belongs in the shared IO layer.

## Candidate extractions

- [ ] **Terminal cell text helpers** — evaluate moving `_char_width`,
  `_display_width`, `_expand_tabs`, and `_slice_cells` from
  `ed/visual/render.py` to a shared module such as `bbsengine6.io.terminal_text`.
  Preserve tab stops, combining-mark widths, wide/full-width characters,
  offsets through wide glyphs, and clipping/padding behavior. Add shared tests
  before migrating editor callers.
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
- `bbsengine6.util.inputfilename()` owns filename completion and path expansion;
  editor modes should call it rather than reimplementing filename input.
- `bbsengine6.bottombar` owns the shared fragment registry and screen lifecycle;
  embedded editors must continue to restore only their own bar scope.

## Keep editor-specific

Do not move `BufferLine`/`EditorBuffer`, file size/newline policy, dirty-buffer
prompts, undo history, block/search operations, or pane/session behavior into
generic IO utilities without a separate use case. Those APIs encode editor
semantics rather than terminal primitives.
