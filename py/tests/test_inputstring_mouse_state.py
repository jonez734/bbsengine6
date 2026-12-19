"""inputstring() saves the terminal's mouse-reporting state, turns it off while
editing, and restores it on return, exception, and no-reply fallback.

A pty stands in for the terminal. A background thread plays the terminal:
it answers DECRQM queries (CSI ? mode $ p) and records every mode set/reset
(CSI ? mode h / l).
"""

import importlib
import os
import re
import threading
import time
import termios

import pytest

common = importlib.import_module("bbsengine6.io.common")
inp = importlib.import_module("bbsengine6.io.inputstring")
echo_mod = importlib.import_module("bbsengine6.io.echo")

QUERY_RE = re.compile(rb"\x1b\[\?(\d+)\$p")
SET_RE = re.compile(rb"\x1b\[\?(\d+)([hl])")


class FakeTerminal:
    """Answers DECRQM from `modes` and records set/reset writes."""

    def __init__(self, master, modes, answer_queries=True):
        self.master = master
        self.modes = dict(modes)  # mode -> bool, current terminal state
        self.answer_queries = answer_queries
        self.log = []  # ("set"|"reset", mode)
        self.queries_seen = []  # every DECRQM mode asked for, in order
        self._stop = threading.Event()
        self._buf = b""
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2)

    def _run(self):
        while not self._stop.is_set():
            try:
                os.set_blocking(self.master, False)
                chunk = os.read(self.master, 4096)
            except (BlockingIOError, OSError):
                time.sleep(0.01)
                continue
            if not chunk:
                time.sleep(0.01)
                continue
            self._buf += chunk
            # Consume each request exactly once: answer queries and record set/reset
            # writes in stream order, then drop the bytes that were handled.
            pos = 0
            pattern = re.compile(rb"\x1b\[\?(\d+)(\$p|[hl])")
            for m in pattern.finditer(self._buf):
                pos = m.end()
                mode = int(m.group(1))
                if m.group(2) == b"$p":
                    self.queries_seen.append(mode)
                    if self.answer_queries and mode in self.modes:
                        status = 1 if self.modes[mode] else 2
                        os.write(self.master, f"\x1b[?{mode};{status}$y".encode())
                else:
                    self.modes[mode] = m.group(2) == b"h"
                    self.log.append(("set" if m.group(2) == b"h" else "reset", mode))
            # Keep only an unfinished tail (an incomplete request) for the next read.
            self._buf = self._buf[pos:] if pos else self._buf
            if len(self._buf) > 64:
                self._buf = self._buf[-64:]


MOUSE_MODES_SET = (1000, 1002, 1003, 1006)


def mouse_log(fake):
    """The fake terminal's log, restricted to mouse-reporting modes.

    Bracketed paste (2004) is written by the same prompt but is not mouse state,
    so it is excluded here.
    """
    return [(action, mode) for action, mode in fake.log if mode in MOUSE_MODES_SET]


@pytest.fixture
def terminal(io_pty, monkeypatch):
    master = io_pty.master
    # The fake answers DECRQM, so it stands in for a terminal on the DECRQM list: its DA1 reply
    # is one of the listed replies.
    monkeypatch.setattr(common, "_decrqm_da1_reply", lambda: "\x1b[?61;1;21;22;28c")
    # A pty has no terminal emulator to answer the cursor-position query.
    monkeypatch.setattr(inp, "get_cursor_position", lambda timeout=1.0: (1, 1))
    # The bottom bar's {savecursor} asks echo for the cursor too; answer it the same way.
    monkeypatch.setattr(echo_mod, "get_cursor_position", lambda timeout=1.0: (1, 1))
    saved_flag = common.MOUSE_STATE_MANAGED
    common.MOUSE_STATE_MANAGED = True
    holder = {}

    def make(modes, answer_queries=True):
        fake = FakeTerminal(master, modes, answer_queries=answer_queries)
        fake.start()
        holder["fake"] = fake
        return fake

    yield make
    if "fake" in holder:
        holder["fake"].stop()
    common.MOUSE_STATE_MANAGED = saved_flag


def _feed(master, data: bytes):
    os.write(master, data)


