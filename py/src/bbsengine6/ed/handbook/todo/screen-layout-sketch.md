# screen layout

- [x] Bottom bar, left side: insert/overwrite mode, filename, modified marker,
  and detected syntax/file type (for example Markdown, Python, or Makefile).
- [x] Bottom bar, right side: current row and column.
- [x] For filename/search prompts, put the input cursor on the bottom-bar row
  immediately after the visible label and constrain input to the remaining bar width.
- [x] Show block-start/end feedback in a transient bottom-bar notice that
  expires automatically.
- [x] Keep status fields readable on narrow terminals; truncate long filenames
  without hiding the mode or cursor position.
- [x] When input is needed, temporarily show the prompt in the bottom bar and
  restore the normal bar/fragments after completion, cancellation, or error.
- [x] Keep the cursor visible while navigating/editing by adjusting the
  viewport; recalculate layout and cursor placement after terminal resize.
- [x] Define long-line display behavior (horizontal scrolling or wrapping) and
  account for tabs and Unicode display-cell widths in cursor positioning.
- [x] Render Ctrl-K+O as a horizontal split: stacked top/bottom panes, divider,
  and a clear indication of which pane is active.
- [x] Handle minimum pane heights and narrow/small terminal sizes gracefully.
- [x] Ensure temporary help, prompts, and error messages do not leave stale
  screen contents or bottom-bar fragments behind.
- [x] Clear/redraw with the supported `{cls}` command (erase display + home),
  not the unsupported `{clear}` token.
- [x] Position and draw every screen row explicitly with `end=""` and
  `wordwrap=False`, then restore the editor cursor after bottom-bar rendering.
- [x] On CLI exit, clear the screen/bar and reset the terminal scroll region;
  on embedded exit, restore only editor-owned bar state and do not alter the
  host's scroll margins or unrelated fragments.
