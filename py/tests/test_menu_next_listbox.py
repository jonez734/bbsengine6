"""Listbox mode adapts menu_next options to the shared BBS Listbox."""

import argparse

import pytest
from bbsengine6.listbox import ListboxResult
from bbsengine6.menu_next import Choice, MenuOption, read_menu

pytestmark = pytest.mark.unit


class ScriptedListbox:
    result = None
    instances = []

    def __init__(self, args, *, title, items, custom_keys, drawborder=True, drawshadow=False,
                 shadow_offset=(-1, 1)):
        self.args = args
        self.title = title
        self.items = items
        self.custom_keys = custom_keys
        self.drawborder = drawborder
        self.drawshadow = drawshadow
        self.shadow_offset = shadow_offset
        self.instances.append(self)

    def run(self, prompt):
        self.prompt = prompt
        result = type(self).result
        return result(self) if callable(result) else result


@pytest.fixture(autouse=True)
def reset_listbox(monkeypatch):
    ScriptedListbox.instances = []
    ScriptedListbox.result = None
    monkeypatch.setattr("bbsengine6.listbox.Listbox", ScriptedListbox)


def test_listbox_selection_dispatches_action_and_returns_choice():
    state = object()
    args = object()
    spec = [MenuOption("L", "Load", action=lambda selected: selected is state)]
    ScriptedListbox.result = lambda listbox: ListboxResult("selected", listbox.items[0])

    choice = read_menu(
        "Choose: ", spec, state=state, mode="listbox", listbox_args=args, listbox_title="Ship"
    )

    instance = ScriptedListbox.instances[0]
    assert choice == Choice("L", result=True)
    assert instance.args is args
    assert instance.title == "Ship"
    assert instance.prompt == "Choose: "
    assert [item.content for item in instance.items] == ["[L] Load"]
    assert instance.drawborder is True
    assert instance.drawshadow is False
    assert instance.shadow_offset == (-1, 1)


def test_listbox_display_flags_are_forwarded():
    spec = [MenuOption("L", "Load")]
    ScriptedListbox.result = lambda listbox: ListboxResult("selected", listbox.items[0])

    read_menu(
        "Choose: ",
        spec,
        mode="listbox",
        drawborder=False,
        drawshadow=True,
        shadow_offset=(1, -1),
    )

    instance = ScriptedListbox.instances[0]
    assert instance.drawborder is False
    assert instance.drawshadow is True
    assert instance.shadow_offset == (1, -1)


def test_one_letter_alias_shortcut_selects_the_canonical_option():
    exited = []
    spec = [MenuOption("X", "Exit", aliases=("Q",), action=lambda _state: exited.append(True))]
    ScriptedListbox.result = lambda listbox: listbox.custom_keys["q"]()

    choice = read_menu("Choose: ", spec, mode="listbox")

    assert choice == Choice("X")
    assert exited == [True]


def test_escape_uses_the_declared_default_option():
    spec = [MenuOption("L", "Load"), MenuOption("X", "Exit", aliases=("Q",))]
    ScriptedListbox.result = ListboxResult("cancelled")

    choice = read_menu("Choose: ", spec, mode="listbox", default="Q")

    assert choice == Choice("X")


def test_escape_without_a_default_returns_empty_choice():
    spec = [MenuOption("L", "Load")]
    ScriptedListbox.result = ListboxResult("cancelled")

    assert read_menu("Choose: ", spec, mode="listbox") == Choice("")


def test_callable_help_binds_f1_and_question_mark_without_a_menu_row():
    calls = []

    def show_help():
        calls.append("help")

    spec = [MenuOption("L", "Load")]
    ScriptedListbox.result = ListboxResult("cancelled")

    read_menu("Choose: ", spec, mode="listbox", help=show_help)

    listbox = ScriptedListbox.instances[0]
    assert [item.content for item in listbox.items] == ["[L] Load"]
    assert "KEY_F1" in listbox.custom_keys
    assert "?" in listbox.custom_keys
    assert listbox.custom_keys["KEY_F1"]().status == "redraw"
    assert listbox.custom_keys["?"]().status == "redraw"
    assert calls == ["help", "help"]


def test_hidden_options_are_not_added_to_the_listbox():
    spec = [
        MenuOption("O", "Office", sysop_only=True),
        MenuOption("X", "Exit"),
    ]
    ScriptedListbox.result = lambda listbox: ListboxResult("selected", listbox.items[0])

    read_menu("Choose: ", spec, mode="listbox", state=type("Player", (), {"is_sysop": False})())

    assert [item.pk for item in ScriptedListbox.instances[0].items] == ["X"]


def test_listbox_rejects_options_that_require_parser_arguments():
    spec = [MenuOption("C", "Command", parser=argparse.ArgumentParser())]

    with pytest.raises(ValueError, match="does not support parsers or subcommands"):
        read_menu("Choose: ", spec, mode="listbox")
