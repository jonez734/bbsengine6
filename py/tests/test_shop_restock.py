"""bbsengine6.shop.restock: a sysop adds stock to an item a shop holds. Takes no coins; names no shop."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.shop import restock


def _sql_text(query):
    return query.as_string(None) if hasattr(query, "as_string") else str(query)

SRC = Path(restock.__file__).read_text(encoding="utf-8")


def _conn(row):
    cur = MagicMock()
    cur.fetchone.return_value = row
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur


@pytest.mark.unit
def test_the_module_names_no_shop_and_no_empyre_table():
    assert "ironworks" not in SRC
    assert "barbarians" not in SRC
    assert "empyre" not in SRC


@pytest.mark.unit
def test_a_non_sysop_cannot_restock_and_nothing_is_read_or_written():
    conn, cur = _conn({"count": 1})
    assert restock.add(conn, "market", "grain", 5, sysop=False)["success"] is False
    cur.execute.assert_not_called()


@pytest.mark.unit
def test_a_restock_must_add_at_least_one():
    conn, cur = _conn({"count": 1})
    assert restock.add(conn, "market", "grain", 0, sysop=True)["success"] is False
    cur.execute.assert_not_called()


@pytest.mark.unit
def test_a_restock_adds_to_the_named_shops_stock_row_under_lock():
    conn, cur = _conn({"count": 4})
    cur.fetchone.side_effect = [{"count": 4}, {"buyprice": 4}, {"bankaccount": "market_acct"},
                                {"count": 4}, {"count": 4}]
    with patch("bbsengine6.shop.restock.bank.BankService") as svc:
        svc.return_value.remove_funds.return_value = {"success": True}
        result = restock.add(conn, "market", "grain", 5, sysop=True)
    assert result["success"] is True
    assert result["count"] == 9
    select = cur.execute.call_args_list[0]
    assert "for update" in _sql_text(select.args[0])
    update = [c for c in cur.execute.call_args_list if "update \"shop\".\"__shop_storage\"" in _sql_text(c.args[0]).lower()][0]
    assert 9 in update.args[1]
    assert "market" in update.args[1] and "grain" in update.args[1]


@pytest.mark.unit
def test_an_item_the_shop_has_no_row_for_is_refused():
    conn, cur = _conn(None)
    result = restock.add(conn, "market", "grain", 5, sysop=True)
    assert result["success"] is False
    assert len(cur.execute.call_args_list) == 1


@pytest.mark.unit
def test_restock_charges_the_shop_account_and_no_other():
    """The charge is a debit of the shop's account (bank.__account, via the caller's connection); nothing else in the bank."""
    conn, cur = _conn({"count": 1})
    cur.fetchone.side_effect = [{"count": 1}, {"buyprice": 4}, {"bankaccount": "market_acct"},
                                {"count": 1}, {"count": 1}]
    with patch("bbsengine6.shop.restock.bank.BankService") as svc:
        svc.return_value.remove_funds.return_value = {"success": True}
        restock.add(conn, "market", "grain", 5, sysop=True)
    debit = svc.return_value.remove_funds.call_args
    assert debit.args == ("market_acct", 20)
    assert debit.kwargs["shopmoniker"] == "market"
