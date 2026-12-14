"""bank.account.set_currency sets an account's currency (credits, coins, tokens). It touches only the named account and is
idempotent: setting the currency an account already has changes nothing."""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank import account as account_mod


def _acct(cur):
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    conn.__enter__.return_value = conn
    return conn


def test_set_currency_updates_only_the_named_account_and_its_currency():
    acct = account_mod.Account.__new__(account_mod.Account)
    acct.args = MagicMock()
    conn = MagicMock()
    with patch.object(account_mod.database, "connect") as connect, \
         patch.object(account_mod.database, "update", return_value=True) as upd:
        connect.return_value.__enter__.return_value = conn
        result = acct.set_currency("casino_bank", "tokens")
    assert result["success"] is True
    assert upd.call_args.args[1] == "bank.__account"
    assert upd.call_args.args[3] == {"currency": "tokens"}
    assert upd.call_args.kwargs["where"] == {"moniker": "casino_bank"}
    assert upd.call_args.kwargs["where_not"] == {"currency": "tokens"}


def test_set_currency_refuses_an_unknown_currency_before_writing():
    acct = account_mod.Account.__new__(account_mod.Account)
    acct.args = MagicMock()
    with pytest.raises(ValueError):
        acct.set_currency("casino_bank", "gold")
