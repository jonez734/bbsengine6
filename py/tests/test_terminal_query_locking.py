from __future__ import annotations

import importlib
import threading
import time

import pytest

from bbsengine6.io import common
from bbsengine6.io.common import Token


pytestmark = pytest.mark.unit


def test_terminal_query_decorator_serializes_exchanges():
    active = 0
    maximum = 0
    counts_lock = threading.Lock()

    @common._serialize_terminal_query
    def exchange():
        nonlocal active, maximum
        with counts_lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.02)
        with counts_lock:
            active -= 1

    threads = [threading.Thread(target=exchange) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=1)

    assert all(not thread.is_alive() for thread in threads)
    assert maximum == 1
    assert hasattr(common.get_dsr, "__wrapped__")
    assert hasattr(common.query_terminal, "__wrapped__")
    assert hasattr(common._query_mouse_modes, "__wrapped__")


def test_curpos_state_update_uses_terminal_state_lock(monkeypatch):
    echo_module = importlib.import_module("bbsengine6.io.echo")

    class LockSpy:
        entered = False

        def __enter__(self):
            self.entered = True

        def __exit__(self, *_args):
            return False

    lock = LockSpy()
    monkeypatch.setattr(echo_module, "_terminal_state_lock", lock)
    token = Token("COMMAND", value="curpos", args=["2", "3"])
    list(echo_module._handle_curpos(token))
    assert lock.entered
