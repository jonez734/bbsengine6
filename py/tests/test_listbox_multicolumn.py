"""Multi-column listbox layout, navigation, and paging behavior."""

import argparse
from unittest.mock import patch

import pytest

from bbsengine6 import listbox as listbox_module
from bbsengine6.listbox import Listbox, ListboxItem
from bbsengine6.listboxcursor import ListboxCursor

pytestmark = pytest.mark.unit


def _build_listbox(contents, *, rows=3, columns=2, width=80, **kwargs):
    with patch.object(listbox_module.io, "terminal") as terminal:
        terminal.width.return_value = width
        terminal.height.return_value = 25
        return Listbox(
            argparse.Namespace(debug=False),
            items=[ListboxItem(content=content) for content in contents],
            itemsperpage=rows,
            columns=columns,
            **kwargs,
        )


@pytest.fixture
def quiet_listbox_io():
    with patch.object(listbox_module.io, "echo", lambda *args, **kwargs: None), \
            patch.object(listbox_module.io, "setvar", lambda *args, **kwargs: None):
        yield


@pytest.mark.parametrize("columns", [0, -1, True, 1.5, "fit"])
def test_columns_must_be_a_positive_integer(columns):
    with pytest.raises(ValueError, match="columns must be a positive integer or 'auto'"):
        _build_listbox(["one"], columns=columns)


def test_default_is_single_column_and_preserves_page_size():
    lb = _build_listbox([str(i) for i in range(5)], columns=1)

    assert lb.columns == 1
    assert lb._page_capacity() == lb.itemsperpage == 3
    assert [item.content for item in lb.fetchitems()] == ["0", "1", "2"]


def test_auto_columns_fit_widest_item_to_terminal_width():
    words = [
        "Alfa", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf",
        "Hotel", "India", "Juliett", "Kilo", "Lima", "Mike", "November",
        "Oscar", "Papa", "Quebec", "Romeo", "Sierra", "Tango", "Uniform",
        "Victor", "Whiskey", "X-ray", "Yankee", "Zulu",
    ]

    wide = _build_listbox(words, rows=13, columns="auto", width=80)
    narrow = _build_listbox(words, rows=13, columns="auto", width=15)

    assert wide.auto_columns is True
    assert wide.columns == 2
    assert narrow.columns == 1

    alphabet_demo = _build_listbox(
        [f"{index + 1:02d}. {word}" for index, word in enumerate(words)],
        rows=9,
        columns="auto",
        width=80,
        title="NATO Phonetic Alphabet (auto columns)",
        drawshadow=True,
    )
    assert alphabet_demo.columns == 3


def test_auto_columns_do_not_create_empty_columns_or_divide_by_zero():
    lb = _build_listbox(["a", "b"], rows=10, columns="auto")
    empty = _build_listbox([], rows=10, columns="auto")

    assert lb.columns == 1
    assert empty.columns == 1


def test_set_items_recalculates_automatic_column_count():
    lb = _build_listbox(["Alfa"], rows=2, columns="auto")
    lb.set_items(
        [ListboxItem(content=name) for name in ("Alfa", "Bravo", "Charlie", "Delta")]
    )

    assert lb.columns == 2
    assert lb.numpages == 1
    assert "KEY_LEFT" in lb.key_handlers
    assert "KEY_RIGHT" in lb.key_handlers
    lb.set_items([ListboxItem(content="Alfa")])
    assert lb.columns == 1
    assert "KEY_LEFT" not in lb.key_handlers
    assert "KEY_RIGHT" not in lb.key_handlers


def test_two_columns_use_column_major_items_and_row_based_pages():
    lb = _build_listbox(list("abcde"), rows=2, columns=2)

    assert lb._page_capacity() == 4
    assert lb.numpages == 2
    assert [item.content for item in lb.fetchitems()] == list("abcd")

    lb._curpage = 1
    assert [item.content for item in lb.fetchitems()] == ["e"]
    assert lb.pos == 4


def test_set_items_recalculates_column_aware_page_count():
    lb = _build_listbox(["a"], rows=2, columns=2)
    lb.set_items([ListboxItem(content=str(i)) for i in range(9)])

    assert lb.numpages == 3
    assert [item.content for item in lb.fetchitems()] == ["0", "1", "2", "3"]


