from __future__ import annotations

import fcntl
import importlib
import os
import threading
import time
import termios
from types import SimpleNamespace

import pytest

from bbsengine6.io import common

getch = importlib.import_module("bbsengine6.io.getch")


pytestmark = pytest.mark.unit


@pytest.fixture
def terminal_stream(io_pty):
    master, slave, stream = io_pty.master, io_pty.slave, io_pty.input_stream
    common._input_queue.clear()
    yield master, slave, stream
    common._input_queue.clear()


def test_descriptor_flags_are_restored_when_key_processing_raises(
    terminal_stream, monkeypatch
):
    master, slave, _stream = terminal_stream
    fd = slave
    flags_before = fcntl.fcntl(fd, fcntl.F_GETFL)

    def fail_processing(**_kwargs):
        raise RuntimeError("key processing failed")

    monkeypatch.setattr(getch, "_getch_from_queue", fail_processing)
    threading.Timer(0.1, lambda: os.write(master, b"x")).start()
    with pytest.raises(RuntimeError, match="key processing failed"):
        getch.getch_str(timeout=1, check_notifications=False)

    flags_after = fcntl.fcntl(fd, fcntl.F_GETFL)
    assert flags_after & os.O_NONBLOCK == flags_before & os.O_NONBLOCK


def test_tty_is_restored_when_pre_wait_notification_check_raises(
    terminal_stream, monkeypatch
):
    _master, slave, _stream = terminal_stream
    before = termios.tcgetattr(slave)

    def fail_check(*_args, **_kwargs):
        raise RuntimeError("notification check failed")

    monkeypatch.setattr(getch, "_has_member_module", True)
    monkeypatch.setattr(
        getch, "_threadlocal", SimpleNamespace(moniker="test-member"), raising=False
    )
    monkeypatch.setattr(getch, "_check_notifications", fail_check)
    with pytest.raises(RuntimeError, match="notification check failed"):
        getch.getch_str(timeout=1, moniker="test-member")

    assert termios.tcgetattr(slave) == before


def test_recovery_globals_are_cleared_if_enter_raw_raises(
    terminal_stream, monkeypatch
):
    _master, slave, _stream = terminal_stream
    before = termios.tcgetattr(slave)

    def fail_enter(_fd):
        raise RuntimeError("raw setup failed")

    monkeypatch.setattr(common, "_enter_raw", fail_enter)
    with pytest.raises(RuntimeError, match="raw setup failed"):
        getch.getch_str(timeout=1, check_notifications=False)

    assert termios.tcgetattr(slave) == before
    assert getch._global_tty_fd is None
    assert getch._global_tty_settings is None
