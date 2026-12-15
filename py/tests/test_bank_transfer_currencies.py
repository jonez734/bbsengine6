"""Transfers, like allocations, may only move equal-denomination balances. Currency mismatches are refused before writes."""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6 import database
from bbsengine6.bank.transfer import Transfer


class Cursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = []
        self.last = None
        self.rowcount = 1
    def __enter__(self): return self
    def __exit__(self, *exc): return False
    def execute(self, sql, params=None):
        text = " ".join(str(sql).split())
        self.calls.append((text, params))
        self.last = self.rows.pop(0) if self.rows else None
    def fetchone(self): return self.last
    def fetchall(self): return self.last or []


def _conn(rows):
    conn = MagicMock()
    cur = Cursor(rows)
    conn.cursor.return_value = cur
    class CM:
        def __enter__(self): return conn
        def __exit__(self,*a): return False
    return conn, cur, CM()


def _svc(): return Transfer(MagicMock(debug=False, databasename="banktest"))


@pytest.mark.unit
def test_create_refuses_cross_currency_transfer_before_insert():
    conn, cur, cm = _conn([
        {"id": 1, "balance": 100, "maxtransfer": 1000, "currency": "coins"},
        {"id": 2, "currency": "tokens"},
    ])
    with patch.object(database, "connect", return_value=cm):
        result = _svc().create("alice_bank", "casino_bank", 10, "sysop", conn=conn)
    assert result["success"] is False and "currenc" in result["message"]
    assert not any("insert into bank.__transfer" in sql.lower() for sql, _ in cur.calls)
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_approve_refuses_a_pending_cross_currency_transfer_before_balance_writes():
    conn, cur, cm = _conn([
        {"id": 4, "fromaccountid": 1, "toaccountid": 2, "amount": 10,
         "status": "pending", "requestedby": "alice"},
        [
            {"id": 1, "moniker": "alice_bank", "balance": 100, "currency": "coins"},
            {"id": 2, "moniker": "casino_bank", "balance": 0, "currency": "tokens"},
        ],
    ])
    with patch.object(database, "connect", return_value=cm):
        result = _svc().approve(4, "jam", conn=conn)
    assert result["success"] is False and "currenc" in result["message"]
    assert not any("UPDATE bank.__account" in sql for sql, _ in cur.calls)
    assert not any("INSERT INTO bank.__transaction" in sql for sql, _ in cur.calls)
    conn.commit.assert_not_called()
