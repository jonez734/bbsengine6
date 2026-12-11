"""bank.account.set_currency sets an account's currency (credits, coins, tokens). It touches only the named account and is
idempotent: setting the currency an account already has changes nothing."""

from unittest.mock import MagicMock

import pytest

from bbsengine6.bank import account as account_mod


def _acct(cur):
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    conn.__enter__.return_value = conn
    return conn


def test_set_currency_updates_only_the_named_account_and_its_currency():
    cur = MagicMock()
    cur.rowcount = 1
    svc = MagicMock()
    acct = account_mod.Account.__new__(account_mod.Account)
    acct.args = MagicMock()
    with pytest.MonkeyPatch.context() as mp:
        conn = _acct(cur)
        mp.setattr(account_mod.database, "connect", lambda *a, **k: conn)
        result = acct.set_currency("casino_bank", "tokens")
    assert result["success"] is True
    sql, params = cur.execute.call_args.args
    assert "update bank.__account set currency" in sql.lower()
    assert params == ("tokens", "casino_bank", "tokens")


def test_set_currency_refuses_an_unknown_currency_before_writing():
    acct = account_mod.Account.__new__(account_mod.Account)
    acct.args = MagicMock()
    with pytest.raises(ValueError):
        acct.set_currency("casino_bank", "gold")
