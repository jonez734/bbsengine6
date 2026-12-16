"""Member lookup/build follow CONN_POOL_PATTERN: with conn=, they use the caller's connection and require no pool."""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6 import member as member_pkg
from bbsengine6.member import lib as member_lib


@pytest.mark.unit
def test_getbymoniker_uses_a_passed_conn_without_pool():
    conn = MagicMock()
    cur = MagicMock()
    cur.rowcount = 1
    cur.fetchone.return_value = {"moniker": "alice", "loginid": "alice", "flags": []}
    conn.cursor.return_value.__enter__.return_value = cur
    with patch.object(member_lib, "build", return_value={"moniker": "alice"}) as build, \
         patch("bbsengine6.database.connect") as connect:
        result = member_lib.getbymoniker(MagicMock(debug=False), "alice", conn=conn)
    assert result == {"moniker": "alice"}
    connect.assert_not_called()
    assert build.call_args.kwargs.get("conn") is conn


@pytest.mark.unit
def test_build_does_not_require_a_pool_when_given_a_conn():
    row = {"moniker": "alice", "loginid": "alice", "flags": [], "credits": 0, "attrs": {}, "ui": "term"}
    with patch.object(member_lib, "getflags", return_value=[]):
        result = member_lib.build(MagicMock(debug=False), row, conn=MagicMock())
    assert result["moniker"] == "alice"


@pytest.mark.unit
def test_getbymoniker_without_conn_keeps_requiring_a_pool():
    with patch.object(member_lib, "getcurrentmoniker", return_value=None):
        assert member_lib.getbymoniker(MagicMock(debug=False), "alice") is None
