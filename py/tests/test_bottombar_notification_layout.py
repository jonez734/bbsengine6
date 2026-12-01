"""The unread-mail marker is a single item on the bottombar, not a separate draw.

The fragment must not be prepended to the bar's left side (it was: insert(0, ...)), and getch must not draw the status again
on the last line in addition to the bar.
"""

import importlib
import inspect

bottombar = importlib.import_module("bbsengine6.bottombar")
screen = importlib.import_module("bbsengine6.screen")
getch = importlib.import_module("bbsengine6.io.getch")


def test_the_bar_render_does_not_prepend_the_notification():
    src = inspect.getsource(bottombar.FragmentRegistry)
    assert "parts.insert(0, notification)" not in src


def test_the_screen_render_does_not_prepend_the_notification():
    src = inspect.getsource(screen)
    assert "parts.insert(0, notification_status)" not in src


def test_getch_does_not_draw_the_status_separately_from_the_bar():
    src = inspect.getsource(getch._update_bottombar_on_notification)
    assert "[{notification_status}]" not in src
