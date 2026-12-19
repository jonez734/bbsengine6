"""inputstring() input rules: noneok (empty Enter), allowed (characters accepted
while typing and pasting), and filter (whole-buffer regex checked on Enter).
Each case runs on a pty; the keys are written with small delays so each one is
read on its own, as typing is.
"""

import importlib
import os
import threading
import time

import pytest

common = importlib.import_module("bbsengine6.io.common")
inp = importlib.import_module("bbsengine6.io.inputstring")
ii = importlib.import_module("bbsengine6.io.inputinteger")
echo_mod = importlib.import_module("bbsengine6.io.echo")


@pytest.fixture
def term(io_pty, monkeypatch):
    master = io_pty.master
    monkeypatch.setattr(inp, "get_cursor_position", lambda timeout=1.0: (1, 1))
    # The bottom bar's {savecursor} asks echo for the cursor too; answer it the same way.
    monkeypatch.setattr(echo_mod, "get_cursor_position", lambda timeout=1.0: (1, 1))

    def run(writes, call, delay=0.25):
        def feed():
            for piece in writes:
                time.sleep(delay)
                os.write(master, piece)
        threading.Thread(target=feed, daemon=True).start()
        return call()

    yield run


# --- noneok ---------------------------------------------------------------

def test_noneok_default_accepts_empty_enter(term):
    assert term([b"\r"], lambda: inp.inputstring("> ")) == ""


def test_noneok_false_reprompts_on_empty_enter(term):
    # The first Enter is rejected; the text typed after it is the answer.
    assert term([b"\r", b"ab\r"], lambda: inp.inputstring("> ", noneok=False)) == "ab"


# --- allowed --------------------------------------------------------------

def test_allowed_drops_disallowed_typed_characters(term):
    assert term([b"1", b"x", b"2", b"y", b"3", b"\r"],
                lambda: inp.inputstring("> ", allowed="0123456789")) == "123"


def test_allowed_drops_disallowed_pasted_characters(term):
    assert term([b"a1b2c3\r"], lambda: inp.inputstring("> ", allowed="0123456789"),
                delay=0.3) == "123"


def test_allowed_none_accepts_everything(term):
    assert term([b"a1-", b"\r"], lambda: inp.inputstring("> ")) == "a1-"


# --- filter ---------------------------------------------------------------

def test_filter_rejects_then_accepts_after_fix(term):
    # "-" fails the pattern on Enter; backspace and a digit make it valid.
    assert term([b"-", b"\r", b"\x7f", b"5", b"\r"],
                lambda: inp.inputstring("> ", filter=r"^-?\d+$")) == "5"


def test_filter_accepts_matching_value(term):
    assert term([b"-12", b"\r"], lambda: inp.inputstring("> ", filter=r"^-?\d+$")) == "-12"


def test_filter_is_not_applied_while_typing(term):
    # A partial value ("-") must be typeable; only Enter checks the whole buffer.
    assert term([b"-", b"1", b"\r"], lambda: inp.inputstring("> ", filter=r"^-?\d+$")) == "-1"


def test_filter_requires_the_entire_buffer_to_match(monkeypatch):
    monkeypatch.setattr(inp, "echo", lambda *_args, **_kwargs: None)
    result = inp.handle_key_enter(
        "abc123xyz",
        9,
        0,
        80,
        verify=None,
        args=None,
        prompt="> ",
        mask=None,
        start_row=1,
        start_col=1,
        input_col_start=3,
        noneok=True,
        filter_pattern=r"\d+",
    )
    assert result[3] is False


def test_shared_delete_helper_preserves_beep_policy(monkeypatch):
    calls = []
    monkeypatch.setattr(inp, "echo", lambda *args, **kwargs: calls.append(args))

    assert inp._delete_at_cursor("abc", 1, 0, beep_on_error=False) == ("ac", 1, 0)
    assert inp._delete_at_cursor("abc", 3, 0, beep_on_error=False) == ("abc", 3, 0)
    assert calls == []
    assert inp._delete_at_cursor("abc", 3, 0, beep_on_error=True) == ("abc", 3, 0)
    assert calls == [("{bell}",)]


def test_shared_page_helper_accepts_configured_page_size():
    assert inp._move_page(
        "0123456789", 7, 5, 4, pagesize=3, forward=False
    ) == ("0123456789", 4, 4)
    assert inp._move_page(
        "0123456789", 3, 0, 4, pagesize=3, forward=True
    ) == ("0123456789", 6, 3)


# --- inputinteger uses both -----------------------------------------------

def test_inputinteger_drops_letters(term):
    assert term([b"4", b"a", b"2", b"b", b"\r"], lambda: ii.inputinteger("n> ")) == 42


def test_inputinteger_rejects_leading_zero_then_accepts(term):
    assert term([b"007", b"\r", b"\x7f", b"\x7f", b"\x7f", b"42", b"\r"],
                lambda: ii.inputinteger("n> ")) == 42


def test_inputinteger_accepts_documented_trailing_comma(term):
    assert term([b"12,", b"\r"], lambda: ii.inputinteger("n> ")) == 12
