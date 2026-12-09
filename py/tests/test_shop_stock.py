"""bbsengine6.shop.stock: the count of an item a shop holds, in shop.__shop_storage. Any shop by moniker; names no shop."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.shop import stock

SRC = Path(stock.__file__).read_text(encoding="utf-8")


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
def test_count_reads_the_shared_stock_table_for_the_named_shop_and_item():
    conn, cur = _conn({"count": 7})
    assert stock.count(conn, "market", "grain") == 7
    sql, params = cur.execute.call_args.args
    assert "shop.__shop_storage" in sql
    assert params == ("market", "grain")


@pytest.mark.unit
def test_count_is_none_when_the_shop_has_no_row_for_the_item():
    conn, _ = _conn(None)
    assert stock.count(conn, "market", "grain") is None


@pytest.mark.unit
def test_count_accepts_a_tuple_row():
    conn, _ = _conn((4,))
    assert stock.count(conn, "market", "grain") == 4


@pytest.mark.unit
def test_lock_takes_the_row_for_update_and_refuses_a_missing_row():
    conn, cur = _conn({"count": 5})
    stock.lock(conn, "market", "grain")
    sql, params = cur.execute.call_args.args
    assert "for update" in sql
    assert params == ("market", "grain")
    conn, _ = _conn(None)
    with pytest.raises(LookupError):
        stock.lock(conn, "market", "grain")


@pytest.mark.unit
def test_check_refuses_a_player_buy_the_shop_cannot_cover_and_passes_one_it_can():
    conn, _ = _conn({"count": 2})
    assert stock.check(conn, "market", "grain", delta=3) is not None
    conn, _ = _conn({"count": 5})
    assert stock.check(conn, "market", "grain", delta=3) is None


@pytest.mark.unit
def test_apply_takes_a_player_buy_out_of_the_shop():
    conn, cur = _conn(None)
    stock.apply(conn, "market", "grain", delta=3)
    sql, params = cur.execute.call_args.args
    assert "count = count - %s" in sql
    assert params == (3, "market", "grain")
