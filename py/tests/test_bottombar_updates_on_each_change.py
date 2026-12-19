"""The bottombar redraws when the unread count changes, not once per process.

_update_bottombar_on_notification used to set a session flag and never clear it, so after the first
notification every later change was skipped and the bar kept the first count.
"""

import importlib
import warnings
from types import SimpleNamespace
from unittest.mock import patch

import pytest

getch = importlib.import_module("bbsengine6.io.getch")
bottombar = importlib.import_module("bbsengine6.bottombar")


@pytest.fixture(autouse=True)
def _reset_flag():
    getch._bottombar_updated_this_session = ""
    yield
    getch._bottombar_updated_this_session = ""


def _draw(status):
    """Run one update. Returns (whether the bar was redrawn, the status it was asked to show)."""
    args = object()
    pool = object()
    registry = SimpleNamespace(args=args, pool=pool)
    with warnings.catch_warnings(), \
         patch.object(getch.bottombar, "_resolve_registry", return_value=registry), \
         patch.object(getch.bottombar, "_get_notification_status", return_value=status) as get_status, \
         patch.object(getch.bottombar, "repaint", return_value=True) as repaint:
        warnings.simplefilter("error", DeprecationWarning)
        result = getch._update_bottombar_on_notification()
    get_status.assert_called_once_with(args=args, pool=pool)
    shown = status if repaint.called else ""
    return result, shown


@pytest.mark.unit
def test_second_change_redraws_the_bar_with_the_new_count():
    first, _ = _draw("F2: messages (3)")
    second, text = _draw("F2: messages (4)")
    assert first is True
    assert second is True, "a changed count must redraw the bar"
    assert "(4)" in text


@pytest.mark.unit
def test_unchanged_count_is_not_redrawn():
    _draw("F2: messages (3)")
    result, _ = _draw("F2: messages (3)")
    assert result is False


@pytest.mark.unit
def test_empty_status_clears_nothing_and_draws_nothing():
    result, text = _draw("")
    assert text == ""
