from math import ceil
from typing import Any, Callable, List, NamedTuple, Optional, Union

from . import io  # type: ignore
from .io.echo import rendered_length


class ListboxItem:
    content: str
    pk: Any
    data: Any
    disabled: bool
    hotkey: str
    onkey: Optional[Callable[["ListboxItem", str], bool]] = None
    display: Optional[Callable[["ListboxItem", "Listbox", bool], None]] = None

    def __init__(
        self,
        content: str = "",
        pk: Any = None,
        data: Any = None,
        disabled: bool = False,
        hotkey: str = "",
        onkey: Optional[Callable[["ListboxItem", str], bool]] = None,
        display: Optional[Callable[["ListboxItem", "Listbox", bool], None]] = None,
        **kwargs: Any,
    ) -> None:
        self.content = content
        self.pk = pk
        self.data = data
        self.disabled = disabled
        self.hotkey = hotkey
        self.onkey = onkey
        self.display = display

    def handle_key(self, key: str) -> bool:
        return False


class ListboxResult(NamedTuple):
    status: str
    item: Optional[ListboxItem] = None
    data: Optional[dict] = None


class Listbox:
    GETCH_TIMEOUT = 0.25
    LISTBOX_ONKEY_BUFFER_LEN = 5
    BOTTOM_BORDER_HEIGHT = 1
    CONTENT_PADDING = 4
    BORDER_WIDTH_LEFT = 3
    BORDER_WIDTH_RIGHT = 3
    BORDER_CORNER_WIDTH = 2
    TITLE_BOX_HEIGHT = 2
    MIDDLE_BORDER_HEIGHT = 1
    TOP_BORDER_HEIGHT = 1

    def __init__(
        self,
        args: Any,
        title: str = "",
        itemsperpage: int = 20,
        itemheight: int = 1,
        items: Optional[List[ListboxItem]] = None,
        idle: Optional[Callable[[], None]] = None,
        custom_keys: Optional[dict[str, Callable[[], Optional[ListboxResult]]]] = None,
        hotkeys: Optional[dict[str, Callable[[], Optional[ListboxResult]]]] = None,
        itemclass: Optional[type] = None,
        drawborder: bool = True,
        drawshadow: bool = False,
        shadow_offset: tuple[int, int] = (-1, 1),
        columns: Union[int, str] = 1,
        outerpadding: int = 1,
        innerpadding: int = 1,
        **kwargs: Any,
    ) -> None:
        auto_columns = columns == "auto"
        if not auto_columns and (type(columns) is not int or columns < 1):
            raise ValueError("columns must be a positive integer or 'auto'")
        if type(outerpadding) is not int or outerpadding < 0:
            raise ValueError("outerpadding must be a nonnegative integer")
        if type(innerpadding) is not int or innerpadding < 0:
            raise ValueError("innerpadding must be a nonnegative integer")
        self.args = args
        self.title = title
        self.itemsperpage = itemsperpage
        self.itemheight = itemheight
        self.columns = 1 if auto_columns else columns
        self.auto_columns = auto_columns
        self.drawborder = bool(drawborder)
        self.innerpadding = innerpadding
        self.drawshadow = bool(drawshadow)
        self.shadow_offset = self._validate_shadow_offset(shadow_offset)
        self.items = items if items is not None else []
        self.idle = idle
        self.custom_keys = custom_keys if custom_keys else {}
        self.hotkeys = hotkeys if hotkeys else {}
        self.kwargs = kwargs
        self.itemclass = itemclass

        self._curpage = 0
        self._currentindex = 0
        self._key_buffer: str = ""
        self._hotkey_map: dict[str, ListboxItem] = {}
        self._build_hotkey_map()

        self.terminalwidth = io.terminal.width()  # type: ignore
        regular_base_width = (
            4 + 2 * self.innerpadding
            if self.drawborder
            else 2 + 2 * self.innerpadding
        )
        outer_color_enabled = bool(io.getvar("listbox.outercolor", ""))
        base_width = regular_base_width - int(
            self.drawshadow and self.shadow_offset[0] <= 0
        )
        if not self.drawborder and not self.drawshadow:
            base_width = 2 * self.innerpadding
        if outer_color_enabled and outerpadding > 0 and not self.drawshadow:
            base_width = (
                self.BORDER_CORNER_WIDTH + 2 * self.innerpadding
                if self.drawborder
                else 2 * self.innerpadding
            )
        max_outerpadding = max(0, (self.terminalwidth - base_width - 1) // 2)
        if outer_color_enabled:
            self.outerpadding = min(outerpadding, max_outerpadding)
        else:
            self.outerpadding = 0
        if self.outerpadding == 0 and not self.drawshadow:
            base_width = (
                regular_base_width
                if self.drawborder
                else 2 * self.innerpadding
            )
        self.contentwidth = (
            self.terminalwidth - base_width - 2 * self.outerpadding
        )
        self.contentwidth = max(1, self.contentwidth)
        ##        logentry(
        ##            f"{self.contentwidth=} {self.terminalwidth=} {self.BORDER_WIDTH_LEFT=} {self.BORDER_WIDTH_RIGHT=}",
        ##            level="debug",
        ##        )
        self.totalwidth = self.contentwidth + base_width + 2 * self.outerpadding
        self.hline = f"{{hline:{self.contentwidth + 2 * self.innerpadding}}}"

        if self.drawshadow:
            self.itemsperpage = self._fit_itemsperpage(itemsperpage)

        self._resolve_columns()

        self.numpages = max(1, ceil(len(self.items) / self._page_capacity()))

        self.key_handlers: dict[str, Callable[[], bool | Optional[ListboxResult]]] = {
            "KEY_ESC": self._handle_key_esc,
            "KEY_ENTER": self._handle_key_enter,
            "KEY_UP": self._handle_key_up,
            "KEY_DOWN": self._handle_key_down,
            "KEY_PAGEUP": self._handle_key_pageup,
            "KEY_PAGEDOWN": self._handle_key_pagedown,
            "KEY_HOME": self._handle_key_home,
            "KEY_END": self._handle_key_end,
            "KEY_FF": self._handle_key_ff,
        }
        if self.columns > 1:
            self.key_handlers["KEY_LEFT"] = self._handle_key_left
            self.key_handlers["KEY_RIGHT"] = self._handle_key_right
        if self.custom_keys:
            self.key_handlers.update(self.custom_keys)
        # X/x are reserved cancellation keys, like Escape. A menu that needs an
        # X action can declare it as the default and handle the cancelled result.
        self.key_handlers["X"] = self._handle_key_esc
        self.key_handlers["x"] = self._handle_key_esc

    @staticmethod
    def _validate_shadow_offset(offset: tuple[int, int]) -> tuple[int, int]:
        if not isinstance(offset, (tuple, list)) or len(offset) != 2:
            raise ValueError("shadow_offset must be a two-integer (x, y) tuple")
        if any(type(value) is not int or value not in (-1, 0, 1) for value in offset):
            raise ValueError("shadow_offset components must be -1, 0, or 1")
        if offset == (0, 0):
            raise ValueError("shadow_offset must move the shadow at least one cell")
        return int(offset[0]), int(offset[1])

    def _frame_edges(self) -> tuple[bool, bool, bool, bool]:
        """Return visible (left, right, top, bottom) frame edges."""
        return True, True, True, True

    def _content_starts_at_top(self) -> bool:
        if self.title:
            return False
        if not self.drawborder:
            return True
        return not self._frame_edges()[2]

    def _fit_itemsperpage(self, requested: int) -> int:
        """Reserve terminal rows for the shadow, its border, and the prompt."""
        try:
            terminalheight = io.terminal.height()
        except (AttributeError, OSError, TypeError, ValueError):
            return requested
        if not isinstance(terminalheight, int) or terminalheight <= 0:
            return requested

        if self.drawborder:
            _, _, top_visible, bottom_visible = self._frame_edges()
            header_rows = (2 if self.title else 0) + int(top_visible)
            footer_rows = int(bottom_visible)
        else:
            header_rows = 1 if self.title else 0
            footer_rows = 0
        top_shadow_rows = max(0, -self.shadow_offset[1])
        bottom_shadow_rows = max(0, self.shadow_offset[1])
        outer_padding_rows = 2 * self.outerpadding
        prompt_rows = 1
        available = (
            terminalheight
            - header_rows
            - footer_rows
            - top_shadow_rows
            - bottom_shadow_rows
            - outer_padding_rows
            - prompt_rows
        )
        return min(requested, max(1, available // max(1, self.itemheight)))

    def _shadow_space(self, width: int) -> str:
        if width <= 0:
            return ""
        color = io.getvar("shadowcolor")
        if isinstance(color, str) and (
            color.startswith("{bg") or color.startswith("{rgb:bg,")
        ):
            background = color
        else:
            foreground = (
                color
                if isinstance(color, str) and color.startswith("{")
                else f"{{rgb:fg,{color}}}"
            )
            background = f"{foreground}{{inverse}}"
        return f"{background}{' ' * width}{{/all}}"

    @staticmethod
    def _color_spaces(color: Any, width: int) -> str:
        """Render a run of spaces with an optional echo-markup background."""
        if width <= 0:
            return ""
        if not color:
            return " " * width
        return f"{color}{' ' * width}{{/all}}"

    def _inside_color(self) -> Any:
        """Return the new inside color, falling back to legacy bgcolor."""
        return io.getvar("listbox.insidecolor", "") or io.getvar(
            "listbox.bgcolor", ""
        )

    def _outside_spaces(self, width: int) -> str:
        if width <= 0:
            return ""
        color = io.getvar("listbox.outsidecolor", "")
        if not color:
            return "{/all}" + " " * width
        return self._color_spaces(color, width)

    def _outer_spaces(self) -> str:
        return self._outer_color_spaces(self.outerpadding)

    @staticmethod
    def _outer_color_spaces(width: int) -> str:
        color = io.getvar("listbox.outercolor", "")
        if width <= 0 or not color:
            return " " * max(0, width)
        return f"{color}{'{solidblock}' * width}{{/all}}"

    def _row_prefix(self, *, top_row: bool = False) -> str:
        outer = self._outer_spaces()
        if not self.drawborder and not self.drawshadow and not self.outerpadding:
            return ""
        if self.outerpadding and not self.drawshadow:
            return outer
        if self.drawshadow and self.shadow_offset[0] == -1:
            if top_row and self.shadow_offset[1] > 0:
                top_left_gap = (
                    self._outer_color_spaces(1)
                    if self.outerpadding
                    else self._outside_spaces(1)
                )
                return outer + top_left_gap
            return outer + self._shadow_space(1)
        return outer + self._outside_spaces(1)

    def _row_suffix(self) -> str:
        if not self.drawborder and not self.drawshadow and not self.outerpadding:
            return ""
        if self.outerpadding and not self.drawshadow:
            return self._outer_spaces()
        if self.drawshadow and self.shadow_offset[0] == -1 and self.outerpadding:
            return self._outer_spaces()
        if self.drawshadow and self.shadow_offset[0] == 1:
            return self._shadow_space(1) + self._outer_spaces()
        outside_color = io.getvar("listbox.outsidecolor", "")
        if not outside_color and not self.outerpadding:
            return ""
        frame_width = (
            self.contentwidth + 2 * self.innerpadding + 2
            if self.drawborder
            else self.contentwidth + 2 * self.innerpadding
        )
        row_width = min(self.totalwidth, self.terminalwidth)
        remaining = max(0, row_width - self.outerpadding - 1 - frame_width)
        outside_width = max(0, remaining - self.outerpadding)
        return self._outside_spaces(outside_width) + self._outer_spaces()

    def _draw_shadow_line(self) -> None:
        self._display_shadow_line()

    def set_items(self, items: List[ListboxItem]) -> None:
        """Replace the item list and reset navigation state.

        Recomputes the page count and rebuilds the hotkey map, so a
        Listbox instance can be reused for a fresh set of items.
        """
        self.items = items if items is not None else []
        self._curpage = 0
        self._currentindex = 0
        self._resolve_columns()
        column_handlers = {
            "KEY_LEFT": self._handle_key_left,
            "KEY_RIGHT": self._handle_key_right,
        }
        if self.columns > 1:
            for key, handler in column_handlers.items():
                self.key_handlers.setdefault(key, handler)
        elif self.auto_columns:
            for key, handler in column_handlers.items():
                current = self.key_handlers.get(key)
                if (
                    getattr(current, "__self__", None) is self
                    and getattr(current, "__func__", None)
                    is getattr(handler, "__func__", None)
                ):
                    del self.key_handlers[key]
        self.numpages = max(1, ceil(len(self.items) / self._page_capacity()))
        self._build_hotkey_map()

    def _build_hotkey_map(self) -> None:
        self._hotkey_map = {}
        for item in self.items:
            if hasattr(item, "hotkey") and item.hotkey:
                self._hotkey_map[item.hotkey] = item

    def _navigate_to_item(self, item: ListboxItem) -> bool:
        try:
            item_index = self.items.index(item)
        except ValueError:
            return False
        page_capacity = self._page_capacity()
        target_page = item_index // page_capacity
        page_changed = target_page != self._curpage
        self._curpage = target_page
        self._currentindex = item_index % page_capacity
        if page_changed:
            self._redraw_content_area()
        return True

    @property
    def currentitem(self) -> Optional[ListboxItem]:
        page_items = self.fetchitems()
        if page_items and self._currentindex < len(page_items):
            return page_items[self._currentindex]
        return None

    @property
    def currentindex(self) -> int:
        return self._currentindex

    @property
    def curpage(self) -> int:
        return self._curpage

    @property
    def pos(self) -> int:
        return self._curpage * self._page_capacity() + self._currentindex

    def _page_capacity(self) -> int:
        """Number of items visible on one page across all columns."""
        return self.itemsperpage * self.columns

    def _resolve_columns(self) -> None:
        """Resolve automatic columns and clamp counts to terminal width."""
        max_columns = max(1, (self.contentwidth + 1) // 2)
        if self.auto_columns:
            widest_item = max(
                (
                    rendered_length(line)
                    for item in self.items
                    for line in item.content.split("\n")
                ),
                default=1,
            )
            width_fit = (self.contentwidth + 1) // (widest_item + 1)
            needed_columns = max(1, ceil(len(self.items) / self.itemsperpage))
            self.columns = max(1, min(width_fit, max_columns, needed_columns))
        else:
            # A column needs at least one terminal cell plus its share of
            # inter-column gaps.
            self.columns = min(self.columns, max_columns)

    def _column_widths(self) -> List[int]:
        """Return the content-cell width for each displayed column."""
        available = max(self.columns, self.contentwidth - (self.columns - 1))
        base_width, remainder = divmod(available, self.columns)
        return [
            base_width + (1 if column < remainder else 0)
            for column in range(self.columns)
        ]

    def fetchitems(self) -> List[ListboxItem]:
        page_capacity = self._page_capacity()
        start = self._curpage * page_capacity
        end = start + page_capacity
        return self.items[start:end]

    def _get_all_items(self) -> List[ListboxItem]:
        return self.items

    def _get_first_enabled_index(self, items: List[ListboxItem], start: int = 0) -> int:
        for i in range(start, len(items)):
            if not items[i].disabled:
                return i
        return -1

    def _get_last_enabled_index(self, items: List[ListboxItem]) -> int:
        for i in range(len(items) - 1, -1, -1):
            if not items[i].disabled:
                return i
        return -1

    def _get_next_enabled_index(self, items: List[ListboxItem], current: int) -> int:
        for i in range(current + 1, len(items)):
            if not items[i].disabled:
                return i
        return -1

    def _get_prev_enabled_index(self, items: List[ListboxItem], current: int) -> int:
        for i in range(current - 1, -1, -1):
            if not items[i].disabled:
                return i
        return -1

    def _display_item(
        self,
        item: ListboxItem,
        highlighted: bool = False,
        item_index: Optional[int] = None,
    ) -> None:
        display_method = getattr(item, "display", None)
        if display_method is None:
            display_method = getattr(type(item), "display", None)
        ##        logentry(f"_display_item.200: checking for item.display {display_method=}", level="debug")
        if display_method is not None and callable(display_method):
            ##            logentry("_display_item.100: calling item.display()", level="debug")
            display_method(item, self, highlighted)
            return

        if item.disabled:
            io.setvar("cic", "{listbox.item.disabled}")
        elif highlighted:
            io.setvar("cic", "{listbox.item.highlighted}")
        else:
            io.setvar("cic", "{listbox.item.normal}")

        lines = item.content.split("\n")
        for line_num in range(self.itemheight):
            if line_num < len(lines):
                line = lines[line_num]
            else:
                line = ""
            visible_len = rendered_length(line)
            ##            logentry(f"{visible_len=} {self.contentwidth=} {line=}", level="debug")
            ##            if visible_len > self.contentwidth:
            ##                truncated = ""
            ##                for i, ch in enumerate(line):
            ##                    if rendered_length(truncated + ch + "...") <= self.contentwidth:
            ##                        truncated += ch
            ##                    else:
            ##                        break
            ##                padded = truncated + "..."
            ##            else:
            padded = line + " " * (self.contentwidth - visible_len)
            top_row = (
                item_index == 0
                and self._content_starts_at_top()
                and line_num == 0
            )
            if self.drawborder:
                left_visible, right_visible, _, _ = self._frame_edges()
                left_edge = (
                    "{listbox.boxcolor}{vline}" + " " * self.innerpadding
                    if left_visible
                    else " " * (self.innerpadding + 1)
                )
                right_edge = (
                    " " * self.innerpadding + "{/all}{listbox.boxcolor}{vline}"
                    if right_visible
                    else " " * (self.innerpadding + 1)
                )
                row = f"{self._row_prefix(top_row=top_row)}{left_edge}{{cic}}{padded}{right_edge}"
            else:
                border_padding = self._color_spaces(
                    self._inside_color(), self.innerpadding
                )
                row = (
                    f"{self._row_prefix(top_row=top_row)}{border_padding}"
                    f"{{cic}}{padded}{{/all}}{border_padding}"
                )
            io.echo(f"{row}{self._row_suffix()}{{/all}}", wordwrap=False)

    @staticmethod
    def _fit_column_text(text: str, width: int) -> str:
        """Clip and pad content to a terminal-cell width, retaining echo tokens."""
        clipped = ""
        index = 0
        while index < len(text):
            if text[index] == "{":
                token_end = text.find("}", index + 1)
                if token_end != -1:
                    clipped += text[index : token_end + 1]
                    index = token_end + 1
                    continue
            candidate = clipped + text[index]
            if rendered_length(candidate) > width:
                break
            clipped = candidate
            index += 1
        visible_width = rendered_length(clipped)
        return clipped + " " * max(0, width - visible_width)

    def _display_multicolumn_row(
        self, page_items: List[ListboxItem], row_index: int, line_index: int = 0
    ) -> None:
        """Render one visual row of a column-major page."""
        column_widths = self._column_widths()
        cells = []

        for column in range(self.columns):
            cell_width = column_widths[column]
            item_index = column * self.itemsperpage + row_index
            if item_index >= len(page_items):
                cells.append(self._color_spaces(self._inside_color(), cell_width))
                continue

            item = page_items[item_index]
            if callable(getattr(item, "display", None)):
                raise TypeError(
                    "custom ListboxItem.display callbacks are not supported "
                    "when columns > 1"
                )

            item_lines = item.content.split("\n")
            text = item_lines[line_index] if line_index < len(item_lines) else ""
            padded = self._fit_column_text(text, cell_width)
            if item.disabled:
                color = "{listbox.item.disabled}"
            elif item_index == self._currentindex:
                color = "{listbox.item.highlighted}"
            else:
                color = "{listbox.item.normal}"
            cells.append(f"{color}{padded}{{/all}}")

        top_row = (
            row_index == 0
            and line_index == 0
            and self._content_starts_at_top()
        )
        row = self._row_prefix(top_row=top_row)
        if self.drawborder:
            left_visible, right_visible, _, _ = self._frame_edges()
            row += (
                "{listbox.boxcolor}{vline}" + " " * self.innerpadding
                if left_visible
                else " " * (self.innerpadding + 1)
            )
        else:
            row += self._color_spaces(self._inside_color(), self.innerpadding)
        gutter = self._color_spaces(self._inside_color(), 1)
        row += gutter.join(cells)
        if self.drawborder:
            row += (
                " " * self.innerpadding + "{/all}{listbox.boxcolor}{vline}"
                if right_visible
                else " " * (self.innerpadding + 1)
            )
        else:
            row += self._color_spaces(self._inside_color(), self.innerpadding)
        row += self._row_suffix()
        io.echo(f"{row}{{/all}}", wordwrap=False)

    def _display_blank_line(self, item_index: Optional[int] = None) -> None:
        for line_index in range(self.itemheight):
            top_row = (
                item_index == 0
                and self._content_starts_at_top()
                and line_index == 0
            )
            inside_spaces = self._color_spaces(
                self._inside_color(),
                self.contentwidth + (2 * self.innerpadding if self.drawborder else 0),
            )
            if self.drawborder:
                left_visible, right_visible, _, _ = self._frame_edges()
                left_edge = "{listbox.boxcolor}{vline}" if left_visible else " "
                right_edge = "{listbox.boxcolor}{vline}" if right_visible else " "
                row = f"{self._row_prefix(top_row=top_row)}{left_edge}{inside_spaces}{right_edge}"
            else:
                border_padding = self._color_spaces(
                    self._inside_color(), self.innerpadding
                )
                row = (
                    f"{self._row_prefix(top_row=top_row)}{border_padding}"
                    f"{inside_spaces}{border_padding}"
                )
            io.echo(f"{row}{self._row_suffix()}{{/all}}", wordwrap=False)

    def _display_plain_title(self) -> None:
        title_width = rendered_length(self.title)
        padding = max(0, self.contentwidth - title_width)
        left_padding = padding // 2
        right_padding = padding - left_padding
        inside_color = self._inside_color()
        io.echo(
            f"{self._row_prefix(top_row=True)}"
            f"{self._color_spaces(inside_color, self.innerpadding)}"
            f"{self._color_spaces(inside_color, left_padding)}"
            f"{{listbox.titlecolor}}{self.title}{{/all}}"
            f"{self._color_spaces(inside_color, right_padding)}"
            f"{self._color_spaces(inside_color, self.innerpadding)}"
            f"{self._row_suffix()}{{/all}}",
            wordwrap=False,
        )

    def _display_title_box(self) -> None:
        left_visible, right_visible, top_visible, _ = self._frame_edges()
        if top_visible:
            self._display_top_border()
        title_width = rendered_length(self.title)
        padding = max(0, self.contentwidth - title_width)
        left_padding = padding // 2
        right_padding = padding - left_padding
        inside_color = self._inside_color()
        left_edge = "{listbox.boxcolor}{vline}" if left_visible else " "
        right_edge = "{listbox.boxcolor}{vline}" if right_visible else " "
        io.echo(
            f"{self._row_prefix(top_row=not top_visible)}{left_edge}"
            f"{self._color_spaces(inside_color, left_padding + self.innerpadding)}"
            f"{{listbox.titlecolor}}{self.title}{{/all}}"
            f"{self._color_spaces(inside_color, right_padding + self.innerpadding)}"
            f"{right_edge}{self._row_suffix()}{{/all}}",
            wordwrap=False,
        )

    def _display_middle_border(self) -> None:
        left_visible, right_visible, _, _ = self._frame_edges()
        left_junction = "{listbox.boxcolor}{rtee}" if left_visible else " "
        right_junction = "{listbox.boxcolor}{ltee}" if right_visible else " "
        io.echo(
            f"{self._row_prefix()}{left_junction}{self.hline}{right_junction}{self._row_suffix()}{{/all}}",
            wordwrap=False,
        )

    def _display_top_border(self) -> None:
        left_visible, right_visible, top_visible, _ = self._frame_edges()
        if not top_visible:
            return
        left_corner = "{listbox.boxcolor}{ulcorner}" if left_visible else ""
        right_corner = "{listbox.boxcolor}{urcorner}" if right_visible else ""
        io.echo(
            f"{self._row_prefix(top_row=True)}{left_corner}{self.hline}{right_corner}{self._row_suffix()}{{/all}}",
            wordwrap=False,
        )

    def _display_bottom_border(self) -> None:
        left_visible, right_visible, _, bottom_visible = self._frame_edges()
        if not bottom_visible:
            return
        left_corner = "{listbox.boxcolor}{llcorner}" if left_visible else ""
        right_corner = "{listbox.boxcolor}{lrcorner}" if right_visible else ""
        io.echo(
            f"{self._row_prefix()}{left_corner}{self.hline}{right_corner}{self._row_suffix()}{{/all}}",
            wordwrap=False,
        )

    def _display_shadow_line(self) -> None:
        outside_leading = max(0, 1 + self.shadow_offset[0])
        start = self.outerpadding + outside_leading
        width = (
            self.contentwidth + 2 * self.innerpadding + 2
            if self.drawborder
            else self.contentwidth + 2 * self.innerpadding
        )
        row_width = min(self.totalwidth, self.terminalwidth)
        width = min(width, max(0, row_width - start))
        if width:
            prefix = self._outer_spaces() + self._outer_color_spaces(outside_leading)
            shadow = self._shadow_space(width)
            trailing_width = max(0, row_width - start - width)
            suffix = (
                self._outer_color_spaces(trailing_width)
                if self.outerpadding
                else self._outside_spaces(trailing_width)
            )
            io.echo(f"{prefix}{shadow}{suffix}", wordwrap=False)

    def _display_outer_padding_rows(self) -> None:
        if self.outerpadding <= 0:
            return
        width = min(self.totalwidth, self.terminalwidth)
        row = self._outer_color_spaces(width)
        for _ in range(self.outerpadding):
            io.echo(row, wordwrap=False)

    def _display(self) -> None:
        self._display_outer_padding_rows()
        if self.drawshadow and self.shadow_offset[1] < 0:
            for _ in range(-self.shadow_offset[1]):
                self._display_shadow_line()

        if self.drawborder:
            if self.title:
                self._display_title_box()
                self._display_middle_border()
            else:
                self._display_top_border()
        elif self.title:
            self._display_plain_title()

        page_items = self.fetchitems()
        for i in range(self.itemsperpage):
            if self.columns > 1:
                for line_index in range(self.itemheight):
                    self._display_multicolumn_row(page_items, i, line_index)
            elif i < len(page_items):
                if i == self._currentindex:
                    self._display_item(page_items[i], highlighted=True, item_index=i)
                else:
                    self._display_item(page_items[i], highlighted=False, item_index=i)
            else:
                self._display_blank_line(i)

        if self.drawborder:
            self._display_bottom_border()
        if self.drawshadow and self.shadow_offset[1] > 0:
            for _ in range(self.shadow_offset[1]):
                self._display_shadow_line()
        self._display_outer_padding_rows()

    def _highlight_item(self, item_index: int) -> None:
        """Highlight the item at item_index on current page."""
        if self.columns > 1:
            self._currentindex = item_index
            self._redraw_content_area()
            io.echo("{restorecursor}", end="", flush=True)
            return
        page_items = self.fetchitems()
        if item_index < len(page_items):
            if item_index != self._currentindex:
                self._position_from_prompt(item_index)
            self._display_item(
                page_items[item_index], highlighted=True, item_index=item_index
            )
            io.echo("{restorecursor}", end="", flush=True)

    def _redraw_content_area(self) -> None:
        bottom_border_rows = int(self.drawborder and self._frame_edges()[3])
        footer_rows = bottom_border_rows + (
            max(0, self.shadow_offset[1]) if self.drawshadow else 0
        ) + self.outerpadding
        io.echo(
            f"{{cursorup:{self.itemsperpage * self.itemheight + footer_rows}}}",
            end="",
            flush=True,
        )
        page_items = self.fetchitems()
        for i in range(self.itemsperpage):
            if self.columns > 1:
                for line_index in range(self.itemheight):
                    self._display_multicolumn_row(page_items, i, line_index)
            elif i < len(page_items):
                highlighted = i == self._currentindex
                self._display_item(
                    page_items[i], highlighted=highlighted, item_index=i
                )
            else:
                self._display_blank_line(i)

    def _position_from_prompt(self, item_index: int) -> None:
        """Position cursor from prompt line to item at item_index on page."""
        if self.columns > 1:
            item_index %= self.itemsperpage
        cursor_up = self._cursor_moves_to_item(item_index)
        io.echo(f"{{cursorup:{cursor_up}}}", end="", flush=True)

    def _redraw_multicolumn_selection(self) -> bool:
        """Redraw a multi-column page after changing its selected item."""
        self._redraw_content_area()
        io.echo("{restorecursor}", end="", flush=True)
        return True

    def _fetch_page_items(self, page: int) -> List[ListboxItem]:
        """Fetch one page while preserving the active page number."""
        current_page = self._curpage
        self._curpage = page
        try:
            return self.fetchitems()
        finally:
            self._curpage = current_page

    def _handle_multicolumn_vertical(self, direction: int) -> Optional[bool]:
        """Move linearly through column-major items, skipping disabled items."""
        page_items = self.fetchitems()
        candidate = self._currentindex + direction
        while 0 <= candidate < len(page_items):
            if not page_items[candidate].disabled:
                self._currentindex = candidate
                return self._redraw_multicolumn_selection()
            candidate += direction

        page = self._curpage + direction
        while 0 <= page < self.numpages:
            page_items = self._fetch_page_items(page)
            candidate = (
                self._get_first_enabled_index(page_items)
                if direction > 0
                else self._get_last_enabled_index(page_items)
            )
            if candidate != -1:
                self._curpage = page
                self._currentindex = candidate
                return self._redraw_multicolumn_selection()
            page += direction

        io.echo("{BEL}", end="", flush=True)
        return None

    def _handle_multicolumn_page(self, direction: int) -> bool:
        """Move one page or jump to its first/last enabled item at an edge."""
        target_page = self._curpage + direction
        while 0 <= target_page < self.numpages:
            page_items = self._fetch_page_items(target_page)
            candidate = (
                self._get_first_enabled_index(page_items)
                if direction > 0
                else self._get_last_enabled_index(page_items)
            )
            if candidate != -1:
                self._curpage = target_page
                self._currentindex = candidate
                return self._redraw_multicolumn_selection()
            target_page += direction

        page_items = self.fetchitems()
        candidate = (
            self._get_first_enabled_index(page_items)
            if direction < 0
            else self._get_last_enabled_index(page_items)
        )
        if candidate != -1:
            self._currentindex = candidate
            return self._redraw_multicolumn_selection()
        io.echo("{BEL}", end="", flush=True)
        return True

    def _handle_multicolumn_home_end(self, last: bool) -> bool:
        """Select the first/last enabled item in the active column."""
        page_items = self.fetchitems()
        column = self._currentindex // self.itemsperpage
        start = column * self.itemsperpage
        end = min(start + self.itemsperpage, len(page_items))
        indices = range(end - 1, start - 1, -1) if last else range(start, end)
        for index in indices:
            if not page_items[index].disabled:
                self._currentindex = index
                return self._redraw_multicolumn_selection()
        return True

    def _handle_multicolumn_horizontal(self, direction: int) -> Optional[bool]:
        """Move to a neighboring column, preserving the row when available."""
        page_items = self.fetchitems()
        current_column = self._currentindex // self.itemsperpage
        current_row = self._currentindex % self.itemsperpage

        for distance in range(1, self.columns):
            column = (current_column + direction * distance) % self.columns
            start = column * self.itemsperpage
            end = min(start + self.itemsperpage, len(page_items))
            if start >= end:
                continue

            candidates = sorted(
                range(start, end),
                key=lambda index: (abs(index % self.itemsperpage - current_row), index),
            )
            for index in candidates:
                if not page_items[index].disabled:
                    self._currentindex = index
                    return self._redraw_multicolumn_selection()

        io.echo("{BEL}", end="", flush=True)
        return None

    def _handle_key_left(self) -> Optional[bool]:
        return self._handle_multicolumn_horizontal(-1)

    def _handle_key_right(self) -> Optional[bool]:
        return self._handle_multicolumn_horizontal(1)

    def _handle_key_esc(self) -> Optional[ListboxResult]:
        """Handle KEY_ESC - cancel selection and return cancelled result."""
        return ListboxResult("cancelled")

    def _handle_key_enter(self) -> bool | Optional[ListboxResult]:
        """Handle KEY_ENTER - select current item and return selected result."""
        if self.currentitem is not None and not self.currentitem.disabled:
            return ListboxResult("selected", self.currentitem)
        return False

    def _handle_key_up(self) -> bool | Optional[ListboxResult]:
        """Handle KEY_UP - move to previous enabled item.

        If there is an item above, move cursor up and highlight it.
        If on first item of page, wrap to previous page.
        If already on first item of first page, ring bell and return None.
        """
        if self.columns > 1:
            return self._handle_multicolumn_vertical(-1)
        page_items = self.fetchitems()
        prev_idx = self._get_prev_enabled_index(page_items, self._currentindex)
        if prev_idx != -1:
            self._position_from_prompt(self._currentindex)
            self._display_item(
                page_items[self._currentindex],
                highlighted=False,
                item_index=self._currentindex,
            )
            diff = (self._currentindex + 1) - prev_idx
            cursor_up = diff * self.itemheight
            io.echo(f"{{cursorup:{cursor_up}}}{{cha}}", end="", flush=True)
            self._currentindex = prev_idx
            self._display_item(
                page_items[self._currentindex],
                highlighted=True,
                item_index=self._currentindex,
            )
            return True
        elif self._curpage > 0:
            self._curpage -= 1
            page_items = self.fetchitems()
            last_idx = self._get_last_enabled_index(page_items)
            if last_idx != -1:
                self._currentindex = last_idx
            io.echo("{restorecursor}", end="", flush=True)
            self._redraw_content_area()
            io.echo("{restorecursor}", end="", flush=True)
            self._position_from_prompt(self._currentindex)
            self._display_item(
                page_items[self._currentindex],
                highlighted=True,
                item_index=self._currentindex,
            )
            return True
        else:
            io.echo("{BEL}", end="", flush=True)
            return None

    def _handle_key_down(self) -> bool | Optional[ListboxResult]:
        """Handle KEY_DOWN - move to next enabled item.

        If there is an item below, move cursor down and highlight it.
        If on last item of page, wrap to next page.
        If already on last item of last page, ring bell and return None.
        """
        if self.columns > 1:
            return self._handle_multicolumn_vertical(1)
        page_items = self.fetchitems()
        next_idx = self._get_next_enabled_index(page_items, self._currentindex)
        if next_idx != -1:
            old_idx = self._currentindex
            self._position_from_prompt(old_idx)
            self._display_item(page_items[old_idx], highlighted=False, item_index=old_idx)
            io.echo("{cha}", end="", flush=True)
            skipped_rows = (next_idx - old_idx - 1) * self.itemheight
            if skipped_rows > 0:
                io.echo(f"{{cursordown:{skipped_rows}}}", end="", flush=True)
                io.echo("{cha}", end="", flush=True)
            self._currentindex = next_idx
            self._display_item(
                page_items[self._currentindex],
                highlighted=True,
                item_index=self._currentindex,
            )
            return True
        elif self._curpage < self.numpages - 1:
            self._curpage += 1
            page_items = self.fetchitems()
            first_idx = self._get_first_enabled_index(page_items)
            if first_idx != -1:
                self._currentindex = first_idx
            io.echo("{restorecursor}", end="", flush=True)
            self._redraw_content_area()
            io.echo("{restorecursor}", end="", flush=True)
            self._position_from_prompt(self._currentindex)
            self._display_item(
                page_items[self._currentindex],
                highlighted=True,
                item_index=self._currentindex,
            )
            return True
        else:
            io.echo("{BEL}", end="", flush=True)
            return None

    def _handle_key_pageup(self) -> bool | Optional[ListboxResult]:
        """Handle KEY_PAGEUP - move to previous page.

        If not on first page, decrement page and highlight first enabled item.
        If already on first page, jump to first item on page.
        """
        if self.columns > 1:
            return self._handle_multicolumn_page(-1)
        if self._curpage > 0:
            self._curpage -= 1
            page_items = self.fetchitems()
            first_idx = self._get_first_enabled_index(page_items)
            if first_idx != -1:
                self._currentindex = first_idx
            io.echo("{restorecursor}", end="", flush=True)
            self._redraw_content_area()
            io.echo("{restorecursor}", end="", flush=True)
            self._position_from_prompt(self._currentindex)
            self._display_item(
                page_items[self._currentindex],
                highlighted=True,
                item_index=self._currentindex,
            )
            return True
        else:
            page_items = self.fetchitems()
            first_idx = self._get_first_enabled_index(page_items)
            if first_idx != -1 and self._currentindex != first_idx:
                self._currentindex = first_idx
                io.echo("{restorecursor}", end="", flush=True)
                self._redraw_content_area()
                io.echo("{restorecursor}", end="", flush=True)
                self._position_from_prompt(self._currentindex)
                self._display_item(
                    page_items[self._currentindex],
                    highlighted=True,
                    item_index=self._currentindex,
                )
            else:
                io.echo("{BEL}", end="", flush=True)
            return True

    def _handle_key_pagedown(self) -> bool | Optional[ListboxResult]:
        """Handle KEY_PAGEDOWN - move to next page.

        If not on last page, increment page and highlight first enabled item.
        If already on last page, jump to last item on page.
        """
        if self.columns > 1:
            return self._handle_multicolumn_page(1)
        if self._curpage < self.numpages - 1:
            self._curpage += 1
            page_items = self.fetchitems()
            first_idx = self._get_first_enabled_index(page_items)
            if first_idx != -1:
                self._currentindex = first_idx
            io.echo("{restorecursor}", end="", flush=True)
            self._redraw_content_area()
            io.echo("{restorecursor}", end="", flush=True)
            self._position_from_prompt(self._currentindex)
            self._display_item(
                page_items[self._currentindex],
                highlighted=True,
                item_index=self._currentindex,
            )
            return True
        else:
            page_items = self.fetchitems()
            last_idx = self._get_last_enabled_index(page_items)
            if last_idx != -1 and self._currentindex != last_idx:
                self._currentindex = last_idx
                io.echo("{restorecursor}", end="", flush=True)
                self._redraw_content_area()
                io.echo("{restorecursor}", end="", flush=True)
                self._position_from_prompt(self._currentindex)
                self._display_item(
                    page_items[self._currentindex],
                    highlighted=True,
                    item_index=self._currentindex,
                )
            else:
                io.echo("{BEL}", end="", flush=True)
            return True

    def _handle_key_home(self) -> bool | Optional[ListboxResult]:
        """Handle KEY_HOME - jump to first enabled item on current page.

        Moves highlight to the first enabled item on the current page.
        If already on first enabled item, does nothing but still returns True.
        """
        if self.columns > 1:
            return self._handle_multicolumn_home_end(last=False)
        page_items = self.fetchitems()
        first_idx = self._get_first_enabled_index(page_items)
        if first_idx != -1 and self._currentindex != first_idx:
            old_idx = self._currentindex
            cursor_up = self._cursor_moves_to_item(old_idx)
            io.echo(f"{{cursorup:{cursor_up}}}{{cha}}", end="", flush=True)
            self._display_item(page_items[old_idx], highlighted=False, item_index=old_idx)
            io.echo("{cha}", end="", flush=True)
            diff = (old_idx - first_idx + 1) * self.itemheight
            io.echo(f"{{cursorup:{diff}}}{{cha}}", end="", flush=True)
            self._currentindex = first_idx
            self._display_item(page_items[first_idx], highlighted=True, item_index=first_idx)
        return True

    def _handle_key_end(self) -> bool | Optional[ListboxResult]:
        """Handle KEY_END - jump to last enabled item on current page.

        Moves highlight to the last enabled item on the current page.
        If already on last enabled item, does nothing but still returns True.
        """
        if self.columns > 1:
            return self._handle_multicolumn_home_end(last=True)
        page_items = self.fetchitems()
        last_idx = self._get_last_enabled_index(page_items)
        if last_idx != -1 and self._currentindex != last_idx:
            old_idx = self._currentindex
            cursor_up = self._cursor_moves_to_item(old_idx)
            io.echo(f"{{cursorup:{cursor_up}}}{{cha}}", end="", flush=True)
            self._display_item(page_items[old_idx], highlighted=False, item_index=old_idx)
            io.echo("{cha}", end="", flush=True)
            # +1 accounts for the cursor sitting one row below the item line
            # after the unhighlight redraw, matching the _handle_key_home math.
            diff = (last_idx - old_idx + 1) * self.itemheight
            io.echo(
                f"{{cursordown:{diff}}}{{cha}}", end="", flush=True
            )
            self._currentindex = last_idx
            self._display_item(page_items[last_idx], highlighted=True, item_index=last_idx)
        return True

    def _handle_key_ff(self) -> ListboxResult:
        """Handle KEY_FF - full redraw of the listbox."""
        return ListboxResult("redraw")

    def onkey(self, ch: Optional[str]) -> Optional[ListboxResult] | bool:
        if ch == "KEY_ESC":
            self._key_buffer = ""
            return ListboxResult("cancelled")

        if ch is None:
            if self._key_buffer:
                return True
            if self.idle is not None and callable(self.idle):
                result = self.idle()
                if isinstance(result, ListboxResult):
                    return result
                if result is False:
                    return False
            return True

        if ch in self.key_handlers:
            result = self.key_handlers[ch]()
            if result is not None:
                return result
            return True

        self._key_buffer += ch
        if len(self._key_buffer) > self.LISTBOX_ONKEY_BUFFER_LEN:
            self._key_buffer = self._key_buffer[1:]

        if self._key_buffer in self._hotkey_map:
            matched_item = self._hotkey_map[self._key_buffer]
            if self._navigate_to_item(matched_item):
                if matched_item.onkey:
                    matched_item.onkey(matched_item, self._key_buffer)
                self._key_buffer = ""
                return True
            self._key_buffer = ""

        if self.currentitem is not None and callable(self.currentitem.onkey):
            if self.currentitem.onkey(self.currentitem, ch):
                return True
            else:
                return False

        return False

    def _cursor_moves_to_item(self, item: int) -> int:
        if self.columns > 1:
            item %= self.itemsperpage
        bottom_border_rows = int(self.drawborder and self._frame_edges()[3])
        footer_rows = bottom_border_rows + (
            max(0, self.shadow_offset[1]) if self.drawshadow else 0
        ) + self.outerpadding
        return (self.itemsperpage - item) * self.itemheight + footer_rows

    def run(self, prompt: str) -> ListboxResult:
        if not self.items and not getattr(self, "_lazy_load", False):
            return ListboxResult("noitems")

        self.prompt = prompt

        self._display()
        io.echo(f"{{savecursor}} {{promptcolor}}{prompt}{{cha}}", end="", flush=True)

        if self.columns == 1:
            cursor_up = self._cursor_moves_to_item(self._currentindex)
            ##        logentry(f"{cursor_up=}", level=logging.DEBUG)
            io.echo(f"{{cursorup:{cursor_up}}}", end="", flush=True)

            page_items = self.fetchitems()
            if self._currentindex < len(page_items):
                self._display_item(
                    page_items[self._currentindex],
                    highlighted=True,
                    item_index=self._currentindex,
                )

        io.echo("{restorecursor}", end="", flush=True)

        while True:
            result = self.onkey(io.getch(self.GETCH_TIMEOUT, **self.kwargs))
            if isinstance(result, ListboxResult):
                if result.status == "redraw":
                    self._display()
                    io.echo(
                        f"{{savecursor}} {{promptcolor}}{self.prompt}{{cha}}",
                        end="",
                        flush=True,
                    )
                    if self.columns == 1:
                        cursor_up = self._cursor_moves_to_item(self._currentindex)
                        io.echo(f"{{cursorup:{cursor_up}}}", end="", flush=True)
                        page_items = self.fetchitems()
                        if self._currentindex < len(page_items):
                            self._display_item(
                                page_items[self._currentindex],
                                highlighted=True,
                                item_index=self._currentindex,
                            )
                    io.echo("{restorecursor}", end="", flush=True)
                    continue
                return result
            if result is True:
                io.echo("{restorecursor}", end="", flush=True)
            elif result is False:
                io.echo("{BEL}", end="", flush=True)


def init():
    """Compatibility hook; listbox theme defaults live in ``io.echo._skin``."""
