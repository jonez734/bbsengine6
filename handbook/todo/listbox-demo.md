# Listbox appearance and multi-column demo

## Plan

- [x] Add an optional multi-column mode to `bbsengine6.listbox.Listbox`, preserving the current one-column default and defining `itemsperpage` as visible rows per column.
- [x] Support `columns="auto"` to choose the number of columns from terminal content width and the rendered item widths.
- [x] Render columns within the available terminal width, keeping item highlighting, borders, and shadows aligned.
- [x] Add multi-column navigation: up/down through column-major items, left/right between columns while preserving the row when possible, and home/end within the active column; retain paging and disabled-item behavior.
- [x] Add regression tests for column layout, selection/navigation, page boundaries, partial final columns, and disabled entries.
- [x] Add a standalone demo with all four border/shadow combinations and an automatically sized NATO phonetic alphabet listbox.
- [x] Document the demo and the multi-column API and key behavior.
- [x] Run focused listbox tests, the relevant broader unit tests, and lint on changed Python files.

## Outer padding

- [x] Add a nonnegative `outerpadding` constructor option, defaulting to one cell; zero disables it.
- [x] Add `listbox.outercolor` as an empty-default echovar and use it to draw the outermost padding, leaving `outsidecolor`, frame, and shadow as inner layers.
- [x] Surround the whole widget footprint with the padding whether or not a drop shadow is enabled.
- [x] Include horizontal padding in terminal-width/column calculations and vertical padding in visible-row sizing.
- [x] Add geometry tests for colored padding, shadow on/off, borderless widgets, zero/multiple cells, and narrow terminal boundaries.
- [x] Document `listbox.outercolor` and `outerpadding`, then run focused listbox tests, lint, compilation, and whitespace checks.

## Shadow-aligned frame edges

- [x] Keep all four frame edges and corners visible when the border is enabled; let `shadow_offset` move only the shadow.
- [x] Preserve frame edges for title, single-column, and multicolumn layouts.
- [x] Make borderless/no-shadow/no-outer content fill the terminal width.
- [x] Test all offset directions, title/no-title, multicolumn rows, and borderless full-width behavior.
- [x] Update docs and run focused shadow/listbox tests, lint, compilation, and whitespace checks.
