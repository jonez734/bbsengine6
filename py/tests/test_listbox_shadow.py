"""Listbox border and drop-shadow rendering options."""

import argparse
from unittest.mock import patch

import pytest
from bbsengine6 import listbox as listbox_module
from bbsengine6.io.echo import _default_runtime_vars
from bbsengine6.listbox import Listbox, ListboxItem

pytestmark = pytest.mark.unit


def _render(*, drawborder=True, drawshadow=False, shadow_offset=(-1, 1), color="#123456"):
    args = argparse.Namespace(debug=False)
    rendered = []
    with patch.object(listbox_module.io, "terminal") as terminal, \
            patch.object(listbox_module.io, "echo", side_effect=lambda text="", **kwargs: rendered.append(text)), \
            patch.object(listbox_module.io, "setvar"), \
            patch.object(listbox_module.io, "getvar", return_value=color):
        terminal.width.return_value = 80
        terminal.height.return_value = 25
        widget = Listbox(
            args,
            title="Test list",
            items=[ListboxItem(content="one")],
            drawborder=drawborder,
            drawshadow=drawshadow,
            shadow_offset=shadow_offset,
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
    assert not any("{rgb:bg,#123456}" in line for line in rendered)


def test_left_bottom_shadow_uses_configured_color():
    _widget, rendered = _render(drawshadow=True, color="#445566")

    assert any("{rgb:bg,#445566}" in line for line in rendered)
    # Left shadow is prefixed to rows; bottom shadow is emitted as the last row.
    assert "{rgb:bg,#445566}" in rendered[0]
    assert "{rgb:bg,#445566}" in rendered[-1]


def test_shadow_is_independent_of_border():
    widget, rendered = _render(drawborder=False, drawshadow=True)

    assert widget.drawborder is False
    assert widget.drawshadow is True
    assert not any("{ulcorner}" in line or "{vline}" in line for line in rendered)
    assert any("{rgb:bg,#123456}" in line for line in rendered)


def test_configurable_right_top_shadow_offset():
    _widget, rendered = _render(drawshadow=True, shadow_offset=(1, -1))

    # Top shadow is first; right-side shadows appear after the row frame.
    assert "{rgb:bg,#123456}" in rendered[0]
    assert any(line.endswith("{/all}") and "{rgb:bg,#123456}" in line for line in rendered)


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
