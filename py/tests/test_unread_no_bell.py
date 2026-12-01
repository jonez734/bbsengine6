"""New unread mail does not ring the bell. The count shows as a star in the bottombar instead.

_emit_bell_for is the one place the notification rings the bell. It must emit nothing, however many messages arrive. The
BellWindow and BellBaseline classes stay in place (their own tests still cover them).
"""

import importlib
from unittest.mock import patch

import pytest

g = importlib.import_module("bbsengine6.io.getch")


@pytest.mark.parametrize("count", [1, 5])
def test_a_rise_in_unread_mail_does_not_ring_the_bell(count):
    baseline = g.BellBaseline()
    window = g.BellWindow(5.0)
    with patch.object(g, "_bell_window", window), patch.object(g, "echo") as echo:
        rang = g._emit_bell_for(baseline, "tester", count)
    assert rang is False
    assert not any("{bel}" in str(c.args[0]) for c in echo.call_args_list if c.args)


def test_the_bell_classes_still_exist():
    assert g.BellWindow is not None and g.BellBaseline is not None
