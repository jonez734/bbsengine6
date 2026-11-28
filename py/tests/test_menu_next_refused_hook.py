"""read_menu reports a refused module through a host hook, so hosts do not repeat the result handling.

An option that carries a module_path and whose module does not run is reported with the reason, through
``refused(module_path, reason)``. The reason comes from the host's ``reason_for(module_path)``. An action that
returns normally is not a refusal, and a host with no hook behaves exactly as before.
"""

import pytest

from bbsengine6.menu_next import MenuOption
from bbsengine6.menu_next.read import read_menu

pytestmark = pytest.mark.unit


class Keys:
    def __init__(self, *keys):
        self.keys = list(keys)

    def __call__(self, prompt, options, default="", **kwargs):
        return self.keys.pop(0)


def _spec(run_result):
    return (
        MenuOption(letter="L", label="List", module_path="maint.listplayers", action=lambda s: run_result),
        MenuOption(letter="X", label="Exit", aliases=("Q",), action=lambda s: "bye"),
    )


def test_a_refused_module_is_reported_with_its_reason():
    seen = []
    read_menu("p: ", _spec(False), mode="key", reader=Keys("L"),
              refused=lambda path, reason: seen.append((path, reason)),
              reason_for=lambda path: "no-access")
    assert seen == [("maint.listplayers", "no-access")]


def test_a_module_that_runs_is_not_reported():
    seen = []
    read_menu("p: ", _spec(True), mode="key", reader=Keys("L"),
              refused=lambda path, reason: seen.append((path, reason)),
              reason_for=lambda path: "no-access")
    assert seen == []


def test_a_host_without_the_hook_behaves_as_before():
    choice = read_menu("p: ", _spec(False), mode="key", reader=Keys("L"))
    assert choice.key == "L"
    assert choice.result is False
