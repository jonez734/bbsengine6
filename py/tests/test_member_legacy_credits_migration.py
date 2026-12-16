"""One-time migration of engine.__member.credits into the member's exact-moniker credits bank account.

The caller supplies pool_account and initial_amount; bbsengine6 names neither a game nor a pool. The caller owns the
connection and transaction. Setting member.credits to NULL on the same connection is the idempotence marker.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.member import lib as member_lib
from bbsengine6.bank import account as account_mod
from bbsengine6.bank import BankService


class Cursor:
    def __init__(self, member_row):
        self.member_row = member_row
        self.calls = []
        self.rowcount = 1
    def __enter__(self): return self
    def __exit__(self, *exc): return False
    def execute(self, sql, params=None): self.calls.append((" ".join(str(sql).split()), params))
    def fetchone(self): return self.member_row


def _conn(member_row):
    conn = MagicMock()
    cur = Cursor(member_row)
    conn.cursor.return_value.__enter__.return_value = cur
    conn.cur = cur
    return conn


def _args(): return MagicMock(debug=False, databasename="banktest", bbsengineschema="engine")


def test_positive_legacy_credits_are_added_and_then_cleared_atomically():
    conn = _conn({"moniker": "alice", "credits": 75})
    account = {"moniker": "alice", "currency": "credits", "balance": 20}
    with patch.object(account_mod.Account, "get", return_value=account), \
         patch.object(account_mod.Account, "ensure", return_value=account) as ensure, \
         patch("bbsengine6.bank.BankService") as svc:
        svc.return_value.add_funds.return_value = {"success": True}
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["migrated"] is True
    ensure.assert_not_called()
    svc.return_value.add_funds.assert_called_once_with(
        "alice", 75, transaction_type="legacy_credits_migration", description="migrate legacy member credits",
        member_moniker="alice", conn=conn,
    )
    updates = [(sql, params) for sql, params in conn.cur.calls
               if "sql('update " in str(sql).lower() and "__member" in str(sql).lower()]
    assert updates and list(updates[0][1]) == [None, "alice", 75]
    conn.commit.assert_not_called()


def test_positive_credits_create_a_missing_bank_account_before_adding_funds():
    conn = _conn({"moniker": "alice", "credits": 75})
    with patch.object(account_mod.Account, "get", return_value=None), \
         patch.object(account_mod.Account, "ensure", return_value={"moniker": "alice", "currency": "credits"}) as ensure, \
         patch("bbsengine6.bank.BankService") as svc:
        svc.return_value.add_funds.return_value = {"success": True}
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["migrated"] is True
    ensure.assert_called_once_with("alice", currency="credits", balance=0, conn=conn)
    svc.return_value.add_funds.assert_called_once_with(
        "alice", 75, transaction_type="legacy_credits_migration", description="migrate legacy member credits",
        member_moniker="alice", conn=conn,
    )


def test_zero_legacy_credits_allocate_the_configured_amount_from_the_given_pool():
    conn = _conn({"moniker": "alice", "credits": 0})
    account = {"moniker": "alice", "currency": "credits", "balance": 0}
    with patch.object(account_mod.Account, "get", return_value=account), \
         patch.object(account_mod.Account, "ensure", return_value=account), \
         patch("bbsengine6.bank.BankService") as svc:
        svc.return_value.allocate.return_value = {"success": True}
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["migrated"] is True
    svc.return_value.allocate.assert_called_once_with(
        "the_pool", "alice", 1000, "initial member bank credit", conn=conn
    )
    assert any("sql('update " in str(sql).lower() and "__member" in str(sql).lower() and params[0] is None
               for sql, params in conn.cur.calls)


def test_zero_credits_create_a_missing_bank_account_before_allocation():
    conn = _conn({"moniker": "alice", "credits": 0})
    with patch.object(account_mod.Account, "get", return_value=None), \
         patch.object(account_mod.Account, "ensure", return_value={"moniker": "alice", "currency": "credits"}) as ensure, \
         patch("bbsengine6.bank.BankService") as svc:
        svc.return_value.allocate.return_value = {"success": True}
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["migrated"] is True
    ensure.assert_called_once_with("alice", currency="credits", balance=0, conn=conn)
    svc.return_value.allocate.assert_called_once_with(
        "the_pool", "alice", 1000, "initial member bank credit", conn=conn
    )


def test_null_credits_only_ensures_an_empty_account_and_moves_no_money():
    conn = _conn({"moniker": "alice", "credits": None})
    with patch.object(account_mod.Account, "get", return_value=None), \
         patch.object(account_mod.Account, "ensure", return_value={"moniker": "alice"}) as ensure, \
         patch("bbsengine6.bank.BankService") as svc:
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["migrated"] is False and result["reason"] == "already_migrated"
    ensure.assert_called_once_with("alice", currency="credits", balance=0, conn=conn)
    svc.return_value.add_funds.assert_not_called()
    svc.return_value.allocate.assert_not_called()


def test_an_existing_non_credit_account_is_refused_without_clearing_credits():
    conn = _conn({"moniker": "alice", "credits": 75})
    with patch.object(account_mod.Account, "get", return_value={"moniker": "alice", "currency": "tokens", "balance": 3}), \
         patch.object(account_mod.Account, "ensure") as ensure, \
         patch("bbsengine6.bank.BankService") as svc:
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["success"] is False and "credits" in result["message"]
    ensure.assert_not_called()
    svc.return_value.add_funds.assert_not_called()
    assert not any("sql('update " in str(sql).lower() and "__member" in str(sql).lower() for sql, _ in conn.cur.calls)


@pytest.mark.parametrize("credits", [0, 75])
def test_a_failed_bank_operation_leaves_credits_for_retry(credits):
    conn = _conn({"moniker": "alice", "credits": credits})
    account = {"moniker": "alice", "currency": "credits", "balance": 0}
    with patch.object(account_mod.Account, "get", return_value=account), \
         patch.object(account_mod.Account, "ensure", return_value=account), \
         patch("bbsengine6.bank.BankService") as svc:
        svc.return_value.add_funds.return_value = {"success": False, "message": "no funds"}
        svc.return_value.allocate.return_value = {"success": False, "message": "no funds"}
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["success"] is False
    assert not any("sql('update " in str(sql).lower() and "__member" in str(sql).lower() for sql, _ in conn.cur.calls)


def test_migration_requires_conn_and_does_not_open_a_second_session():
    with pytest.raises(ValueError, match="conn"):
        member_lib.migrate_legacy_credits(_args(), "alice", pool_account="the_pool", initial_amount=1000)


def test_migration_refuses_an_empty_or_negative_legacy_balance():
    conn = _conn({"moniker": "alice", "credits": -1})
    with patch.object(account_mod.Account, "get", return_value=None), \
         patch.object(account_mod.Account, "ensure") as ensure, \
         patch("bbsengine6.bank.BankService") as svc:
        result = member_lib.migrate_legacy_credits(
            _args(), "alice", pool_account="the_pool", initial_amount=1000, conn=conn
        )
    assert result["success"] is False
    ensure.assert_not_called()
    svc.return_value.add_funds.assert_not_called()
    svc.return_value.allocate.assert_not_called()
    assert not any("sql('update " in str(sql).lower() and "__member" in str(sql).lower() for sql, _ in conn.cur.calls)
