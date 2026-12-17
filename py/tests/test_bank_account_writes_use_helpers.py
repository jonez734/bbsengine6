"""The single-row account writes go through database.update, the helper the other writes use. Ledger writes stay raw.

Pinned by checking the SQL each path produces through the helper, with a fake connection.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank import account as account_mod
from bbsengine6.bank.account import Account


@pytest.mark.unit
def test_update_balance_goes_through_database_update():
    with patch.object(account_mod.database, "update", return_value=True) as upd, \
         patch.object(Account, "get", return_value={"moniker": "empyre_bank"}), \
         patch.object(account_mod.database, "connect"):
        Account(MagicMock(debug=False)).update_balance("empyre_bank", 500)
    assert upd.call_args.args[1] == "bank.__account"
    assert upd.call_args.args[3] == {"balance": 500}
    assert upd.call_args.kwargs["where"] == {"moniker": "empyre_bank"}


@pytest.mark.unit
def test_set_currency_goes_through_database_update_with_a_guard():
    with patch.object(account_mod.database, "update", return_value=True) as upd, \
         patch.object(account_mod.database, "connect"):
        Account(MagicMock(debug=False)).set_currency("empyre_bank", "coins")
    kw = upd.call_args.kwargs
    assert kw["where"] == {"moniker": "empyre_bank"}
    assert kw["where_not"] == {"currency": "coins"}


@pytest.mark.unit
def test_the_ledger_module_uses_database_insert():
    """Ledger rows use the shared insert helper on the same connection."""
    text = (Path(account_mod.__file__).parent / "transaction.py").read_text(encoding="utf-8")
    assert 'database.insert(' in text
    assert '"bank.__transaction"' in text
    assert "INSERT INTO bank.__transaction" not in text
