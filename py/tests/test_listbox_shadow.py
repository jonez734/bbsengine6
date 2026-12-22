"""Listbox border and drop-shadow rendering options."""

import argparse
from unittest.mock import patch

import pytest

from bbsengine6 import listbox as listbox_module
from bbsengine6.io.echo import _default_runtime_vars, rendered_length
from bbsengine6.listbox import Listbox, ListboxItem

pytestmark = pytest.mark.unit


def _render(
    *,
    drawborder=True,
    drawshadow=False,
    shadow_offset=(-1, 1),
    color="#123456",
    outer_color="",
    outside_color="",
    outerpadding=1,
    title="Test list",
    columns=1,
):
    args = argparse.Namespace(debug=False)
    rendered = []

    def getvar(name, default=None):
        if name == "shadowcolor":
            return color
        if name == "listbox.outercolor":
            return outer_color
        if name == "listbox.outsidecolor":
            return outside_color
        return default

    with patch.object(listbox_module.io, "terminal") as terminal, \
            patch.object(listbox_module.io, "echo", side_effect=lambda text="", **kwargs: rendered.append(text)), \
            patch.object(listbox_module.io, "setvar"), \
            patch.object(listbox_module.io, "getvar", side_effect=getvar):
        terminal.width.return_value = 80
        terminal.height.return_value = 25
        widget = Listbox(
            args,
            title=title,
            items=[ListboxItem(content="one"), ListboxItem(content="two")],
            itemsperpage=2,
            drawborder=drawborder,
            drawshadow=drawshadow,
            shadow_offset=shadow_offset,
            columns=columns,
            outerpadding=outerpadding,
        )
        widget._display()
    return widget, rendered


def test_shadowcolor_echovar_defaults_to_black():
    assert _default_runtime_vars()["shadowcolor"] == "#000000"


def test_default_keeps_border_without_shadow():
    widget, rendered = _render()

    assert widget.drawborder is True
    assert widget.drawshadow is False
    assert any("{ulcorner}" in line for line in rendered)
    assert not any("{solidblock}" in line for line in rendered)


def test_left_bottom_shadow_uses_configured_color():
    _widget, rendered = _render(drawshadow=True, color="#445566")

    assert any("{rgb:fg,#445566}{inverse}" in line for line in rendered)
    # The upper-left shadow cell is clear; left shadow begins on the next row.
    assert "{rgb:fg,#445566}{inverse}" not in rendered[0]
    assert "{rgb:fg,#445566}{inverse}" in rendered[1]
    assert "{rgb:fg,#445566}{inverse}" in rendered[-1]


def test_shadowcolor_accepts_echo_color_tokens():
    _widget, rendered = _render(drawshadow=True, color="{darkgreen}")

    assert any("{darkgreen}{inverse}" in line for line in rendered)


@pytest.mark.parametrize(
    ("drawborder", "title", "columns"),
    [
        (True, "Test list", 1),
        (True, "", 1),
        (False, "Test list", 1),
        (False, "", 1),
        (False, "", 2),
    ],
)
def test_left_bottom_shadow_skips_only_the_top_left_cell(drawborder, title, columns):
    _widget, rendered = _render(
        drawshadow=True,
        drawborder=drawborder,
        title=title,
        columns=columns,
    )
    shadow = "{rgb:fg,#123456}{inverse}"

    assert shadow not in rendered[0]
    assert shadow in rendered[1]


@pytest.mark.parametrize(
    "offset",
    [
        (-1, 1),
        (-1, -1),
        (1, 1),
        (1, -1),
        (-1, 0),
        (1, 0),
        (0, -1),
        (0, 1),
    ],
)
def test_frame_remains_complete_for_shadow_offsets(offset):
    _widget, rendered = _render(
        drawshadow=True,
        shadow_offset=offset,
        title="Test list",
    )
    top_border = [line for line in rendered if "{ulcorner}" in line or "{urcorner}" in line]
    bottom_border = [line for line in rendered if "{llcorner}" in line or "{lrcorner}" in line]
    item_line = next(line for line in rendered if "one" in line)
    title_line = next(line for line in rendered if "Test list" in line)
    middle_border = next(line for line in rendered if "{rtee}" in line or "{ltee}" in line)

    assert any("{ulcorner}" in line for line in top_border)
    assert any("{urcorner}" in line for line in top_border)
    assert any("{llcorner}" in line for line in bottom_border)
    assert any("{lrcorner}" in line for line in bottom_border)
    assert item_line.count("{vline}") == 2
    assert title_line.count("{vline}") == 2
    assert "{rtee}" in middle_border
    assert "{ltee}" in middle_border


