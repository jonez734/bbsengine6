"""Startup wiring for the listbox appearance demo."""

import argparse
import warnings
from unittest.mock import call, patch

import pytest

import demo_listbox_appearance as demo
from bbsengine6.listbox import ListboxResult


def test_main_uses_current_screen_and_listbox_initializers_without_warnings():
    args = argparse.Namespace(debug=False)

    class FakeListbox:
        def run(self, _prompt):
            return ListboxResult("cancelled")

    fake_listbox = FakeListbox()
    with warnings.catch_warnings(record=True) as caught, \
            patch.object(demo.bottombar, "init") as init_screen, \
            patch.object(demo.listbox, "init") as init_listbox, \
            patch.object(demo, "build_itemheight_listbox", return_value=fake_listbox), \
            patch.object(demo, "build_phonetic_listbox", return_value=fake_listbox), \
            patch.object(demo, "_show_appearance_variant"), \
            patch.object(demo.io, "setvar") as setvar, \
            patch.object(demo.io, "echo"):
        warnings.simplefilter("always")
        demo.main(args)

    init_screen.assert_called_once_with(args)
    init_listbox.assert_called_once_with()
    assert setvar.call_args_list[:2] == [
        call("listbox.outercolor", "{green}"),
        call("shadowcolor", "{darkgreen}"),
    ]
    assert not [warning for warning in caught if issubclass(warning.category, DeprecationWarning)]


@pytest.mark.parametrize(
    ("terminal_width", "expected_columns", "expected_rows"),
    [(48, 3, 9), (80, 5, 6), (120, 7, 4)],
)
def test_phonetic_listbox_sizing_tracks_live_terminal_width(
    terminal_width, expected_columns, expected_rows
):
    args = argparse.Namespace(debug=False)
    with patch.object(demo.io, "terminal") as terminal:
        terminal.width.return_value = terminal_width
        terminal.height.return_value = 25
        widget = demo.build_phonetic_listbox(args)

    assert widget.columns == expected_columns
    assert widget.itemsperpage == expected_rows
    assert len(widget.items) == len(demo.PHONETIC_ALPHABET) == 26


def test_itemheight2_demo_renders_both_rows_for_each_item():
    args = argparse.Namespace(debug=False)
    with patch.object(demo.io, "terminal") as terminal:
        terminal.width.return_value = 80
        terminal.height.return_value = 25
        widget = demo.build_itemheight_listbox(args)

    assert widget.itemheight == 2
    assert len(widget.items) == 4
    rendered = []
    labels = [
        "Alfa",
        "NATO code word: A",
        "Bravo",
        "NATO code word: B",
        "Charlie",
        "NATO code word: C",
        "Delta",
        "NATO code word: D",
    ]

    def getvar(name, default=None):
        if name == "shadowcolor":
            return "#555555"
        return default

    with patch.object(demo.io, "echo", side_effect=lambda text="", **kwargs: rendered.append(text)), \
            patch.object(demo.io, "setvar"), \
            patch.object(demo.io, "getvar", side_effect=getvar):
        widget._display()

    content_rows = [line for line in rendered if any(label in line for label in labels)]
    assert len(content_rows) == 8
    assert all(any(label in line for line in content_rows) for label in labels)
