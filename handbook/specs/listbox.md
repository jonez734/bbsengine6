# bbsengine6.listbox — scrollable list widget

> **Status:** canonical. The widget lives at
> `py/src/bbsengine6/listbox.py`. `handbook/listbox.md` is the
> older user-facing reference (with `Op` instead of
> `ListboxResult`, `keyhandler` instead of `custom_keys`); this
> spec is the single source of truth for the live API.

`bbsengine6.listbox` is a paginated, curses-style TUI listbox with
keyboard navigation, item highlighting, idle callbacks, and
per-item key handlers. It is the building block for every
interactive BBS prompt (member pickers, blurb lists, channel
browser, etc.).

## Contents

- [Classes](#classes)
- [Constructor](#constructor)
- [Public API](#public-api)
- [Configuration](#configuration)
- [Key handlers](#key-handlers)
- [Item colors](#item-colors)
- [Width and height math](#width-and-height-math)
- [`run()` lifecycle](#run-lifecycle)
- [`onkey()` semantics](#onkey-semantics)
- [Multi-column](#multi-column)

## Classes

| Class         | Purpose                                                                                              |
|---------------|------------------------------------------------------------------------------------------------------|
| `ListboxItem` | Single row in the list. Carries `content`, `pk`, `data`, `disabled`, optional `onkey` callback       |
| `ListboxResult` | `NamedTuple(status, item=None, data=None)`. `status` is one of `"selected"`, `"cancelled"`, `"noitems"`, `"redraw"`, `"custom"` |
| `Listbox`     | Main widget. Holds `items`, `currentitem`, `currentindex`, `curpage`, `pos`, the `key_handlers` dict, and the `prompt` string |
| `ListboxCursor` | Helper class (see `py/src/bbsengine6/listboxcursor.py`) for cursor positioning math               |

## Constructor

```python
Listbox(
    args: Any,
    title: str = "",
    itemsperpage: int = 20,
    itemheight: int = 1,
    items: Optional[List[ListboxItem]] = None,
    idle: Optional[Callable[[], Optional[ListboxResult] | bool]] = None,
    custom_keys: Optional[Dict[str, Callable[[], Optional[ListboxResult]]]] = None,
    drawborder: bool = True,
    drawshadow: bool = False,
    shadow_offset: tuple[int, int] = (-1, 1),
    columns: int | Literal["auto"] = 1,
    outerpadding: int = 1,
    innerpadding: int = 1,
    **kwargs,
) -> None
```

`args` is the application's `argparse.Namespace` (used for `args.debug`
gates). The standard handlers are populated first; `custom_keys`
are merged in via `key_handlers.update(custom_keys)`, so callers
can override standard keys (`"KEY_UP"`, `"KEY_DOWN"`, …) by
passing the same key name.

## Public API

| Member                       | Type                                                              | Notes                                                        |
|------------------------------|-------------------------------------------------------------------|--------------------------------------------------------------|
| `items`                      | `List[ListboxItem]`                                               | Full list passed in `__init__`                               |
| `currentitem`                | property → `Optional[ListboxItem]`                                | Currently selected item                                      |
| `currentindex`               | property → `int`                                                  | Zero-based index into the current page's column-major item sequence |
| `curpage`                    | property → `int`                                                  | Current page (0-based)                                       |
| `pos`                        | `int`                                                             | Zero-based item position in the complete item list            |
| `prompt`                     | `str`                                                             | Set inside `run(prompt)`                                     |
| `key_handlers`               | `Dict[str, Callable[[], bool | Optional[ListboxResult]]]`         | Effective key → handler mapping                              |
| `fetchitems() -> List[ListboxItem]` | method                                                   | Returns items for the current page; override in subclass     |
| `_highlight_item(idx)`       | method                                                            | Repaints item at `idx` as highlighted                         |
| `onkey(ch) -> Optional[ListboxResult] | bool` | method                                              | Dispatch a keypress                                           |
| `run(prompt) -> ListboxResult` | method                                                         | Drive the widget loop                                         |

## Configuration

| Field                       | Type          | Default | Description                                                       |
|-----------------------------|---------------|---------|-------------------------------------------------------------------|
| `itemsperpage`              | `int`         | 20      | Number of rows per column; page capacity is `itemsperpage × columns` |
| `itemheight`                | `int`         | 1       | Uniform height of each item in rows                               |
| `drawborder`                | `bool`        | `True`  | Draw the normal listbox frame                                     |
| `drawshadow`                | `bool`        | `False` | Draw the offset shadow independently of the frame                  |
| `shadow_offset`             | `tuple[int,int]` | `(-1,1)` | One-cell `(x,y)` shadow direction; components are -1, 0, or 1 |
| `columns`                   | `int | "auto"` | 1       | Number of side-by-side columns, or choose a fitting count from terminal width |
| `outerpadding`               | `int`         | 1       | Symmetric padding width when `listbox.outercolor` is set; 0 disables it |
| `innerpadding`               | `int`         | 1       | Spaces between frame rails and item content, or the outer edge and items when borderless |
| `GETCH_TIMEOUT`             | `float`       | 0.25    | Key input timeout in seconds                                      |
| `BOTTOM_BORDER_HEIGHT`      | `int`         | 1       | Height of the bottom border line                                  |
| `CONTENT_PADDING`           | `int`         | 4       | Horizontal padding for item content (borders + spacing)           |
| `BORDER_WIDTH_LEFT`         | `int`         | 3       | Left border width                                                 |
| `BORDER_WIDTH_RIGHT`        | `int`         | 3       | Right border width                                                |
| `BORDER_CORNER_WIDTH`       | `int`         | 2       | Width reduction for border lines (space + vline each side)        |
| `title`                     | `str`         | `""`    | Title displayed at top of widget                                  |
| `idle`                      | callable      | `None`  | Called on idle keypress; see [onkey() semantics](#onkey-semantics) |
| `custom_keys`               | `Dict[str, Callable[[], Optional[ListboxResult]]]` | `None` | Merged into `key_handlers` after the standard handlers |

`drawborder` and `drawshadow` are independent. A shadow may be drawn even when the frame is hidden. Its color comes from
the `shadowcolor` echo variable (default `#000000`). With the default `shadow_offset=(-1, 1)`, the shadow begins one cell
left and one row below the complete frame. The top-left cell is left unshadowed; the bottom shadow spans the frame width,
so its right edge is one cell short of the frame's right edge. When a shadow adds rows, `itemsperpage` is reduced as needed
to leave room for the shadow and prompt. The built-in row renderer honors these flags; a custom
`ListboxItem.display` callback owns its own row decoration.

When a border is enabled, all four edges and corners remain visible whether or not a shadow is enabled. `shadow_offset`
changes only the shadow's position; it does not hide any frame edge. Borderless mode remains borderless.

## Echovars

Listbox colors come from the interaction's `io.echo._skin` defaults. `Listbox.init()` is retained as a compatibility hook
and does not reset a caller's theme overrides.

| Echovar | Default | Use |
|---------|---------|-----|
| `listbox.boxcolor` | `{darkgreen}` | Frame characters |
| `listbox.titlecolor` | `{inverse}` | Title text |
| `listbox.item.normal` | `{white}` | Normal item cells |
| `listbox.item.highlighted` | `{listbox.item.normal}{inverse}` | Selected item cells |
| `listbox.item.disabled` | `{darkgray}` | Disabled item cells |
| `listbox.outercolor` | `""` | Solid-block outer padding around the widget and shadow |
| `listbox.outsidecolor` | `""` | Optional color for spaces outside the frame and shadow |
| `listbox.insidecolor` | `""` | Optional color for non-item spaces inside the frame |
| `listbox.bgcolor` | `""` | Legacy fallback when `listbox.insidecolor` is empty |
| `shadowcolor` | `#000000` | Drop-shadow spaces filled with a background color |

`outsidecolor` leaves the border and shadow colors untouched. `insidecolor` colors blank rows, title gaps, column gutters, and
other interior spaces, but does not affect item cells or their padding. An empty `outsidecolor` or `insidecolor` disables
that background. `listbox.insidecolor` takes precedence over the legacy `listbox.bgcolor` value. A nonempty `outercolor`
adds `outerpadding` cells on all sides of the complete widget footprint, including any shadow; it is the outermost color
layer. The padding is clamped to the available terminal width, and its top/bottom rows are included in visible-row sizing.
`outercolor` is applied to `{solidblock}` glyphs. `shadowcolor` fills spaces: RGB values are emitted as foreground plus
`{inverse}`, and a foreground echo color token is followed by `{inverse}`, making the chosen color the visible background.
The offset gaps immediately surrounding a shadow use `outercolor`, not `outsidecolor`. For the default left/bottom shadow,
the one-cell lower-right offset gap is followed by the configured outer padding.
Set `listbox.outercolor` before constructing the widget to enable the outer layer; set `outerpadding=0` to disable it.
Without a shadow, the outer layer directly abuts the frame; with a shadow, it encloses the shadow footprint.

`itemsperpage` is the number of item rows in each column. The default `columns=1` preserves the original layout. Multi-column
pages are filled column-major (the first `itemsperpage` items fill column one, then column two). Column widths are computed
from the available content width, with a one-cell gap between columns. An integer column count is clamped to the number that
can fit. `columns="auto"` estimates the widest item using rendered terminal-cell lengths, fits as many such columns as the
content width allows, and caps the count to the columns needed for the current items and row count. Multi-column mode uses
the built-in item renderer; items with a custom `ListboxItem.display` callback raise `TypeError` because callbacks own
their row layout. `ListboxCursor` resolves `columns="auto"` to one column because it has no items available to measure at
construction time.

`note: listbox_next` is a UI widget component, not a bbsengine6
module. It is exempt from the standard lifecycle functions
(`detect`, `draw`, `init`, `buildargs`, `access`, `main`).

## Key handlers

| Key              | Method               | Action                                                                 |
|------------------|----------------------|------------------------------------------------------------------------|
| `KEY_ESC`        | `_handle_key_esc`    | Returns `ListboxResult("cancelled")`                                  |
| `X` / `x`        | `_handle_key_esc`    | Reserved cancel shortcut; same result as Escape                        |
| `KEY_ENTER`      | `_handle_key_enter`  | Returns `ListboxResult("selected", currentitem)`; `False` if disabled  |
| `KEY_UP`         | `_handle_key_up`     | Previous enabled item (skip disabled; multi-column order is column-major) |
| `KEY_DOWN`       | `_handle_key_down`   | Next enabled item (skip disabled; move to next page at page end)       |
| `KEY_PAGEUP`     | `_handle_key_pageup` | Previous page                                                          |
| `KEY_PAGEDOWN`   | `_handle_key_pagedown` | Next page                                                           |
| `KEY_HOME`       | `_handle_key_home`   | First enabled item on the current column (page in one-column mode)     |
| `KEY_END`        | `_handle_key_end`    | Last enabled item on the current column (page in one-column mode)      |
| `KEY_LEFT` / `KEY_RIGHT` | `_handle_key_left` / `_handle_key_right` | Neighboring column, preserving row when possible (registered only when `columns > 1`) |

Disabled items remain in the rendered page using the disabled item style; navigation skips them without removing their
rows. When `KEY_DOWN` skips one or more disabled rows, the cursor paint advances by the skipped row count (multiplied by
`itemheight`) before highlighting the next enabled item.

`custom_keys` entries are merged on top of the standard handlers,
so a caller can override `"KEY_UP"` / `"KEY_DOWN"` by passing the
same key in `custom_keys`. `X` and `x` remain reserved for cancellation and
cannot be overridden; callers can map cancellation to a default action.

## Item colors

The renderer reads per-item colors from echo runtime variables:

| State | Echovar |
|-------|---------|
| Disabled | `listbox.item.disabled` |
| Highlighted | `listbox.item.highlighted` |
| Normal | `listbox.item.normal` |

These are supplied by `io.echo._skin` and can be overridden with `io.setvar()` before drawing the widget. The listbox's
`init()` compatibility hook does not reset those overrides.

## Width and height math

With a border, each item row has `innerpadding` spaces between each vertical
rail and the item cell. The frame width is
`contentwidth + 2 * innerpadding + 2`; the horizontal rule contains
`contentwidth + 2 * innerpadding` cells between its corners. Setting
`innerpadding=0` places item content directly against the rails. When
`drawborder=False`, the same padding remains as leading/trailing space between
the display edge (or outer area) and item content. With no shadow or outer
padding, borderless content width is `terminalwidth - 2 * innerpadding`.

Border layout:

- **Title box** (when `title` is set): top border, centered title row, and
  middle separator.
- **Middle border** (between title box and content when title is
  set): `_display_middle_border()` — `"{rtee}{hline}{ltee}"`.
- **Top border** (when no title): `_display_top_border()` —
  `"{ulcorner}{hline}{urcorner}"`.
- **Content area**: `itemsperpage` rows per column, each item rendered with
  `itemheight` terminal rows. In multi-column mode each visual row contains
  one item cell per column. Unused cells and rows are padded with blanks.
- **Bottom border**: `_display_bottom_border()` — `"{llcorner}{hline}{lrcorner}"`.

Content height (excluding borders) = `itemsperpage × itemheight`.

## `run()` lifecycle

```python
def run(self, prompt: str) -> ListboxResult:
    if not self.items:
        return ListboxResult("noitems")
    self.prompt = prompt
    self._display()
    io.echo(f"{{savecursor}} {promptcolor}{prompt}{{cha}}", end="", flush=True)
    while True:
        result = self.onkey(io.getch(GETCH_TIMEOUT))
        if isinstance(result, ListboxResult):
            if result.status == "redraw":
                # full redraw (title + content + borders + prompt)
                ...
                continue
            return result
        if result is True:
            io.echo("{restorecursor}", end="", flush=True)
        elif result is False:
            io.echo("{BEL}", end="", flush=True)
```

`ListboxResult("redraw")` is a request from a key handler for a
complete refresh (title box, content, borders, prompt). The current
item selection is preserved across a redraw.

## `onkey()` semantics

`onkey(ch) -> Optional[ListboxResult] | bool`

- `True` — key was handled; loop continues.
- `False` — key was not handled; caller rings the bell.
- `ListboxResult` — selection made or cancelled; loop exits.
- `None` — only returned when `ch is None` and no `idle` callback
  is set; loop continues.

If `ch is None` and `idle` is callable:

- `idle()` returns `ListboxResult` → returned as the loop result.
- `idle()` returns `False` → `onkey` returns `False` (bell rings).
- otherwise → `onkey` returns `True` (continue).

For non-standard keys, `onkey` delegates to
`currentitem.onkey(currentitem, key)`. The callback returns `True`
(key handled) or `False` (key not handled → bell). Common uses:
`'e'` for edit, `'d'` for delete, `'r'` for refresh.

## Multi-column

Set `columns` to a positive integer or `"auto"` to render side-by-side columns.
An integer count is clamped when the terminal is too narrow; `"auto"` picks a
count from terminal width and the widest rendered item. Each page
contains `itemsperpage × columns` items, so `itemsperpage` continues to mean
rows rather than total item count. The current selection and `pos` remain
zero-based and refer to the column-major sequence of items on the page / in
the complete item list.

- `KEY_UP` / `KEY_DOWN` follow column-major item order, skipping disabled
  items. Moving down from a column's last row reaches the next column's first
  item; moving past the final page advances to the next page.
- `KEY_LEFT` / `KEY_RIGHT` move to the adjacent column and wrap across the
  outer columns. They preserve the row when possible, choosing the nearest
  enabled row in a partial or disabled target column.
- `KEY_HOME` / `KEY_END` select the first / last enabled item in the active
  column.
- `KEY_PAGEUP` / `KEY_PAGEDOWN` move between pages, selecting the first / last
  enabled item on the destination page.
- Border and drop-shadow rendering remain independent of the number of
  columns.

`ListboxCursor` supports explicit integer column counts and fetches
`itemsperpage × columns` records per page. Its `columns="auto"` resolves to one
column because a lazy cursor has no items available yet to measure.

The standalone visual and interaction example is
`py/src/demo_listbox_appearance.py`; its `.spec` documents the run flow.
