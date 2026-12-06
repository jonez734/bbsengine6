"""The notification bell is off by default. Unread mail shows in the bottombar, so nothing rings unless it is enabled."""

import importlib
from unittest.mock import patch

import pytest

g = importlib.import_module("bbsengine6.io.getch")


def test_the_notification_bell_is_off_by_default():
    assert g._notification_bell_enabled is False


def test_emit_once_rings_nothing_by_default():
    g._bell_window = g.BellWindow(0.0)
    with patch.object(g, "echo") as echo:
        assert g._emit_notification_bell_once() is False
    assert not any("{bel}" in str(c.args[0]) for c in echo.call_args_list if c.args)


def test_the_bell_can_be_enabled_explicitly(monkeypatch):
    monkeypatch.setattr(g, "_notification_bell_enabled", False)
    g.set_notification_bell(True)
    try:
        g._bell_window = g.BellWindow(0.0)
        with patch.object(g, "echo") as echo:
            assert g._emit_notification_bell_once() is True
        assert any("{bel}" in str(c.args[0]) for c in echo.call_args_list if c.args)
    finally:
        g.set_notification_bell(False)


def test_set_notification_bell_is_exported_from_io():
    io = importlib.import_module("bbsengine6.io")
    assert hasattr(io, "set_notification_bell")
