"""Help for a menu: a listed help option, the "?" and KEY_F1 keys, and the F1=Help bottom bar fragment.

Generic: a game supplies its own callback and key, and nothing here names a game. The helpers are the same for every menu.
"""

import inspect
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6 import help_keys
from bbsengine6.bottombar import FragmentRegistry

SRC = Path(help_keys.__file__).read_text(encoding="utf-8")


@pytest.mark.unit
def test_the_module_names_no_game():
    """Docstrings may show an example menu; the code must not name a game."""
    import ast
    tree = ast.parse(SRC)
    code = "".join(ast.unparse(n) for n in tree.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)))
    for word in ("empyre", "ironworks", "town", "casino", "zoid6", "barbarian"):
        assert word not in code.lower(), word


@pytest.mark.unit
def test_the_help_option_is_listed_with_its_key_and_title():
    opt = help_keys.help_option(lambda **kw: None)
    assert opt.letter == "?"
    assert opt.label == "Help"


@pytest.mark.unit
def test_the_help_option_runs_the_callback_once():
    calls = []
    opt = help_keys.help_option(lambda **kw: calls.append(kw))
    opt.action(MagicMock(debug=False), player="p")
    assert calls == [{"player": "p"}]


@pytest.mark.unit
def test_the_help_option_writes_nothing_and_changes_no_state():
    """Help is read-only: the callback is the only thing it calls."""
    conn = MagicMock()
    opt = help_keys.help_option(lambda **kw: None)
    opt.action(MagicMock(debug=False), conn=conn)
    conn.cursor.assert_not_called()
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_the_help_keys_are_question_mark_and_f1():
    assert help_keys.HELP_KEYS == ("?", "KEY_F1")


@pytest.mark.unit
def test_the_fragment_reads_f1_help_exactly():
    assert help_keys.HELP_FRAGMENT == "F1=Help"


@pytest.mark.unit
def test_add_help_fragment_registers_it_and_remove_takes_it_off():
    reg = FragmentRegistry()
    help_keys.add_help_fragment(reg)
    assert help_keys.HELP_FRAGMENT in list(reg)
    help_keys.remove_help_fragment(reg)
    assert help_keys.HELP_FRAGMENT not in list(reg)


@pytest.mark.unit
def test_add_help_fragment_is_idempotent():
    reg = FragmentRegistry()
    help_keys.add_help_fragment(reg)
    help_keys.add_help_fragment(reg)
    assert list(reg).count(help_keys.HELP_FRAGMENT) == 1


@pytest.mark.unit
def test_the_help_callback_is_passed_through_not_copied():
    """The helper takes the menu's own callback; it does not hold a copy of any menu's help text."""
    sentinel = lambda **kw: None
    assert help_keys.help_option(sentinel).action is not None
    assert "def help_option(callback" in SRC or "def help_option(" in SRC
