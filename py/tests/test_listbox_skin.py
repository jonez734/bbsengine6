"""Listbox rendering consumes the echo skin variables."""

import argparse
import importlib
from unittest.mock import patch

import pytest

from bbsengine6 import listbox as listbox_module
from bbsengine6.io.echo import rendered_length
from bbsengine6.listbox import Listbox, ListboxItem

pytestmark = pytest.mark.unit


def _render(
    *,
    drawborder=True,
    drawshadow=False,
    title="Test list",
    items=None,
    itemsperpage=2,
    columns=1,
    innerpadding=1,
    shadow_offset=(-1, 1),
    colors=None,
    outerpadding=1,
    itemheight=1,
    width=80,
    height=25,
):
    args = argparse.Namespace(debug=False)
    rendered = []
    colors = colors or {}

    def getvar(name, default=None):
        if name == "shadowcolor":
            return "#123456"
        return colors.get(name, default)

    with patch.object(listbox_module.io, "terminal") as terminal, \
            patch.object(
                listbox_module.io,
                "echo",
                side_effect=lambda text="", **kwargs: rendered.append(text),
            ), \
            patch.object(listbox_module.io, "setvar"), \
            patch.object(listbox_module.io, "getvar", side_effect=getvar):
        terminal.width.return_value = width
        terminal.height.return_value = height
        widget = Listbox(
            args,
            title=title,
            items=items if items is not None else [
                ListboxItem(content="one"),
                ListboxItem(content="two"),
            ],
            itemsperpage=itemsperpage,
            columns=columns,
            innerpadding=innerpadding,
            outerpadding=outerpadding,
            itemheight=itemheight,
            drawborder=drawborder,
            drawshadow=drawshadow,
            shadow_offset=shadow_offset,
        )
        widget._display()
    return widget, rendered


def test_listbox_echo_skin_defines_colors_and_empty_space_defaults():
    skin = importlib.import_module("bbsengine6.io.echo")._skin

    assert skin["listbox.boxcolor"] == "{darkgreen}"
    assert skin["listbox.titlecolor"] == "{inverse}"
    assert skin["listbox.item.normal"] == "{white}"
    assert skin["listbox.item.highlighted"] == "{listbox.item.normal}{inverse}"
    assert skin["listbox.item.disabled"] == "{darkgray}"
    assert skin["listbox.outercolor"] == ""
    assert skin["listbox.outsidecolor"] == ""
    assert skin["listbox.insidecolor"] == ""
    assert skin["listbox.bgcolor"] == ""


def test_listbox_init_does_not_overwrite_echo_skin_or_caller_overrides():
    with patch.object(listbox_module.io, "setvar") as setvar:
        listbox_module.init()

    setvar.assert_not_called()


def test_outsidecolor_paints_exterior_spaces_but_not_shadow_or_border():
    _widget, rendered = _render(
        drawshadow=True,
        colors={"listbox.outsidecolor": "{bgblue}"},
    )
    top_border = next(line for line in rendered if "{ulcorner}" in line)
    title_row = next(line for line in rendered if "{listbox.titlecolor}" in line)
    divider_row = next(line for line in rendered if "{rtee}" in line)

    assert top_border.startswith("{bgblue} ")
    assert title_row.count("{vline}") == 2
    assert "{rgb:fg,#123456}{inverse}" in title_row
    assert "{bgblue}" not in title_row
    assert "{rgb:fg,#123456}{inverse}" in divider_row
    assert "{bgblue}" not in divider_row
    assert "{bgblue}" in rendered[-1]


def test_insidecolor_paints_title_gaps_and_blank_rows_not_item_cells():
    _widget, rendered = _render(
        items=[ListboxItem(content="one"), ListboxItem(content="two")],
        itemsperpage=3,
        colors={"listbox.insidecolor": "{bggray}"},
    )

    title_line = rendered[1]
    highlighted_line = next(line for line in rendered if "one" in line)
    normal_line = next(line for line in rendered if "two" in line)
    blank_line = next(
        line
        for index, line in enumerate(rendered)
        if index > rendered.index(normal_line)
        and "listbox.boxcolor}{vline}" in line
        and "one" not in line
        and "two" not in line
    )

    assert "{bggray}" in title_line
    assert "{bggray}" not in highlighted_line
    assert "{bggray}" not in normal_line
    assert "{bggray}" in blank_line


def test_insidecolor_takes_precedence_and_bgcolor_remains_a_fallback():
    _widget, explicit = _render(
        items=[ListboxItem(content="one")],
        itemsperpage=2,
        colors={
            "listbox.insidecolor": "{bgblue}",
            "listbox.bgcolor": "{bgred}",
        },
    )
    _widget, legacy = _render(
        items=[ListboxItem(content="one")],
        itemsperpage=2,
        colors={"listbox.bgcolor": "{bgred}"},
    )
    explicit_blank = explicit[-2]
    legacy_blank = legacy[-2]

    assert "{bgblue}" in explicit_blank
    assert "{bgred}" not in explicit_blank
    assert "{bgred}" in legacy_blank


