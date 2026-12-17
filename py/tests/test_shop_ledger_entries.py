"""bbsengine6.shop.ledger reads a shop's accounting log: ledger rows whose shopmoniker is that shop, newest first. It
names no shop, and it filters on the shop column, not the account, so two shops on one account stay apart."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.shop import ledger

SRC = Path(ledger.__file__).read_text(encoding="utf-8")


def _sql_text(query):
    return query.as_string(None) if hasattr(query, "as_string") else str(query)


def _conn(rows):
    cur = MagicMock()
    cur.fetchall.return_value = rows
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur


@pytest.mark.unit
def test_the_module_names_no_shop_and_no_empyre_table():
    assert "ironworks" not in SRC
    assert "barbarians" not in SRC
    assert "empyre" not in SRC


@pytest.mark.unit
def test_rows_are_filtered_by_the_shop_column_not_the_account():
    conn, cur = _conn([])
    ledger.entries(conn, "market", limit=20)
    sql = _sql_text(cur.execute.call_args.args[0])
    assert "shopmoniker = 'market'" in sql
    assert "accountid" not in sql


@pytest.mark.unit
def test_entries_are_newest_first_and_limited():
    conn, cur = _conn([])
    ledger.entries(conn, "market", limit=20)
    sql = _sql_text(cur.execute.call_args.args[0])
    assert "order by dateposted desc" in sql.lower()
    assert "limit 20" in sql.lower()


@pytest.mark.unit
def test_an_empty_log_is_an_empty_list():
    conn, _ = _conn([])
    assert ledger.entries(conn, "market", limit=20) == []


@pytest.mark.unit
def test_dict_and_tuple_rows_are_both_returned_as_dicts():
    conn, _ = _conn([("sale", 6, "sold 3 cannonballs", "2026-01-01")])
    out = ledger.entries(conn, "ironworks", limit=5)
    assert out[0]["transactiontype"] == "sale"
    assert out[0]["amount"] == 6
