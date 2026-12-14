"""bbsengine6.shop.items.ensure_items: write any shop's items and stock, once, on the caller's connection.

Generic: it names no game and no shop. A row that already exists is left alone. A negative stock is refused before any
write. A failed write raises (raise_on_error), so an install stops rather than passing silently.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.shop import items
from bbsengine6.shop.items import ensure_items

SRC = Path(items.__file__).read_text(encoding="utf-8")


def _args():
    return MagicMock(debug=False, databasename="zoid6test")


@pytest.mark.unit
def test_the_module_names_no_game_and_no_shop():
    for word in ("empyre", "ironworks", "market", "barbarians", "casino"):
        assert word not in SRC.lower(), word


@pytest.mark.unit
def test_no_hotkey_is_written_or_read():
    """A note that items carry no hotkey is documentation; the code must not write or select one."""
    import ast

    code = "".join(
        ast.unparse(n) for n in ast.parse(SRC).body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))
    )
    assert "hotkey" not in code.lower()


@pytest.mark.unit
def test_each_item_is_written_with_on_conflict_nothing_on_the_caller_conn():
    conn = MagicMock()
    with patch.object(items, "database") as db:
        ensure_items(_args(), conn, "anyshop", {"widget": {"price": 4, "buyprice": 2, "stock": 10}})
    item = [c for c in db.insert.call_args_list if c.args[1] == "shop.__shop_item"][0]
    assert item.kwargs["on_conflict"] == "nothing"
    assert item.kwargs["conflict"] == ["moniker"]
    assert item.kwargs["conn"] is conn


@pytest.mark.unit
def test_the_stock_row_names_the_given_shop():
    conn = MagicMock()
    with patch.object(items, "database") as db:
        ensure_items(_args(), conn, "anyshop", {"widget": {"price": 4, "buyprice": 2, "stock": 10}})
    stock = [c for c in db.insert.call_args_list if c.args[1] == "shop.__shop_storage"][0]
    row = stock.args[2]
    assert row["shopmoniker"] == "anyshop" and row["itemmoniker"] == "widget" and row["count"] == 10
    assert stock.kwargs["conflict"] == ["shopmoniker", "itemmoniker"]


@pytest.mark.unit
def test_a_negative_stock_is_refused_before_any_write():
    with patch.object(items, "database") as db:
        with pytest.raises(ValueError, match="stock"):
            ensure_items(_args(), MagicMock(), "anyshop", {"widget": {"price": 4, "buyprice": 2, "stock": -1}})
    db.insert.assert_not_called()


@pytest.mark.unit
def test_writes_raise_on_failure_and_do_not_commit():
    conn = MagicMock()
    with patch.object(items, "database") as db:
        ensure_items(_args(), conn, "anyshop", {"widget": {"price": 4, "buyprice": 2, "stock": 1}})
    for c in db.insert.call_args_list:
        assert c.kwargs["raise_on_error"] is True
        assert c.kwargs["commit"] is False


@pytest.mark.unit
def test_each_row_is_stamped_with_a_real_update_time():
    conn = MagicMock()
    with patch.object(items, "database") as db:
        ensure_items(_args(), conn, "anyshop", {"widget": {"price": 4, "buyprice": 2, "stock": 1}})
    for c in db.insert.call_args_list:
        assert c.args[2]["dateupdated"] is not None
