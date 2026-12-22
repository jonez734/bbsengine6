import importlib
from unittest.mock import patch

import pytest

getch_module = importlib.import_module("bbsengine6.io.getch")
inputchoice = importlib.import_module("bbsengine6.io.inputchoice")
inputstring = importlib.import_module("bbsengine6.io.inputstring")


@pytest.mark.unit
def test_direct_getch_dispatches_f2_in_foreground_and_consumes_it():
    called = []
    with getch_module.use_message_key_handler(lambda: called.append("opened")):
        with patch.object(getch_module, "_getch_core", return_value="KEY_F2"):
            result = getch_module.getch_str()
    assert result is None
    assert called == ["opened"]


@pytest.mark.unit
def test_prompt_can_dispatch_f2_and_redraw_without_its_legacy_callback(monkeypatch):
    called = []
    local_called = []
    redraws = []
    monkeypatch.setattr(inputchoice, "echo", lambda *a, **k: None)
    monkeypatch.setattr(inputchoice, "_choice_origin", lambda *a, **k: (1, 1))
    monkeypatch.setattr(inputchoice, "_redraw_prompt", lambda *a, **k: redraws.append(True))
    keys = iter(["KEY_F2", "Y"])
    monkeypatch.setattr(inputchoice, "getch", lambda **kw: next(keys))

    with getch_module.use_message_key_handler(lambda: called.append("opened")):
        result = inputchoice.inputchoice(
            "choice? ",
            "YN",
            f2_handler=lambda **kw: local_called.append(True),
        )

    assert result == "Y"
    assert called == ["opened"]
    assert local_called == []
    assert redraws


@pytest.mark.unit
def test_f2_dispatch_can_be_suspended_inside_the_inbox():
    called = []
    with getch_module.use_message_key_handler(lambda: called.append("opened")):
        with getch_module.suspend_message_key_handler():
            assert getch_module.dispatch_global_message_key() is False
        assert getch_module.dispatch_global_message_key() is True
    assert called == ["opened"]


@pytest.mark.unit
def test_inputstring_global_f2_precedes_local_handler_and_resumes_input(monkeypatch):
    called = []
    local_called = []
    keys = iter(["KEY_F2", "KEY_ENTER"])
    monkeypatch.setattr(inputstring, "getch", lambda **kw: next(keys))
    monkeypatch.setattr(inputstring, "begin_raw_session", lambda: None)
    monkeypatch.setattr(inputstring, "end_raw_session", lambda: None)
    monkeypatch.setattr(inputstring, "mouse_state_push", lambda: None)
    monkeypatch.setattr(inputstring, "mouse_state_pop", lambda _state: None)
    monkeypatch.setattr(inputstring, "bracketed_paste_on", lambda: False)
    monkeypatch.setattr(inputstring, "bracketed_paste_off", lambda _state: None)
    monkeypatch.setattr(inputstring, "_cursor_origin_or_default", lambda: (1, 1))
    monkeypatch.setattr(inputstring, "_start_field_here", lambda *a, **k: (1, 1, 40))
    monkeypatch.setattr(inputstring, "_show_mode", lambda *a, **k: None)
    monkeypatch.setattr(inputstring, "_hide_mode", lambda *a, **k: None)
    monkeypatch.setattr(inputstring, "_hide_accept_hint", lambda *a, **k: None)
    monkeypatch.setattr(inputstring, "_take_paste_burst", lambda **kw: None)
    monkeypatch.setattr(inputstring, "redraw_line", lambda **kw: None)
    monkeypatch.setattr(inputstring, "echo", lambda *a, **kw: None)

    with getch_module.use_message_key_handler(lambda: called.append("opened")):
        value = inputstring.inputstring(
            "name: ",
            function_key_handlers={
                "KEY_F2": lambda *a: local_called.append(True),
            },
            bottombar=False,
            max_width=40,
        )

    assert value == ""
    assert called == ["opened"]
    assert local_called == []
