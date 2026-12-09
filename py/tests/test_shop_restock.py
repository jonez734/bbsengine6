"""bbsengine6.shop.restock: a sysop adds stock to an item a shop holds. Takes no coins; names no shop."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.shop import restock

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
    result = restock.add(conn, "market", "grain", 5, sysop=True)
    assert result["success"] is True
    assert result["count"] == 9
    select, update = cur.execute.call_args_list[0], cur.execute.call_args_list[1]
    assert "for update" in select.args[0]
    assert "shop.__shop_storage" in update.args[0]
    assert update.args[1][:3] == (9, "market", "grain")


@pytest.mark.unit
def test_an_item_the_shop_has_no_row_for_is_refused():
    conn, cur = _conn(None)
    result = restock.add(conn, "market", "grain", 5, sysop=True)
    assert result["success"] is False
    assert len(cur.execute.call_args_list) == 1


@pytest.mark.unit
def test_restock_takes_no_coins():
    conn, cur = _conn({"count": 1})
    restock.add(conn, "market", "grain", 5, sysop=True)
    assert not any("bank." in c.args[0] for c in cur.execute.call_args_list)
