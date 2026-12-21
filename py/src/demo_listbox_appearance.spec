# demo_listbox_appearance Specification

## Overview

`demo_listbox_appearance` is a standalone terminal demo of listbox framing and
the multi-column listbox layout. It uses only in-memory items and needs no
database.

## Usage

```bash
python demo_listbox_appearance.py
```

## Demonstrations

The first four listboxes show every border/drop-shadow combination:

| Border | Drop shadow | Example |
|--------|-------------|---------|
| Yes | Yes | Border + shadow |
| Yes | No | Border, no shadow |
| No | Yes | No border + shadow |
| No | No | No border, no shadow |

For visual testing, the demo sets `listbox.outercolor` to `{green}` and the
drop-shadow color to `{darkgreen}` before constructing its listboxes.

The next listbox uses `itemheight=2`. Each of its four NATO entries has a
label and a second descriptive row, demonstrating that selection and drawing
advance by the full two-row item height.

The final listbox shows the 26 NATO phonetic-alphabet code words. It probes
`columns="auto"` using the current terminal width, then balances the row count
across the columns that fit. Wider terminals use more columns; narrow terminals
use fewer and may need more than one page when terminal height is limited.
Items are laid out column-major: Down moves through a column, then to the top
of the next; Left/Right moves between columns while retaining the row when
possible.

## Keys

- Up/Down: move through enabled items in column-major order.
- Left/Right: move to the neighboring column, wrapping at the edge.
- Home/End: first/last enabled item in the current column.
- Page Up/Page Down: change page.
- Enter: select the highlighted item.
- Escape: cancel the current listbox and continue the demo.

## Command-line arguments

| Argument | Description |
|----------|-------------|
| `--debug` | Enable debug output |