def test_mouse_modes_off_during_input_and_restored_on_return(terminal):
    fake = terminal({1000: True, 1002: True, 1003: False, 1006: True})
    master = fake.master
    threading.Timer(0.3, _feed, args=(master, b"ok\r")).start()
    result = inp.inputstring("> ")
    time.sleep(0.2)
    assert result == "ok"
    # Turned off on entry, then the saved state restored on exit.
    assert ("reset", 1000) in fake.log
    assert ("reset", 1006) in fake.log
    # Modes reported on are restored on. A mode reported off is never touched.
    final = {}
    for action, mode in fake.log:
        final[mode] = action == "set"
    assert final[1000] is True
    assert final[1002] is True
    assert final[1006] is True
    # Every managed mode is reset on entry, including one reported off.
    assert ("reset", 1003) in mouse_log(fake), "a mode reported off is still reset on entry"


def test_mouse_state_restored_when_body_raises(terminal):
    fake = terminal({1000: True, 1002: False, 1003: False, 1006: False})

    def boom(*a, **k):
        raise RuntimeError("simulated failure")

    # Force the body to fail after the push, with no keys needed.
    orig = inp._inputstring_body
    inp._inputstring_body = boom
    try:
        with pytest.raises(RuntimeError):
            inp.inputstring("> ")
    finally:
        inp._inputstring_body = orig
    time.sleep(0.2)
    final = {}
    for action, mode in fake.log:
        final[mode] = action == "set"
    assert final.get(1000) is True, "mouse 1000 must be restored after an exception"


def test_raw_session_ends_if_mouse_setup_raises(terminal, monkeypatch):
    terminal({1000: False, 1002: False, 1003: False, 1006: False})
    ended = []
    original_end = inp.end_raw_session

    def fail_push():
        raise RuntimeError("mouse setup failed")

    def end_raw():
        ended.append(True)
        original_end()

    monkeypatch.setattr(inp, "mouse_state_push", fail_push)
    monkeypatch.setattr(inp, "end_raw_session", end_raw)
    with pytest.raises(RuntimeError, match="mouse setup failed"):
        inp.inputstring("> ")
    assert ended == [True]


def test_raw_session_ends_if_mouse_restore_raises(terminal, monkeypatch):
    terminal({1000: False, 1002: False, 1003: False, 1006: False})
    ended = []
    original_end = inp.end_raw_session

    def fail_pop(_saved):
        raise RuntimeError("mouse restore failed")

    def end_raw():
        ended.append(True)
        original_end()

    monkeypatch.setattr(inp, "mouse_state_push", lambda: {1000: False})
    monkeypatch.setattr(inp, "mouse_state_pop", fail_pop)
    monkeypatch.setattr(inp, "end_raw_session", end_raw)
    monkeypatch.setattr(inp, "_inputstring_body", lambda *_args, **_kwargs: "ok")
    with pytest.raises(RuntimeError, match="mouse restore failed"):
        inp.inputstring("> ")
    assert ended == [True]


def test_begin_raw_session_restores_tty_if_setup_raises(terminal, monkeypatch):
    terminal({1000: False, 1002: False, 1003: False, 1006: False})
    common.end_raw_session()
    fd = common._in_stream().fileno()
    before = termios.tcgetattr(fd)

    def fail_enter(_fd):
        raise RuntimeError("raw setup failed")

    monkeypatch.setattr(common, "_enter_raw", fail_enter)
    with pytest.raises(RuntimeError, match="raw setup failed"):
        common.begin_raw_session()

    assert termios.tcgetattr(fd) == before
    assert common._session_raw_fd is None


def test_mouse_state_push_rolls_back_partial_mode_reset(monkeypatch):
    saved = {1000: True, 1002: False, 1003: None, 1006: True}
    calls = []

    def write_modes(state, only_known=False):
        calls.append((state, only_known))
        if len(calls) == 1:
            raise OSError("simulated partial write")

    monkeypatch.setattr(common, "_query_mouse_modes", lambda: saved)
    monkeypatch.setattr(common, "_write_mouse_modes", write_modes)
    with pytest.raises(OSError, match="partial write"):
        common.mouse_state_push()

    assert calls[0][1] is False
    assert calls[1] == (saved, True)


def test_missing_decrqm_reply_leaves_modes_untouched(terminal):
    # No DECRQM answers means the terminal's state is unknown. The prompt must not
    # switch any mouse mode on or off, or it could disable tracking in a tab that
    # had it enabled.
    fake = terminal({1000: True, 1002: True, 1003: True, 1006: True}, answer_queries=False)
    master = fake.master
    threading.Timer(0.3, _feed, args=(master, b"x\r")).start()
    result = inp.inputstring("> ")
    time.sleep(0.2)
    assert result == "x"
    # With no replies every managed mode is reset on entry, so tracking is off
    # whatever the terminal's state was.
    assert {m for a, m in mouse_log(fake) if a == "reset"} == {1000, 1002, 1003, 1006}, mouse_log(fake)


