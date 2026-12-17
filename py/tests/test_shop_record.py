"""bbsengine6.shop.record reads any shop's record from the shared shop.__shop table by moniker. It names no shop."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.shop import record

SRC = Path(record.__file__).read_text(encoding="utf-8")


def _sql_text(query):
    return query.as_string(None) if hasattr(query, "as_string") else str(query)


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
def test_bank_account_is_read_for_the_named_shop():
    conn, cur = _conn({"bankaccount": "barbarians_bank"})
    assert record.bank_account(conn, "market") == "barbarians_bank"
    assert "'market'" in _sql_text(cur.execute.call_args.args[0])


@pytest.mark.unit
def test_an_unknown_shop_has_no_bank_account():
    conn, _ = _conn(None)
    assert record.bank_account(conn, "nope") is None


@pytest.mark.unit
def test_owner_is_read_for_the_named_shop():
    conn, _ = _conn({"ownermoniker": "zz_owner"})
    assert record.owner(conn, "ironworks") == "zz_owner"


@pytest.mark.unit
def test_the_readers_accept_tuple_rows():
    conn, _ = _conn(("barbarians_bank",))
    assert record.bank_account(conn, "market") == "barbarians_bank"
    conn, _ = _conn(("zz_owner",))
    assert record.owner(conn, "ironworks") == "zz_owner"
