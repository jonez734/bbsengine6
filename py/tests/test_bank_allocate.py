"""BankService.allocate: an atomic move between two bank accounts, for install code only.

It is not approval-gated (install is system-initiated), and it refuses everything that would leave the ledger wrong.
A refusal changes no balance and writes no transaction row.
"""

import re
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank import bank as bankmod


class FakeCursor:
    """Records SQL and serves account rows. ``accounts`` maps moniker -> {id, balance}."""

    def __init__(self, accounts):
        self.accounts = accounts
        self.executed = []
        self._last = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        text = sql.as_string(None) if hasattr(sql, "as_string") else str(sql)
        text = text.replace('"', "")
        self.executed.append((text, params))
        if "SELECT id, moniker, balance, currency FROM bank.__account" in text:
            wanted = re.findall(r"'([^']*)'", text)
            self._last = [
                {"id": v["id"], "moniker": k, "balance": v["balance"], "currency": v.get("currency", "credits")}
                for k, v in self.accounts.items()
                if k in wanted
            ]
        elif "UPDATE bank.__account SET balance = balance -" in text:
            match = re.search(r"balance = balance - (\d+) WHERE id = (\d+)", text)
            amount, aid = int(match.group(1)), int(match.group(2))
            for v in self.accounts.values():
                if v["id"] == aid:
                    v["balance"] -= amount
                    self._last = [{"balance": v["balance"]}]
        elif "UPDATE bank.__account SET balance = balance +" in text:
            match = re.search(r"balance = balance \+ (\d+) WHERE id = (\d+)", text)
            amount, aid = int(match.group(1)), int(match.group(2))
            for v in self.accounts.values():
                if v["id"] == aid:
                    v["balance"] += amount
                    self._last = [{"balance": v["balance"]}]
        else:
            self._last = []

    def fetchall(self):
        return self._last or []

    def fetchone(self):
        return (self._last or [None])[0]


class FakeConn:
    def __init__(self):
        self.committed = False
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def _svc():
    return bankmod.BankService(MagicMock(debug=False))


def _run(accounts, *, from_bank, to_bank, amount, reason):
    cursor = FakeCursor(accounts)
    conn = FakeConn()
    with patch("bbsengine6.database.connect", return_value=conn), \
         patch("bbsengine6.database.cursor", return_value=cursor), \
         patch.object(bankmod, "logentry"):
        result = _svc().allocate(from_bank, to_bank, amount, reason)
    cursor.conn = conn
    return result, cursor


def test_a_valid_allocation_moves_the_amount_between_the_two_accounts():
    accounts = {"zoid6_bank": {"id": 1, "balance": 10_000_000}, "empyre_bank": {"id": 2, "balance": 0}}
    result, _ = _run(accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=100_000, reason="empyre install")
    assert result["success"] is True
    assert accounts["zoid6_bank"]["balance"] == 9_900_000
    assert accounts["empyre_bank"]["balance"] == 100_000


def test_a_valid_allocation_writes_both_sides_as_allocate_rows():
    accounts = {"zoid6_bank": {"id": 1, "balance": 500}, "empyre_bank": {"id": 2, "balance": 0}}
    _, cursor = _run(accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=100, reason="install")
    inserts = [params for sql, params in cursor.executed if "insert into bank.__transaction" in sql.lower()]
    assert len(inserts) == 2
    assert {row[2] for row in inserts} == {"allocate_out", "allocate_in"}


def test_the_two_rows_are_locked_in_id_order():
    accounts = {"zoid6_bank": {"id": 9, "balance": 500}, "empyre_bank": {"id": 3, "balance": 0}}
    _, cursor = _run(accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=100, reason="install")
    lock = next(s for s, _ in cursor.executed if "FOR UPDATE" in s)
    assert "ORDER BY id" in lock


