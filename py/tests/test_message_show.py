"""message.show: display a message's template through io.echo, with its template_vars set as runtime variables."""

import importlib

io_echo = importlib.import_module("bbsengine6.io.echo")
from bbsengine6.message import display


class _Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, text, **kwargs):
        # Capture the variable values at the moment echo runs, as the real echo would read them.
        self.calls.append((text, {k: io_echo.getvar(k) for k in ("empyre.attackermoniker", "empyre.targetmoniker")}))


def test_show_sets_the_variables_before_echoing_the_template():
    rec = _Recorder()
    message = {
        "template": "{var:empyre.attackermoniker} is attempting to battle {var:empyre.targetmoniker}",
        "template_vars": {"empyre.attackermoniker": "Ada", "empyre.targetmoniker": "Bob"},
    }
    display.show(message, echo=rec)
    text, seen = rec.calls[0]
    assert text == message["template"]
    assert seen == {"empyre.attackermoniker": "Ada", "empyre.targetmoniker": "Bob"}


def test_show_clears_the_variables_after_echoing():
    message = {"template": "{var:empyre.attackermoniker}", "template_vars": {"empyre.attackermoniker": "Ada"}}
    display.show(message, echo=lambda *a, **k: None)
    assert io_echo.getvar("empyre.attackermoniker") is None


def test_show_restores_a_value_that_was_already_set():
    io_echo.setvar("empyre.attackermoniker", "Earlier")
    try:
        message = {"template": "{var:empyre.attackermoniker}", "template_vars": {"empyre.attackermoniker": "Ada"}}
        display.show(message, echo=lambda *a, **k: None)
        assert io_echo.getvar("empyre.attackermoniker") == "Earlier"
    finally:
        io_echo.setvar("empyre.attackermoniker", None)


def test_show_falls_back_to_content_when_there_is_no_template():
    rec = _Recorder()
    display.show({"content": "plain text", "template": None, "template_vars": None}, echo=rec)
    assert rec.calls[0][0] == "plain text"


def test_show_tolerates_no_variables():
    rec = _Recorder()
    display.show({"template": "hello", "template_vars": {}}, echo=rec)
    assert rec.calls[0][0] == "hello"


def test_show_clears_variables_even_when_echo_raises():
    def boom(*a, **k):
        raise RuntimeError("echo failed")

    message = {"template": "x", "template_vars": {"empyre.attackermoniker": "Ada"}}
    try:
        display.show(message, echo=boom)
    except RuntimeError:
        pass
    assert io_echo.getvar("empyre.attackermoniker") is None