def test_multi_column_render_places_column_major_items_on_same_visual_row():
    lb = _build_listbox(["Alfa", "Bravo", "Charlie", "Delta"], rows=2)
    rendered = []

    with patch.object(listbox_module.io, "echo", lambda text="", **kwargs: rendered.append(text)):
        lb._display()

    content_rows = [line for line in rendered if "listbox.item." in line]
    assert len(content_rows) == 2
    assert "Alfa" in content_rows[0] and "Charlie" in content_rows[0]
    assert "Bravo" in content_rows[1] and "Delta" in content_rows[1]
    assert "listbox.item.highlighted" in content_rows[0]


def test_multi_column_render_preserves_borders_and_shadow_option():
    lb = _build_listbox(["Alfa", "Bravo"], rows=1, drawborder=True, drawshadow=True)
    rendered = []

    with patch.object(listbox_module.io, "echo", lambda text="", **kwargs: rendered.append(text)), \
            patch.object(
                listbox_module.io,
                "getvar",
                side_effect=lambda name, default=None: "#123456" if name == "shadowcolor" else default,
            ):
        lb._display()

    assert any("{ulcorner}" in line for line in rendered)
    assert any("{urcorner}" in line for line in rendered)
    assert any("{llcorner}" in line for line in rendered)
    assert any("{lrcorner}" in line for line in rendered)
    assert any("{rgb:fg,#123456}{inverse}" in line for line in rendered)
    assert any("Alfa" in line and "Bravo" in line for line in rendered)
    item_row = next(line for line in rendered if "Alfa" in line and "Bravo" in line)
    assert item_row.count("{vline}") == 2


@pytest.mark.parametrize(
    ("drawborder", "drawshadow"),
    [(True, True), (True, False), (False, True), (False, False)],
)
def test_border_and_shadow_combinations_are_independent_in_grid(
    drawborder, drawshadow
):
    lb = _build_listbox(
        ["Alfa", "Bravo"],
        rows=1,
        drawborder=drawborder,
        drawshadow=drawshadow,
    )
    rendered = []

    with patch.object(listbox_module.io, "echo", lambda text="", **kwargs: rendered.append(text)), \
            patch.object(
                listbox_module.io,
                "getvar",
                side_effect=lambda name, default=None: "#123456" if name == "shadowcolor" else default,
            ):
        lb._display()

    assert any("{vline}" in line for line in rendered) is drawborder
    assert any("{rgb:fg,#123456}{inverse}" in line for line in rendered) is drawshadow


def test_custom_item_display_callback_is_rejected_for_multicolumn_layout():
    item = ListboxItem(content="custom")
    item.display = lambda *_args: None
    lb = _build_listbox(["placeholder"], rows=1)
    lb.items = [item]

    with pytest.raises(TypeError, match="custom ListboxItem.display callbacks"):
        lb._display()


def test_up_down_follow_column_major_order_and_cross_pages(quiet_listbox_io):
    lb = _build_listbox([str(i) for i in range(5)], rows=2)

    assert lb.onkey("KEY_DOWN") is True
    assert lb.currentindex == 1
    assert lb.onkey("KEY_DOWN") is True
    assert lb.currentindex == 2
    assert lb.currentitem.content == "2"
    assert lb.onkey("KEY_DOWN") is True
    assert lb.currentindex == 3
    assert lb.onkey("KEY_DOWN") is True
    assert lb.curpage == 1
    assert lb.currentitem.content == "4"


def test_left_right_preserve_row_and_wrap_between_columns(quiet_listbox_io):
    lb = _build_listbox([str(i) for i in range(6)], rows=3)

    assert lb.onkey("KEY_RIGHT") is True
    assert lb.currentindex == 3
    assert lb.onkey("KEY_DOWN") is True
    assert lb.currentindex == 4
    assert lb.onkey("KEY_LEFT") is True
    assert lb.currentindex == 1
    assert lb.onkey("KEY_LEFT") is True
    assert lb.currentindex == 4


def test_horizontal_move_uses_nearest_available_row_in_partial_column(quiet_listbox_io):
    lb = _build_listbox([str(i) for i in range(5)], rows=3)
    lb._currentindex = 2

    assert lb.onkey("KEY_RIGHT") is True
    assert lb.currentindex == 4


