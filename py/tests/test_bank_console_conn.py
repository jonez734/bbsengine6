"""Console bank operations reuse the console's connection. A passed conn is never committed by the API; the caller owns it.
"""

import inspect
import re
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6 import database
from bbsengine6.bank.bank import BankService
from bbsengine6.bank.transaction import Transaction
from bbsengine6.bank.transfer import Transfer


class Cursor:
    def __init__(self):
        self.calls = []
        self.answer = None
        self.rows = []

    def __enter__(self): return self
    def __exit__(self, *exc): return False

    def execute(self, sql, params=None):
        text = sql.as_string(None) if hasattr(sql, "as_string") else str(sql)
        text = " ".join(text.replace('"', "").split())
        self.calls.append((text, params))
        if "SELECT id, moniker, balance FROM bank.__account" in text and "FOR UPDATE" in text:
            name = re.search(r"moniker = '([^']*)'", text).group(1)
            self.answer = {"id": 9, "moniker": name, "balance": 0}
        elif "SELECT id, balance, maxtransfer, currency FROM bank.__account" in text:
            name = re.search(r"moniker = '([^']*)'", text).group(1)
            self.answer = {"id": 4, "balance": 100, "maxtransfer": 1000, "currency": "credits"} if name == "alice_bank" else None
        elif "SELECT id, currency FROM bank.__account" in text:
            name = re.search(r"moniker = '([^']*)'", text).group(1)
            self.answer = {"id": 5, "currency": "credits"} if name == "bob_bank" else None
        elif "SELECT id, moniker, balance, currency FROM bank.__account WHERE id IN" in text:
            self.rows = [
                {"id": 4, "moniker": "alice_bank", "balance": 100, "currency": "credits"},
                {"id": 5, "moniker": "bob_bank", "balance": 0, "currency": "credits"},
            ]
        elif "SELECT id, moniker, balance, currency FROM bank.__account" in text:
            name = re.search(r"moniker = '([^']*)'", text).group(1)
            self.answer = {"id": 4, "moniker": name, "balance": 100, "currency": "credits"}
        elif "INSERT INTO bank.__transfer" in text:
            self.answer = {"id": 12}
        elif "UPDATE bank.__account" in text:
            match = re.search(r"balance = balance \+ (\d+) WHERE id = (\d+)", text)
            self.answer = {"balance": int(match.group(1))} if match else None
        elif "SELECT t.* FROM bank.__transaction" in text:
            self.rows = [{"id": 1, "accountid": 4, "amount": 5, "transactiontype": "credit",
                          "description": "test", "relatedmoniker": "", "membermoniker": "sysop", "dateposted": None}]
        elif "SELECT * FROM bank.__transfer" in text:
            self.answer = {"id": 2, "fromaccountid": 4, "toaccountid": 5, "amount": 10,
                           "status": "pending", "requestedby": "alice", "respondedby": None, "respondedat": None}

    def fetchone(self): return self.answer
    def fetchall(self): return self.rows
    def __iter__(self): return iter(self.rows)


def _conn():
    conn = MagicMock()
    conn.cur = Cursor()
    conn.cursor.return_value = conn.cur
    return conn


def _connect_spy(conn):
    calls = []
    class CM:
        def __enter__(self): return conn
        def __exit__(self, *exc): return False
    def connect(args, **kwargs):
        calls.append(kwargs)
        return CM()
    return calls, connect


def _args(): return MagicMock(debug=False, databasename="zoid6test")


@pytest.mark.unit
def test_issue_uses_a_passed_conn_and_leaves_commit_to_the_console():
    conn = _conn(); calls, connect = _connect_spy(conn)
    with patch.object(database, "connect", side_effect=connect):
        result = BankService(_args()).issue("app", 5, "console adjustment", sysop=True,
                                            member_moniker="jam", conn=conn)
    assert result["success"] is True
    assert calls[0]["conn"] is conn
    ledger = [params for sql, params in conn.cur.calls if "insert into bank.__transaction" in sql.lower()]
    assert ledger and ledger[0][4] == "jam"
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_transfer_create_uses_a_passed_conn_and_does_not_commit():
    conn = _conn(); calls, connect = _connect_spy(conn)
    with patch.object(database, "connect", side_effect=connect):
        result = Transfer(_args()).create("alice_bank", "bob_bank", 10, "sysop", conn=conn)
    assert result["success"] is True
    assert calls[0]["conn"] is conn
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_transfer_approve_and_reject_accept_conn_in_kwargs():
    for name in ("approve", "reject"):
        sig = inspect.signature(getattr(Transfer, name))
        assert any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())


@pytest.mark.unit
def test_history_uses_the_console_conn():
    conn = _conn(); calls, connect = _connect_spy(conn)
    with patch.object(database, "connect", side_effect=connect):
        rows = Transaction(_args()).get_history("alice_bank", conn=conn)
    assert rows and rows[0]["transactiontype"] == "credit"
    assert calls[0]["conn"] is conn
