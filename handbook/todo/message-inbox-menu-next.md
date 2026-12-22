# Message inbox `menu_next` migration

Use the same typed, line-mode menu pattern as Lettered Olive. Inbox commands
remain strings such as `read 12` and `send bob hello`; the save confirmation
remains the short S/D/C prompt with Cancel as its default.

## Checklist

- [x] Confirm line mode with full command strings, following Lettered Olive.
- [x] Keep Save/Discard/Cancel as S/D/C `inputchoice`.
- [x] Define string `MenuOption`s for inbox commands and dispatch `Choice.key`
  plus parsed words to the existing staging logic.
- [x] Route F1/`KEY_HELP`, typed `help`, and `?` to the same help display.
- [x] Add regression tests for string commands, arguments, help paths, and the
  unchanged save prompt.
- [x] Initialize the bottombar only when the inbox owns it, and restore it on
  exit without shutting down a host-owned bottombar.
- [x] Run focused inbox and `menu_next` tests.