def test_insidecolor_paints_multicolumn_gutters_not_item_cells():
    _widget, rendered = _render(
        columns=2,
        items=[ListboxItem(content="one"), ListboxItem(content="two")],
        itemsperpage=2,
        drawborder=False,
        title="",
        colors={"listbox.insidecolor": "{bggray}"},
    )
    item_row = next(line for line in rendered if "one" in line)
    item_start = item_row.index("{listbox.item.highlighted}")
    item_end = item_row.index("{/all}", item_start)

    assert "{bggray}" in item_row[:item_start]
    assert "{listbox.item.highlighted}one" in item_row[item_start:item_end]
    assert "{bggray}" not in item_row[item_start:item_end]
    assert "{bggray}" in item_row[item_end:]


def test_outerpadding_is_disabled_when_outercolor_is_empty():
    widget, rendered = _render(outerpadding=2)

    assert widget.outerpadding == 0
    assert widget.contentwidth == 74
    assert widget.totalwidth == 80
    assert not any("{bgmagenta}" in line for line in rendered)


@pytest.mark.parametrize("drawborder", [True, False])
def test_outerpadding_surrounds_widget_and_shadow_with_configured_width(drawborder):
    widget, rendered = _render(
        drawshadow=True,
        drawborder=drawborder,
        outerpadding=2,
        colors={
            "listbox.outercolor": "{bgmagenta}",
            "listbox.outsidecolor": "{bgblue}",
        },
    )
    padding_row = f"{{bgmagenta}}{'{solidblock}' * 80}{{/all}}"
    shadowed_row = next(
        line
        for line in rendered
        if "{rgb:fg,#123456}{inverse}" in line and "{bgmagenta}" in line
    )

    assert widget.outerpadding == 2
    assert widget.contentwidth == (71 if drawborder else 73)
    assert widget.totalwidth == 80
    assert rendered[:2] == [padding_row, padding_row]
    assert rendered[-2:] == [padding_row, padding_row]
    assert shadowed_row.index("{bgmagenta}") < shadowed_row.index(
        "{rgb:fg,#123456}{inverse}"
    )
    assert "{bgblue}" not in shadowed_row
    assert shadowed_row.index("{rgb:fg,#123456}{inverse}") < shadowed_row.rindex(
        "{bgmagenta}"
    )


@pytest.mark.parametrize("drawborder", [True, False])
def test_outerpadding_surrounds_widget_without_a_shadow(drawborder):
    widget, rendered = _render(
        drawshadow=False,
        drawborder=drawborder,
        outerpadding=1,
        colors={"listbox.outercolor": "{bgmagenta}"},
    )

    assert widget.outerpadding == 1
    expected_outer = f"{{bgmagenta}}{'{solidblock}' * 80}{{/all}}"
    assert rendered[0] == expected_outer
    assert rendered[-1] == expected_outer
    assert not any("{rgb:fg,#123456}{inverse}" in line for line in rendered)
    if drawborder:
        assert rendered[1].startswith(
            "{bgmagenta}{solidblock}{/all}{listbox.boxcolor}{ulcorner}"
        )


@pytest.mark.parametrize("drawshadow", [False, True])
def test_borderless_highlight_resets_before_outercolor(drawshadow):
    _widget, rendered = _render(
        drawborder=False,
        drawshadow=drawshadow,
        outerpadding=1,
        title="",
        colors={"listbox.outercolor": "{bgmagenta}"},
    )
    item_row = next(line for line in rendered if "one" in line)

    assert "{cic}one" in item_row
    assert "{/all} {bgmagenta}{solidblock}{/all}" in item_row


@pytest.mark.parametrize("innerpadding", [0, 1, 3])
def test_innerpadding_controls_spacing_inside_frame(innerpadding):
    widget, rendered = _render(
        drawshadow=False,
        drawborder=True,
        innerpadding=innerpadding,
        outerpadding=0,
        items=[ListboxItem(content="one")],
        itemsperpage=1,
    )
    item_row = next(line for line in rendered if "one" in line)
    left_border = "{listbox.boxcolor}{vline}"
    left_border_end = item_row.index(left_border) + len(left_border)
    right_suffix = " " * innerpadding + "{/all}{listbox.boxcolor}{vline}{/all}"

    assert widget.innerpadding == innerpadding
    assert widget.contentwidth == 80 - 4 - 2 * innerpadding
    assert item_row[left_border_end : left_border_end + innerpadding] == " " * innerpadding
    assert item_row.index("{cic}one") - left_border_end == innerpadding
    assert item_row.endswith(right_suffix)
    assert widget.hline == f"{{hline:{widget.contentwidth + 2 * innerpadding}}}"


