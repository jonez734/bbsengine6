# Smart undo for `ed`

Add Ctrl-_ undo to the default visual editor and make undo history reflect
continuous editing sessions. This plan is for visual mode; legacy line mode is
out of scope. Ctrl-Z remains an undo binding.

## Plan

- [x] Normalize Ctrl-_ (`\x1f`) and bind it to the existing undo operation.
- [x] Group consecutive typed characters into one undo unit. Start a new group
  after a one-second pause, navigation, or another command.
- [x] Reset undo and redo history after a successful save, but keep history if
  saving fails. New edits after saving must undo back to the saved contents,
  without crossing the save boundary.
- [x] Add deterministic regression tests for Ctrl-_; typing groups and their
  boundaries; undo/redo; and successful/failed save boundaries.
- [x] Update editor help and `handbook/specs/ed.md` with the binding and
  grouping/save-boundary behavior.
- [x] Run focused and broader relevant editor tests.
