# screen layout

- [x] Bottom bar, left side: insert/overwrite mode, filename, modified marker,
  and detected syntax/file type (for example Markdown, Python, or Makefile).
- [x] Bottom bar, right side: current row and column.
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
