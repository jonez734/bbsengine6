"""X and Q are always protected in key mode. A caller's protected tuple can add keys, never remove them.

Written before the engine change: each test fails on the current read_menu, which takes the caller's tuple as is.
"""

import pytest

from bbsengine6.menu_next import MenuOption, read_menu


pytestmark = pytest.mark.unit


class Keys:
    def __init__(self, *keys):
        self.keys = list(keys)

    def __call__(self, prompt, options, default="", **kwargs):
        return self.keys.pop(0)


def _exit_spec():
    return (
        MenuOption(letter="B", label="Blackjack", action=lambda a: "bj"),
        MenuOption(letter="X", label="Exit", aliases=("Q",), action=lambda a: "bye"),
    )


def test_a_caller_protecting_only_q_still_gets_x_protected():
    # protected=("Q",) must not drop X: a spec without X is refused.
    spec = (MenuOption(letter="B", label="Blackjack", action=lambda a: "bj"),)
    with pytest.raises(ValueError, match="protected key 'X'"):
        read_menu("p: ", spec, mode="key", protected=("Q",), reader=Keys("B"))


def test_x_cannot_be_given_to_another_option_by_a_caller_protecting_q():
    # X is the exit: an ordinary option may not take it, even when the caller protects only Q.
    spec = (
        MenuOption(letter="X", label="Other", action=lambda a: "x"),
        MenuOption(letter="E", label="Exit", aliases=("Q",), action=lambda a: "bye"),
    )
    with pytest.raises(ValueError, match="must be the exit"):
        read_menu("p: ", spec, mode="key", protected=("Q",), reader=Keys("X"))


def test_q_stays_protected_when_a_caller_passes_its_own_tuple():
    spec = (
        MenuOption(letter="B", label="Blackjack", action=lambda a: "bj"),
        MenuOption(letter="Q", label="Quit", action=lambda a: "q"),
        MenuOption(letter="X", label="Exit", action=lambda a: "bye"),
    )
    with pytest.raises(ValueError, match="protected key"):
        read_menu("p: ", spec, mode="key", protected=("X",), reader=Keys("X"))


def test_a_caller_can_add_a_protected_key_and_x_and_q_stay_protected():
    spec = (
        MenuOption(letter="Z", label="Zed", action=lambda a: "z"),
        MenuOption(letter="X", label="Exit", aliases=("Q",), action=lambda a: "bye"),
    )
    choice = read_menu("p: ", spec, mode="key", protected=("Z",), reader=Keys("Z"))
    assert choice.key == "Z"


@pytest.mark.parametrize("caller", [("X",), ("Q",), ("X", "Q"), ()])
def test_x_is_the_exit_and_q_its_alias_under_any_caller_tuple(caller):
    choice = read_menu("p: ", _exit_spec(), mode="key", protected=caller, reader=Keys("Q"))
    assert choice.key == "X"
    assert choice.result == "bye"
