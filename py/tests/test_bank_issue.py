"""BankService.issue: sysop-only, unlimited credit to an existing <app>_bank account, with a required reason.

The app name is given by the caller and "_bank" is added in code. A refusal changes no balance and writes no row.
"""

import re
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank import bank as bankmod


class FakeCursor:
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
        if "SELECT" in text and "bank.__account" in text:
            name = re.search(r"moniker = '([^']*)'", text).group(1)
            acct = self.accounts.get(name)
            self._last = [{"id": acct["id"], "moniker": name, "balance": acct["balance"]}] if acct else []
        elif "UPDATE bank.__account" in text:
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


def _run(accounts, *, app, amount, reason, sysop):
    cursor = FakeCursor(accounts)
    conn = FakeConn()
    with patch("bbsengine6.database.connect", return_value=conn), \
         patch("bbsengine6.database.cursor", return_value=cursor), \
         patch.object(bankmod, "logentry"):
        result = bankmod.BankService(MagicMock(debug=False)).issue(app, amount, reason, sysop=sysop)
    return result, cursor, conn


def _accounts():
    return {"zoid6_bank": {"id": 1, "balance": 1000}, "empyre_bank": {"id": 2, "balance": 500}}


def test_a_sysop_issue_credits_the_app_bank_and_writes_one_issue_row():
    accounts = _accounts()
    result, cursor, conn = _run(accounts, app="zoid6", amount=250, reason="monthly grant", sysop=True)
    assert result["success"] is True
    assert accounts["zoid6_bank"]["balance"] == 1250
    inserts = [p for t, p in cursor.executed if "insert into bank.__transaction" in t.lower()]
    assert len(inserts) == 1
    assert inserts[0][2] == "issue"
    assert conn.committed is True


def test_the_issue_row_records_the_amount_and_reason():
    _, cursor, _ = _run(_accounts(), app="zoid6", amount=250, reason="monthly grant", sysop=True)
    insert_params = next(p for t, p in cursor.executed if "insert into bank.__transaction" in t.lower())
    assert 250 in insert_params
    assert any("monthly grant" in str(v) for v in insert_params)


def test_a_non_sysop_is_refused_and_changes_nothing():
    accounts = _accounts()
    result, cursor, conn = _run(accounts, app="zoid6", amount=250, reason="x", sysop=False)
    assert result["success"] is False
    assert accounts["zoid6_bank"]["balance"] == 1000
    assert not any("insert into bank.__transaction" in t.lower() for t, _ in cursor.executed)
    assert conn.committed is False


def test_an_unknown_app_is_refused_and_creates_no_account():
    accounts = _accounts()
    result, cursor, _ = _run(accounts, app="zoid66", amount=250, reason="x", sysop=True)
    assert result["success"] is False
    assert "zoid66_bank" not in accounts
    assert not any("INSERT INTO bank.__account" in t for t, _ in cursor.executed)


@pytest.mark.parametrize("reason", ["", "   ", None])
def test_a_blank_reason_is_refused(reason):
    accounts = _accounts()
    result, _, _ = _run(accounts, app="zoid6", amount=250, reason=reason, sysop=True)
    assert result["success"] is False
    assert accounts["zoid6_bank"]["balance"] == 1000


@pytest.mark.parametrize("amount", [0, -1, True, 2.5])
def test_a_non_positive_or_non_whole_amount_is_refused(amount):
    accounts = _accounts()
    result, _, _ = _run(accounts, app="zoid6", amount=amount, reason="x", sysop=True)
    assert result["success"] is False
    assert accounts["zoid6_bank"]["balance"] == 1000


def test_a_blank_app_name_is_refused():
    result, _, _ = _run(_accounts(), app="  ", amount=10, reason="x", sysop=True)
    assert result["success"] is False


def test_issuing_to_one_app_leaves_another_unchanged():
    accounts = _accounts()
    _run(accounts, app="zoid6", amount=250, reason="x", sysop=True)
    assert accounts["empyre_bank"]["balance"] == 500


def test_issue_builds_the_account_name_with_the_bank_suffix():
    accounts = _accounts()
    _, cursor, _ = _run(accounts, app="empyre", amount=10, reason="x", sysop=True)
    looked_up = [t for t, _ in cursor.executed if "SELECT" in t and "bank.__account" in t]
    assert looked_up and "'empyre_bank'" in looked_up[0]