def test_shadow_disabled_keeps_all_frame_edges():
    _widget, rendered = _render(drawshadow=False, title="Test list")
    top_border = next(line for line in rendered if "{ulcorner}" in line)
    bottom_border = next(line for line in rendered if "{llcorner}" in line)
    item_line = next(line for line in rendered if "one" in line)

    assert "{urcorner}" in top_border
    assert "{lrcorner}" in bottom_border
    assert item_line.count("{vline}") == 2


@pytest.mark.parametrize("drawborder", [True, False])
def test_bottom_shadow_tracks_frame_width_with_left_offset(drawborder):
    widget, rendered = _render(drawshadow=True, drawborder=drawborder)
    menu_width = (
        widget.contentwidth
        + 2 * widget.innerpadding
        + (2 if drawborder else 0)
    )

    assert rendered_length(rendered[-1]) == menu_width + 1


def test_borderless_no_shadow_no_outer_fills_full_terminal_width():
    widget, rendered = _render(
        drawborder=False,
        drawshadow=False,
        title="",
    )
    item_rows = [line for line in rendered if "one" in line or "two" in line]

    assert widget.contentwidth == 80 - 2 * widget.innerpadding
    assert len(item_rows) == 2
    assert all(rendered_length(line) == 80 for line in item_rows)


@pytest.mark.parametrize("columns", [1, 2])
def test_left_shadow_gap_is_preserved_when_selection_repaints(columns):
    widget, _rendered = _render(
        drawshadow=True,
        drawborder=False,
        title="",
        columns=columns,
    )
    rendered = []

    def getvar(name, default=None):
        if name == "shadowcolor":
            return "#123456"
        return default

    with patch.object(listbox_module.io, "echo", side_effect=lambda text="", **kwargs: rendered.append(text)), \
            patch.object(listbox_module.io, "setvar"), \
            patch.object(listbox_module.io, "getvar", side_effect=getvar):
        widget._handle_key_down()

    content_rows = [line for line in rendered if "one" in line or "two" in line]
    assert len(content_rows) == 2
    assert "{rgb:fg,#123456}{inverse}" not in content_rows[0]
    assert "{rgb:fg,#123456}{inverse}" in content_rows[1]


def test_shadow_is_independent_of_border():
    widget, rendered = _render(drawborder=False, drawshadow=True)

    assert widget.drawborder is False
    assert widget.drawshadow is True
    assert not any("{ulcorner}" in line or "{vline}" in line for line in rendered)
    assert any("{rgb:fg,#123456}{inverse}" in line for line in rendered)


def test_configurable_right_top_shadow_offset():
    _widget, rendered = _render(drawshadow=True, shadow_offset=(1, -1))

    # Top shadow is first; right-side shadows appear after the row frame.
    assert "{rgb:fg,#123456}{inverse}" in rendered[0]
    assert any(line.endswith("{/all}") and "{rgb:fg,#123456}{inverse}" in line for line in rendered)


def test_left_top_shadow_offset_still_draws_top_left_cell():
    _widget, rendered = _render(drawshadow=True, shadow_offset=(-1, -1))

    assert "{rgb:fg,#123456}{inverse}" in rendered[0]
    assert "{rgb:fg,#123456}{inverse}" in rendered[1]


def test_positive_x_shadow_gap_uses_outercolor():
    _widget, rendered = _render(
        drawshadow=True,
        shadow_offset=(1, -1),
        outer_color="{bgmagenta}",
        outside_color="{bgblue}",
        outerpadding=1,
    )
    top_shadow = rendered[1]

    assert "{bgblue}" not in top_shadow
    assert top_shadow.index("{bgmagenta}") < top_shadow.index(
        "{rgb:fg,#123456}{inverse}"
    )
    assert top_shadow.index("{rgb:fg,#123456}{inverse}") < top_shadow.rindex(
        "{bgmagenta}"
    )


def test_lower_right_shadow_gap_uses_outercolor():
    _widget, rendered = _render(
        drawshadow=True,
        shadow_offset=(-1, 1),
        outer_color="{bgmagenta}",
        outside_color="{bgblue}",
        outerpadding=1,
    )
    lower_shadow = rendered[-2]

    assert "{bgblue}" not in lower_shadow
    assert lower_shadow.index("{rgb:fg,#123456}{inverse}") < lower_shadow.rindex(
        "{bgmagenta}"
    )


def test_shadow_reserves_terminal_height_for_prompt():
    args = argparse.Namespace(debug=False)
    with patch.object(listbox_module.io, "terminal") as terminal:
        terminal.width.return_value = 80
        terminal.height.return_value = 8
        widget = Listbox(
            args,
            title="Test list",
            items=[ListboxItem(content=str(i)) for i in range(20)],
            itemsperpage=20,
            drawshadow=True,
        )

    assert widget.itemsperpage == 2