@pytest.mark.parametrize("innerpadding", [0, 1, 3])
def test_innerpadding_is_handled_when_border_is_disabled(innerpadding):
    widget, rendered = _render(
        drawborder=False,
        drawshadow=False,
        innerpadding=innerpadding,
        outerpadding=0,
        title="",
        items=[ListboxItem(content="one")],
        itemsperpage=1,
    )
    item_row = next(line for line in rendered if "one" in line)

    assert widget.innerpadding == innerpadding
    assert widget.contentwidth == 80 - 2 * innerpadding
    assert item_row.startswith(" " * innerpadding + "{cic}one")
    assert rendered_length(item_row) == 80


@pytest.mark.parametrize("innerpadding", [-1, True, 1.5])
def test_innerpadding_requires_a_nonnegative_integer(innerpadding):
    with pytest.raises(ValueError, match="innerpadding must be a nonnegative integer"):
        _render(innerpadding=innerpadding)


def test_outerpadding_surrounds_top_right_shadow():
    widget, rendered = _render(
        drawshadow=True,
        shadow_offset=(1, -1),
        outerpadding=1,
        colors={"listbox.outercolor": "{bgmagenta}"},
    )
    top_shadow = rendered[1]

    assert widget.outerpadding == 1
    expected_outer = f"{{bgmagenta}}{'{solidblock}' * 80}{{/all}}"
    assert rendered[0] == expected_outer
    assert top_shadow.index("{bgmagenta}") < top_shadow.index("{rgb:fg,#123456}{inverse}")
    assert top_shadow.index("{rgb:fg,#123456}{inverse}") < top_shadow.rindex("{bgmagenta}")
    assert rendered[-1] == expected_outer


def test_border_outerpadding_and_shadow_work_for_right_bottom_offset():
    widget, rendered = _render(
        drawshadow=True,
        shadow_offset=(1, 1),
        outerpadding=1,
        colors={"listbox.outercolor": "{bgmagenta}"},
    )
    shadow = "{rgb:fg,#123456}{inverse}"

    assert widget.outerpadding == 1
    assert any("{ulcorner}" in line for line in rendered)
    assert any("{urcorner}" in line for line in rendered)
    assert any("{llcorner}" in line for line in rendered)
    assert any("{lrcorner}" in line for line in rendered)
    assert any(shadow in line and "Test list" in line for line in rendered)
    assert shadow in rendered[-2]
    assert "{bgmagenta}" in rendered[-2]
    assert rendered[-1] == f"{{bgmagenta}}{'{solidblock}' * 80}{{/all}}"


def test_default_shadow_offset_gaps_use_outercolor():
    _widget, rendered = _render(
        drawshadow=True,
        outerpadding=1,
        colors={
            "listbox.outercolor": "{bgmagenta}",
            "listbox.outsidecolor": "{bgblue}",
        },
    )
    top_left_row = rendered[1]
    bottom_border = next(line for line in rendered if "{llcorner}" in line)

    assert top_left_row.count("{bgmagenta}") >= 2
    assert "{bgblue}" not in top_left_row
    assert bottom_border.endswith("{bgmagenta}{solidblock}{/all}{/all}")
    lower_shadow = rendered[-2]
    shadow = "{rgb:fg,#123456}{inverse}"
    # One cell is the lower-right offset gap; the second is outerpadding.
    assert lower_shadow.split(shadow, 1)[1].count("{solidblock}") == 2
    assert "{bgblue}" not in lower_shadow


@pytest.mark.parametrize("outerpadding", [-1, True, 1.5])
def test_outerpadding_requires_a_nonnegative_integer(outerpadding):
    with pytest.raises(ValueError, match="outerpadding must be a nonnegative integer"):
        _render(outerpadding=outerpadding)


@pytest.mark.parametrize(
    ("width", "expected_padding", "expected_contentwidth"),
    [(9, 2, 1), (8, 1, 2)],
)
def test_outerpadding_is_clamped_to_narrow_terminal_width(
    width, expected_padding, expected_contentwidth
):
    widget, _rendered = _render(
        width=width,
        outerpadding=3,
        colors={"listbox.outercolor": "{bgmagenta}"},
    )

    assert widget.outerpadding == expected_padding
    assert widget.contentwidth == expected_contentwidth
    assert widget.totalwidth == width


def test_outerpadding_rows_are_reserved_when_fitting_items_to_terminal_height():
    widget, _rendered = _render(
        drawshadow=True,
        outerpadding=1,
        itemheight=2,
        itemsperpage=10,
        height=11,
        title="",
        colors={"listbox.outercolor": "{bgmagenta}"},
    )

    assert widget.itemsperpage == 2
