"""member.set_current_moniker: an application that authenticated through bed sets the member for its run.

getcurrentmoniker() returns the thread-local cache when it is set, without a database query. The setter fills that
cache, and clear_current_moniker_cache() empties it again.
"""

from unittest.mock import patch

import pytest

from bbsengine6.member import lib as member_lib


@pytest.fixture(autouse=True)
def _clean_cache():
    member_lib.clear_current_moniker_cache()
    yield
    member_lib.clear_current_moniker_cache()


def test_the_setter_makes_getcurrentmoniker_return_it_without_a_query():
    member_lib.set_current_moniker("alice")
    with patch("bbsengine6.member.lib.database.connect") as connect:
        assert member_lib.getcurrentmoniker(object()) == "alice"
    connect.assert_not_called()


def test_clear_undoes_the_setter():
    member_lib.set_current_moniker("alice")
    member_lib.clear_current_moniker_cache()
    assert not hasattr(member_lib._threadlocal, "moniker")


def test_the_setter_rejects_an_empty_moniker():
    with pytest.raises(ValueError):
        member_lib.set_current_moniker("")