def test_reported_on_mode_is_reset_then_restored(terminal):
    # Mode 1000 is reported on: it is reset for the prompt and set back on exit.
    fake = terminal({1000: True, 1002: False, 1003: False, 1006: False})
    master = fake.master
    threading.Timer(0.3, _feed, args=(master, b"y\r")).start()
    result = inp.inputstring("> ")
    time.sleep(0.2)
    assert result == "y"
    # Entry resets every managed mode; exit restores only the one reported on.
    assert ("reset", 1000) in mouse_log(fake), fake.log
    assert ("set", 1000) in mouse_log(fake) and mouse_log(fake)[-1] == ("set", 1000), fake.log
    assert ("set", 1002) not in mouse_log(fake), fake.log


def test_managed_flag_false_leaves_mouse_alone(terminal):
    fake = terminal({1000: True, 1002: True, 1003: True, 1006: True})
    common.MOUSE_STATE_MANAGED = False
    master = fake.master
    threading.Timer(0.3, _feed, args=(master, b"y\r")).start()
    inp.inputstring("> ")
    time.sleep(0.2)
    assert mouse_log(fake) == [], "with the flag off, no mouse modes may be written"


def test_decrqm_not_sent_to_a_terminal_not_on_the_list(terminal, monkeypatch):
    # retro term does not answer DECRQM and draws its trailing "p". A terminal not on the
    # DECRQM list must get no mode query at all, so nothing is drawn.
    monkeypatch.setattr(common, "_decrqm_capable", lambda: False)
    fake = terminal({1000: True, 1002: False, 1003: False, 1006: False})
    master = fake.master
    threading.Timer(0.3, _feed, args=(master, b"z\r")).start()
    result = inp.inputstring("> ")
    time.sleep(0.2)
    assert result == "z"
    assert fake.queries_seen == [], fake.queries_seen
    # Every managed mode is still reset on entry, so tracking is off during the prompt.
    assert {m for a, m in mouse_log(fake) if a == "reset"} == {1000, 1002, 1003, 1006}


def test_decrqm_sent_to_a_terminal_on_the_list(terminal, monkeypatch):
    monkeypatch.setattr(common, "_decrqm_capable", lambda: True)
    fake = terminal({1000: True, 1002: False, 1003: False, 1006: False})
    master = fake.master
    threading.Timer(0.3, _feed, args=(master, b"y\r")).start()
    result = inp.inputstring("> ")
    time.sleep(0.2)
    assert result == "y"
    assert ("set", 1000) in mouse_log(fake)


def test_decrqm_blocklist_loads_from_package_data(monkeypatch):
    common._decrqm_blocked_replies.cache_clear()
    assert "\x1b[?1;2c" in common._decrqm_blocked_replies()


def test_decrqm_sent_when_the_da1_reply_is_not_blocked(monkeypatch):
    # A DA1 reply that is not on the blacklist (xterm, gnome-terminal) gets the query.
    monkeypatch.setattr(common, "_decrqm_da1_reply", lambda: "\x1b[?64;1;2;6;9;15;17;18;21;22;28c")
    assert common._decrqm_capable() is True


def test_decrqm_not_sent_to_a_blocked_terminal(monkeypatch):
    # retro term answers DA1 with "?1;2c" and does not answer DECRQM: it gets no query.
    monkeypatch.setattr(common, "_decrqm_da1_reply", lambda: "\x1b[?1;2c")
    assert common._decrqm_capable() is False


def test_decrqm_not_sent_without_a_known_reply(monkeypatch):
    # No DA1 reply is known, so there is nothing to test; nothing is sent.
    monkeypatch.setattr(common, "_decrqm_da1_reply", lambda: None)
    assert common._decrqm_capable() is False


def test_gate_without_a_report_sends_no_query(monkeypatch):
    # No cached report means no DA1 reply is known, so the gate is closed. inputstring must not
    # send a probe of its own: a probe read mid-input consumes the keys that follow.
    from bbsengine6.interaction import current_session

    current_session().terminal_report = None
    sent = []
    monkeypatch.setattr(common, "_query_mouse_modes", lambda *a, **k: sent.append(1) or {})
    assert common._decrqm_capable() is False
    assert common._decrqm_da1_reply() is None
    assert sent == []


def test_xterm_da1_reply_is_not_blocked():
    # A real xterm (TERM=xterm-256color) answers DA1 with this reply and does answer DECRQM.
    common._decrqm_blocked_replies.cache_clear()
    assert "\x1b[?64;1;2;6;9;15;17;18;21;22;28c" not in common._decrqm_blocked_replies()
