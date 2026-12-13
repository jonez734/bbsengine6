"""ensure_shop checks that its bank account exists on the same connection before it writes the shop row.

The shop row references bank.__account, so a missing account would fail the insert. The check runs on the caller's
conn, so it sees the account the caller wrote earlier in the same transaction. ensure_shop still never creates an
account, and it never commits.
"""

from unittest.mock import MagicMock

import pytest

from bbsengine6.shop.lib import ensure_shop


class _Cur:
    """A cursor that answers queries in order: each execute() pops the next fetchone() answer."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.executed = []
        self._last = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.executed.append((" ".join(sql.split()), params))
        self._last = self.answers.pop(0) if self.answers else None

    def fetchone(self):
        return self._last


def _conn(answers):
    cur = _Cur(answers)
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


def _is_account_check(sql):
    return "bank.__account" in sql and "select" in sql.lower()


def _is_shop_insert(sql):
    return "insert into shop.__shop" in sql


@pytest.mark.unit
def test_the_account_is_checked_before_the_shop_row_is_written():
    conn, cur = _conn([{"moniker": "market_bank"}, None])
    ensure_shop(conn, "market", "market_bank", "market.main")
    kinds = []
    for sql, _ in cur.executed:
        if _is_account_check(sql):
            kinds.append("check")
        if _is_shop_insert(sql):
            kinds.append("insert")
    assert kinds == ["check", "insert"], kinds


@pytest.mark.unit
def test_a_missing_account_refuses_before_the_shop_row_is_written():
    conn, cur = _conn([None])
    with pytest.raises(ValueError, match="bank account"):
        ensure_shop(conn, "market", "market_bank", "market.main")
    assert not any(_is_shop_insert(sql) for sql, _ in cur.executed)


@pytest.mark.unit
def test_the_check_and_the_insert_use_the_same_connection():
    """Both queries run on the one conn passed in: the check and the insert share a cursor source, not two sessions."""
    conn, cur = _conn([{"moniker": "market_bank"}, None])
    ensure_shop(conn, "market", "market_bank", "market.main")
    assert conn.cursor.call_count == 1, "one cursor on the caller's connection serves both statements"
    assert [s for s, _ in cur.executed if _is_account_check(s)], "the account check must run"
    assert [s for s, _ in cur.executed if _is_shop_insert(s)], "the shop insert must run"


@pytest.mark.unit
def test_ensure_shop_still_never_creates_the_account():
    conn, cur = _conn([{"moniker": "market_bank"}, None])
    ensure_shop(conn, "market", "market_bank", "market.main")
    assert not any("insert into bank.__account" in sql for sql, _ in cur.executed)


@pytest.mark.unit
def test_ensure_shop_still_does_not_commit():
    conn, cur = _conn([{"moniker": "market_bank"}, None])
    ensure_shop(conn, "market", "market_bank", "market.main")
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_an_empty_moniker_is_refused_before_any_query():
    conn, cur = _conn([])
    with pytest.raises(ValueError):
        ensure_shop(conn, "", "market_bank", "market.main")
    assert cur.executed == []