def test_horizontal_move_stays_put_when_neighbor_column_has_no_enabled_items(
    quiet_listbox_io,
):
    lb = _build_listbox([str(i) for i in range(4)], rows=2)
    lb.items[2].disabled = True
    lb.items[3].disabled = True

    assert lb.onkey("KEY_RIGHT") is True
    assert lb.currentindex == 0


def test_navigation_skips_disabled_items_and_home_end_are_column_scoped(quiet_listbox_io):
    lb = _build_listbox([str(i) for i in range(6)], rows=3)
    lb.items[1].disabled = True
    lb.items[4].disabled = True

    assert lb.onkey("KEY_DOWN") is True
    assert lb.currentindex == 2
    assert lb.onkey("KEY_RIGHT") is True
    assert lb.currentindex == 5
    assert lb.onkey("KEY_HOME") is True
    assert lb.currentindex == 3
    assert lb.onkey("KEY_END") is True
    assert lb.currentindex == 5


def test_page_keys_select_first_and_last_enabled_column_major_items(quiet_listbox_io):
    lb = _build_listbox([str(i) for i in range(9)], rows=2)
    lb._currentindex = 3

    assert lb.onkey("KEY_PAGEDOWN") is True
    assert lb.curpage == 1
    assert lb.currentindex == 0
    assert lb.onkey("KEY_PAGEDOWN") is True
    assert lb.curpage == 2
    assert lb.currentitem.content == "8"
    assert lb.onkey("KEY_PAGEUP") is True
    assert lb.curpage == 1
    assert lb.currentindex == 3


def test_all_disabled_adjacent_page_does_not_change_current_page(quiet_listbox_io):
    lb = _build_listbox([str(i) for i in range(9)], rows=2)
    for item in lb.items[4:]:
        item.disabled = True
    lb._currentindex = 3

    lb.onkey("KEY_DOWN")

    assert lb.curpage == 0
    assert lb.currentindex == 3


def test_narrow_terminal_clamps_column_count_to_fit():
    lb = _build_listbox(["a", "b"], columns=2, width=7)

    assert lb.contentwidth == 1
    assert lb.columns == 1


def test_custom_horizontal_key_handler_can_override_builtin():
    called = []
    lb = _build_listbox(
        ["a", "b"],
        rows=1,
        custom_keys={"KEY_RIGHT": lambda: called.append("custom") or True},
    )

    assert lb.onkey("KEY_RIGHT") is True
    assert called == ["custom"]
    assert lb.currentindex == 0


def _build_lazy_cursor_listbox(rows=2):
    class FakeCursor:
        def __init__(self, rows):
            self.rows = rows
            self.position = 0

        def scroll(self, offset, mode):
            assert mode == "relative"
            self.position += offset

        def fetchmany(self, size):
            rows = self.rows[self.position : self.position + size]
            self.position += len(rows)
            return rows

    cursor = FakeCursor([f"item {index}" for index in range(5)])
    with patch.object(listbox_module.io, "terminal") as terminal:
        terminal.width.return_value = 80
        terminal.height.return_value = 25
        return ListboxCursor(
            argparse.Namespace(debug=False),
            itemsperpage=rows,
            cur=cursor,
            totalitems=5,
            columns=2,
        )


def test_lazy_cursor_fetches_all_items_for_each_column_page():
    lb = _build_lazy_cursor_listbox()

    assert lb.numpages == 2
    assert [item.content for item in lb.fetchitems()] == [
        "item 0", "item 1", "item 2", "item 3"
    ]
    lb._curpage = 1
    assert [item.content for item in lb.fetchitems()] == ["item 4"]


def test_lazy_cursor_keyboard_navigation_crosses_column_page_boundary(
    quiet_listbox_io,
):
    lb = _build_lazy_cursor_listbox()

    assert lb.onkey("KEY_DOWN") is True
    assert lb.onkey("KEY_DOWN") is True
    assert lb.onkey("KEY_DOWN") is True
    assert lb.currentindex == 3
    assert lb.onkey("KEY_DOWN") is True

    assert lb.curpage == 1
    assert lb.currentindex == 0
    assert lb.currentitem.content == "item 4"
