"""The install funding path runs on the caller's connection (CONN_POOL_PATTERN).

get_balance, allocate and install_app_account take ``conn`` through **kwargs. A passed conn is the only session used:
the reads, the locks, the transfer and its ledger rows are all written on it, and nothing here commits, so the install
owns the transaction. Without a conn, each opens a session as before.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6 import database
from bbsengine6.bank import bank as bankmod
from bbsengine6.bank.account import Account


def _svc():
    return bankmod.BankService(MagicMock(debug=False, databasename="zoid6test"))


class _Cur:
    def __init__(self, answers):
        self.answers = list(answers)
        self.executed = []
        self._last = None
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        text = sql.as_string(None) if hasattr(sql, "as_string") else str(sql)
        text = " ".join(text.replace('"', "").split())
        self.executed.append((text, params))
        self._last = self.answers.pop(0) if self.answers and (text.lstrip().lower().startswith("select") or "returning" in text.lower()) else None

    def fetchone(self):
        return self._last

    def fetchall(self):
        return self._last if isinstance(self._last, list) else [self._last]


def _conn(answers):
    cur = _Cur(answers)
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


@pytest.mark.unit
def test_get_balance_reads_on_the_passed_conn():
    conn, cur = _conn([{"id": 1, "moniker": "zoid6_bank", "balance": 500, "minbalance": 0, "maxtransfer": 0,
                        "attrs": {}, "created": None}])
    pool = MagicMock()
    with patch.object(database, "getpool", return_value=pool):
        got = _svc().get_balance("zoid6_bank", conn=conn, pool=pool)
    assert got == 500
    pool.getconn.assert_not_called()


@pytest.mark.unit
def test_get_balance_without_a_conn_is_unchanged_for_callers():
    """Existing runtime callers pass only a moniker. They still get the balance."""
    with patch.object(Account, "get", return_value={"balance": 7}):
        assert _svc().get_balance("empyre_bank") == 7


@pytest.mark.unit
def test_allocate_runs_its_locks_transfer_and_ledger_on_the_passed_conn():
    conn, cur = _conn([
        [{"id": 1, "moniker": "zoid6_bank", "balance": 1000, "currency": "credits"}, {"id": 2, "moniker": "empyre_bank", "balance": 0, "currency": "credits"}],
        {"balance": 900},
        {"balance": 100},
    ])
    pool = MagicMock()
    with patch.object(database, "getpool", return_value=pool):
        result = _svc().allocate("zoid6_bank", "empyre_bank", 100, "empyre install", conn=conn, pool=pool)
    assert result["success"] is True
    sqls = [s for s, _ in cur.executed]
    assert any("for update" in s.lower() for s in sqls), "both accounts are locked on this session"
    assert any("bank.__transaction" in s for s in sqls), "the ledger rows are written on this session"
    pool.getconn.assert_not_called()
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_allocate_without_a_conn_still_commits_its_own_session():
    """A caller with no session gets the old behaviour: allocate takes its own session and commits it."""
    conn, cur = _conn([
        [{"id": 1, "moniker": "zoid6_bank", "balance": 1000, "currency": "credits"}, {"id": 2, "moniker": "empyre_bank", "balance": 0, "currency": "credits"}],
        {"balance": 900},
        {"balance": 100},
    ])
    pool = MagicMock()
    pool.getconn.return_value = conn
    with patch.object(database, "getpool", return_value=pool):
        result = _svc().allocate("zoid6_bank", "empyre_bank", 100, "empyre install")
    assert result["success"] is True
    conn.commit.assert_called()


@pytest.mark.unit
def test_install_app_account_funds_on_the_passed_conn():
    svc = _svc()
    conn = MagicMock()
    with patch.object(svc, "_already_allocated", return_value=False) as marker, \
         patch.object(svc, "allocate", return_value={"success": True}) as alloc:
        result = svc.install_app_account("empyre", 100, pool="zoid6_bank", conn=conn)
    assert result["success"] is True
    assert marker.call_args.kwargs.get("conn") is conn
    assert alloc.call_args.kwargs.get("conn") is conn


@pytest.mark.unit
def test_install_app_account_checks_the_marker_on_the_passed_conn_and_skips_when_present():
    svc = _svc()
    conn = MagicMock()
    with patch.object(svc, "_already_allocated", return_value=True) as marker, \
         patch.object(svc, "allocate") as alloc:
        result = svc.install_app_account("empyre", 100, pool="zoid6_bank", conn=conn)
    assert result["skipped"] is True
    assert marker.call_args.kwargs.get("conn") is conn
    alloc.assert_not_called()


@pytest.mark.unit
def test_install_app_account_does_not_commit_the_callers_session():
    svc = _svc()
    conn = MagicMock()
    with patch.object(svc, "_account_exists", return_value=False), \
         patch.object(svc, "get_balance", return_value=0), \
         patch.object(svc, "allocate", return_value={"success": True}):
        svc.install_app_account("empyre", 100, pool="zoid6_bank", conn=conn)
    conn.commit.assert_not_called()