@pytest.mark.parametrize("amount", [0, -5])
def test_a_non_positive_amount_is_refused_and_changes_nothing(amount):
    accounts = {"zoid6_bank": {"id": 1, "balance": 500}, "empyre_bank": {"id": 2, "balance": 0}}
    result, cursor = _run(accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=amount, reason="x")
    assert result["success"] is False
    assert accounts["zoid6_bank"]["balance"] == 500
    assert not any("INSERT INTO bank.__transaction" in s for s, _ in cursor.executed)


def test_a_blank_reason_is_refused():
    accounts = {"zoid6_bank": {"id": 1, "balance": 500}, "empyre_bank": {"id": 2, "balance": 0}}
    result, _ = _run(accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=10, reason="   ")
    assert result["success"] is False
    assert accounts["zoid6_bank"]["balance"] == 500


def test_insufficient_funds_is_refused_and_changes_nothing():
    accounts = {"zoid6_bank": {"id": 1, "balance": 50}, "empyre_bank": {"id": 2, "balance": 0}}
    result, cursor = _run(accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=100, reason="install")
    assert result["success"] is False
    assert accounts["zoid6_bank"]["balance"] == 50
    assert accounts["empyre_bank"]["balance"] == 0
    assert not any("INSERT INTO bank.__transaction" in s for s, _ in cursor.executed)


def test_an_unknown_source_account_is_refused():
    accounts = {"empyre_bank": {"id": 2, "balance": 0}}
    result, _ = _run(accounts, from_bank="nosuch_bank", to_bank="empyre_bank", amount=10, reason="install")
    assert result["success"] is False


def test_the_same_account_on_both_sides_is_refused():
    accounts = {"zoid6_bank": {"id": 1, "balance": 500}}
    result, _ = _run(accounts, from_bank="zoid6_bank", to_bank="zoid6_bank", amount=10, reason="install")
    assert result["success"] is False
    assert accounts["zoid6_bank"]["balance"] == 500


def test_a_successful_allocation_commits_and_a_refusal_rolls_back():
    ok_accounts = {"zoid6_bank": {"id": 1, "balance": 500}, "empyre_bank": {"id": 2, "balance": 0}}
    _, ok_cursor = _run(ok_accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=10, reason="install")
    assert ok_cursor.conn.committed is True and ok_cursor.conn.rolled_back is False

    bad_accounts = {"zoid6_bank": {"id": 1, "balance": 5}, "empyre_bank": {"id": 2, "balance": 0}}
    _, bad_cursor = _run(bad_accounts, from_bank="zoid6_bank", to_bank="empyre_bank", amount=10, reason="install")
    assert bad_cursor.conn.rolled_back is True and bad_cursor.conn.committed is False


@pytest.mark.unit
def test_cross_currency_allocation_is_refused_before_any_balance_or_ledger_write():
    accounts = {
        "empyre_bank": {"id": 1, "balance": 500, "currency": "coins"},
        "casino_bank": {"id": 2, "balance": 0, "currency": "tokens"},
    }
    result, cursor = _run(accounts, from_bank="empyre_bank", to_bank="casino_bank", amount=100, reason="sysop allocation")
    assert result["success"] is False
    assert "currenc" in result["message"].lower()
    assert accounts["empyre_bank"]["balance"] == 500
    assert accounts["casino_bank"]["balance"] == 0
    assert not any("UPDATE bank.__account" in s or "INSERT INTO bank.__transaction" in s for s, _ in cursor.executed)
    assert cursor.conn.rolled_back is True and cursor.conn.committed is False


@pytest.mark.unit
def test_same_currency_allocation_is_still_allowed():
    accounts = {
        "zoid6_bank": {"id": 1, "balance": 500, "currency": "credits"},
        "member_bank": {"id": 2, "balance": 0, "currency": "credits"},
    }
    result, cursor = _run(accounts, from_bank="zoid6_bank", to_bank="member_bank", amount=100, reason="sysop allocation")
    assert result["success"] is True
    assert accounts["zoid6_bank"]["balance"] == 400
    assert accounts["member_bank"]["balance"] == 100
