"""The shop item and stock tables live in bbsengine6 (shop schema), keyed to the shared record shop.__shop.

Pinned against the SQL files, so a fresh install and the migration agree. The item table carries no owner column and
the stock table references shop.__shop, not the empyre town row.
"""

import re
from pathlib import Path

import pytest

SQL = Path(__file__).resolve().parents[1] / "src" / "bbsengine6" / "sql"


def _text(name):
    return (SQL / name).read_text(encoding="utf-8")


@pytest.mark.unit
def test_the_item_table_has_price_and_buyprice_and_no_hotkey():
    """Keys are menu UI (the prompt, or menu_next later), not shared item data. The item table holds price and buyprice.
    Comments are ignored: a note that there is no hotkey is documentation, not a column."""
    text = _text("shop_item.sql")
    sql = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))
    assert "create table if not exists shop.__shop_item" in sql
    assert re.search(r'"price"\s+bigint', sql)
    assert re.search(r'"buyprice"\s+bigint', sql)
    assert "hotkey" not in sql


@pytest.mark.unit
def test_the_item_view_has_no_hotkey():
    assert "hotkey" not in _text("shop_item_view.sql")


@pytest.mark.unit
def test_the_item_table_has_no_owner_column():
    text = _text("shop_item.sql")
    assert "ownermoniker" not in text


@pytest.mark.unit
def test_the_stock_table_is_keyed_to_the_shared_shop_record_and_the_item_table():
    text = _text("shop_storage.sql")
    assert "create table if not exists shop.__shop_storage" in text
    assert "primary key (\"shopmoniker\", \"itemmoniker\")" in text.replace("\n", " ") or \
        "primary key (shopmoniker, itemmoniker)" in text.replace("\n", " ")
    flat = " ".join(text.split())
    assert "references shop.__shop(moniker)" in flat
    assert "references shop.__shop_item(moniker)" in flat
    assert "on delete cascade" in flat
    assert '"count" bigint not null default 0 check ("count" >= 0)' in flat


@pytest.mark.unit
def test_the_stock_table_does_not_reference_the_empyre_town_row():
    assert "empyre" not in _text("shop_storage.sql")


@pytest.mark.unit
def test_both_views_add_the_viewers_local_time():
    for name, table in (("shop_item_view.sql", "shop.__shop_item"), ("shop_storage_view.sql", "shop.__shop_storage")):
        text = _text(name)
        assert f"from {table}" in text
        assert "dateupdatedlocal" in text
        assert "drop view if exists" in text


@pytest.mark.unit
def test_checkbank_creates_the_item_and_stock_objects_in_dependency_order():
    from bbsengine6.backend import checkbank
    names = [cls for cls, _ in checkbank.BANK_CLASSES]
    assert names.index("shop.__shop") < names.index("shop.__shop_item") < names.index("shop.__shop_storage")
    assert names.index("shop.__shop_item") < names.index("shop.shop_item")
    assert names.index("shop.__shop_storage") < names.index("shop.shop_storage")


@pytest.mark.unit
def test_the_drop_file_drops_the_item_and_stock_views_before_recreate():
    text = _text("drop_views_for_recreate.sql")
    assert "shop.shop_item" in text
    assert "shop.shop_storage" in text
