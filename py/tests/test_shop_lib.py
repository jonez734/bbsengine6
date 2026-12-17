"""bbsengine6.shop.lib: the ShopRecord dataclass and ensure_shop, for any shop by moniker.

The shared shop.__shop row is written here. The bank account is the caller's job: ensure_shop never creates one.
These tests mock the connection, so they pin the rules and the SQL, not a live database.
"""

from dataclasses import fields, is_dataclass
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.shop import lib
from bbsengine6.shop.lib import ShopRecord, ensure_shop

SRC = Path(lib.__file__).read_text(encoding="utf-8")


def _conn(row=None):
    cur = MagicMock()
    cur.fetchone.return_value = row
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur


def _conn_with_account(bankaccount="market_bank"):
    """A connection where the bank account exists: ensure_shop's precondition check finds it, and the shop insert
    does not read a row."""
    cur = MagicMock()
    cur.fetchone.side_effect = [
        {"moniker": bankaccount},
        {"moniker": "market", "bankaccount": bankaccount, "modulepath": "market.main",
         "ownermoniker": None, "status": "open", "datecreated": None, "dateupdated": None},
    ]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur


def _record(**over):
    base = dict(moniker="ironworks", bankaccount="ironworks_bank", modulepath="ironworks.main")
    base.update(over)
    return ShopRecord(**base)


# ---- the dataclass ------------------------------------------------------------

@pytest.mark.unit
def test_shop_record_is_a_dataclass_with_the_shop_columns():
    assert is_dataclass(ShopRecord)
    names = [f.name for f in fields(ShopRecord)]
    assert names == ["moniker", "bankaccount", "modulepath", "ownermoniker", "status", "datecreated", "dateupdated"]


@pytest.mark.unit
def test_owner_defaults_to_none_and_status_to_open():
    rec = _record()
    assert rec.ownermoniker is None
    assert rec.status == "open"


@pytest.mark.unit
def test_an_empty_moniker_is_refused():
    with pytest.raises(ValueError):
        _record(moniker="")


@pytest.mark.unit
def test_a_blank_moniker_is_refused():
    with pytest.raises(ValueError):
        _record(moniker="   ")


@pytest.mark.unit
def test_an_empty_bank_account_is_refused():
    with pytest.raises(ValueError):
        _record(bankaccount="")


@pytest.mark.unit
def test_a_status_outside_the_allowed_set_is_refused():
    with pytest.raises(ValueError):
        _record(status="bankrupt")


@pytest.mark.unit
@pytest.mark.parametrize("status", ["open", "closed"])
def test_an_allowed_status_is_accepted(status):
    assert _record(status=status).status == status


@pytest.mark.unit
def test_from_row_reads_a_dict_row():
    row = {"moniker": "market", "bankaccount": "market_bank", "modulepath": "market.main",
           "ownermoniker": None, "status": "open", "dateupdated": None}
    rec = ShopRecord.from_row(row)
    assert rec.moniker == "market" and rec.bankaccount == "market_bank" and rec.modulepath == "market.main"


@pytest.mark.unit
def test_from_row_reads_a_tuple_row_in_column_order():
    row = ("market", "market_bank", "market.main", None, "open", None)
    rec = ShopRecord.from_row(row)
    assert rec.moniker == "market" and rec.ownermoniker is None and rec.status == "open"


@pytest.mark.unit
def test_the_module_names_no_shop_and_no_empyre_table():
    assert "ironworks" not in SRC
    assert "market" not in SRC
    assert "barbarians" not in SRC
    assert "empyre" not in SRC


# ---- ensure_shop --------------------------------------------------------------

@pytest.mark.unit
def test_ensure_shop_writes_the_shared_record_with_its_bank_account():
    conn, cur = _conn_with_account()
    rec = ensure_shop(conn, "market", "market_bank", "market.main")
    assert isinstance(rec, ShopRecord)
    sqls = [c.args for c in cur.execute.call_args_list]
    inserts = [a for a in sqls if "insert into \"shop\".\"__shop\"" in a[0].as_string(None)]
    assert len(inserts) == 1
    assert inserts[0][1][1] == "market_bank"


@pytest.mark.unit
def test_ensure_shop_never_creates_a_bank_account():
    conn, cur = _conn_with_account()
    ensure_shop(conn, "market", "market_bank", "market.main")
    writes = [c.args[0].as_string(None) for c in cur.execute.call_args_list
              if hasattr(c.args[0], "as_string") and c.args[0].as_string(None).lstrip().lower().startswith(("insert", "update"))]
    assert not any("bank.__account" in w for w in writes), "ensure_shop must not write the bank account"


@pytest.mark.unit
def test_ensure_shop_leaves_the_owner_null_by_default():
    conn, cur = _conn_with_account()
    ensure_shop(conn, "market", "market_bank", "market.main")
    insert = [c.args for c in cur.execute.call_args_list
              if "insert into \"shop\".\"__shop\"" in c.args[0].as_string(None)][0]
    assert None in insert[1]


@pytest.mark.unit
def test_ensure_shop_takes_the_owner_when_given():
    conn, cur = _conn_with_account()
    ensure_shop(conn, "market", "market_bank", "market.main", ownermoniker="alice")
    insert = [c.args for c in cur.execute.call_args_list
              if "insert into \"shop\".\"__shop\"" in c.args[0].as_string(None)][0]
    assert "alice" in insert[1]


@pytest.mark.unit
def test_ensure_shop_does_not_commit_on_its_own():
    """The caller owns the transaction: ensure_shop writes and leaves the commit to whoever opened the connection."""
    conn, _cur = _conn_with_account()
    ensure_shop(conn, "market", "market_bank", "market.main")
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_ensure_shop_refuses_an_empty_moniker_before_writing():
    conn, cur = _conn(row=None)
    with pytest.raises(ValueError):
        ensure_shop(conn, "", "market_bank", "market.main")
    cur.execute.assert_not_called()
