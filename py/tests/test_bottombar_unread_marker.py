"""The bottombar's unread fragment marks unread mail with a star: "F2: messages (*N)".

With no unread messages the fragment is empty, as before. The star sits inside the parentheses, before the count.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6 import bottombar


def _fragment(count):
    member_threadlocal = MagicMock(moniker="tester")
    with patch("bbsengine6.member._threadlocal", member_threadlocal), \
         patch("bbsengine6.message.is_enabled", return_value=True), \
         patch("bbsengine6.message.get_local_unread_count", return_value=count), \
         patch("bbsengine6.message.set_local_unread_count"), \
         patch("bbsengine6.message.get_unread_count", return_value=count), \
         patch.object(bottombar, "_resolve_registry", return_value=MagicMock(args=None, pool=None)):
        return bottombar._get_notification_status(args=MagicMock(), pool=MagicMock())


def test_unread_mail_shows_a_star_before_the_count():
    assert _fragment(3) == "F2: messages (*3)"


def test_one_unread_message_is_marked_too():
    assert _fragment(1) == "F2: messages (*1)"


def test_no_unread_mail_shows_nothing():
    assert _fragment(0) == ""


@pytest.mark.parametrize("count", [2, 17, 250])
def test_the_star_is_inside_the_parentheses_for_any_count(count):
    assert _fragment(count) == f"F2: messages (*{count})"
