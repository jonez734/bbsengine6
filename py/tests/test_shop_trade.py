"""bbsengine6.shop.trade: the shop's side of a buy or a sell, for any shop by moniker.

The shop's side is generic: it reads the item's price from shop.__shop_item under the item's stock lock, refuses a
price that changed since the player confirmed it, checks and moves the shop's stock, and reports what the shop's
account must move. The player's coins and items belong to the caller (a game passes its own coin leg in), so this
module names no game and no player table.

These tests use a fake connection and a fake coin leg, so they pin the rules and the order, not a live database.
"""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.shop import trade
from bbsengine6.shop.trade import TradeRefused, buy, sell

SRC = Path(trade.__file__).read_text(encoding="utf-8")


def _sql_text(query):
    text = query.as_string(None) if hasattr(query, "as_string") else str(query)
    return text.replace('"', "")


def _conn(price_row=None, stock_row=None):
    """A connection whose cursor returns ``price_row`` for the item price and ``stock_row`` for the stock count."""
    cur = MagicMock()
    rows = {"price": price_row, "stock": stock_row}
    calls = []

    def execute(sql, params=None):
        text = _sql_text(sql)
        calls.append((text, params))
        if "shop.__shop_item" in text:
            cur.fetchone.return_value = rows["price"]
        elif "shop.__shop_storage" in text:
            cur.fetchone.return_value = rows["stock"]
        else:
            cur.fetchone.return_value = None

    cur.execute.side_effect = execute
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur, calls


def _coin_leg(ok=True, message="ok"):
    """A fake coin leg: records the call and returns the outcome the caller would get from the bank."""
    leg = MagicMock(return_value={"success": ok, "message": message})
    return leg


# ---- the module names no game and no player table --------------------------

@pytest.mark.unit
def test_the_module_names_no_game_and_no_player_table():
    for word in ("ironworks", "market", "barbarians", "empyre", "casino", "resources", "__player"):
        assert word not in SRC, word


@pytest.mark.unit
def test_trade_refused_is_an_exception_type():
    assert issubclass(TradeRefused, Exception)


# ---- buy: the shop sells, the player buys ----------------------------------

@pytest.mark.unit
def test_a_buy_takes_the_stock_out_and_charges_the_sale_price():
    conn, cur, calls = _conn(price_row={"unit": 40, "price": 40}, stock_row={"count": 10})
    leg = _coin_leg()
    result = buy(conn, "ironworks", "cannonball", 3, confirmed_unit=40, coin_leg=leg)
    assert result["success"] is True
    leg.assert_called_once()
    args = leg.call_args.args
    assert args[0] == 3 * 40  # the total moved is count * unit price


@pytest.mark.unit
def test_a_buy_reduces_the_shop_stock_by_the_count():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    buy(conn, "ironworks", "cannonball", 3, confirmed_unit=40, coin_leg=_coin_leg())
    updates = [(s, p) for s, p in calls if "update shop.__shop_storage" in s.lower()]
    assert updates, "the stock must be updated"
    assert 7 in updates[-1][1] or -3 in updates[-1][1] or 3 in updates[-1][1]


@pytest.mark.unit
def test_a_buy_is_refused_when_the_shop_has_too_little_stock():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 2})
    leg = _coin_leg()
    with pytest.raises(TradeRefused, match="only 2"):
        buy(conn, "ironworks", "cannonball", 3, confirmed_unit=40, coin_leg=leg)
    leg.assert_not_called()


@pytest.mark.unit
def test_a_buy_is_refused_for_an_item_the_shop_does_not_trade():
    conn, cur, calls = _conn(price_row=None, stock_row={"count": 10})
    with pytest.raises(TradeRefused, match="does not trade"):
        buy(conn, "ironworks", "unobtainium", 1, confirmed_unit=40, coin_leg=_coin_leg())


# ---- sell: the player sells, the shop buys back ----------------------------

@pytest.mark.unit
def test_a_sell_adds_the_stock_and_pays_the_buyback_price():
    conn, cur, calls = _conn(price_row={"unit": 25}, stock_row={"count": 10})
    leg = _coin_leg()
    result = sell(conn, "ironworks", "cannonball", 4, confirmed_unit=25, coin_leg=leg)
    assert result["success"] is True
    assert leg.call_args.args[0] == 4 * 25


@pytest.mark.unit
def test_a_sell_reads_the_buyback_column_not_the_sale_price():
    conn, cur, calls = _conn(price_row={"unit": 25}, stock_row={"count": 10})
    sell(conn, "ironworks", "cannonball", 1, confirmed_unit=25, coin_leg=_coin_leg())
    price_sql = [s for s, _ in calls if "shop.__shop_item" in s]
    assert any("buyprice" in s for s in price_sql)


@pytest.mark.unit
def test_a_buy_reads_the_sale_price_column():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    buy(conn, "ironworks", "cannonball", 1, confirmed_unit=40, coin_leg=_coin_leg())
    price_sql = [s for s, _ in calls if "shop.__shop_item" in s]
    assert any("price as unit" in s for s in price_sql)


# ---- the price must still be the one the player confirmed -------------------

@pytest.mark.unit
def test_a_changed_price_is_refused_and_nothing_is_moved():
    conn, cur, calls = _conn(price_row={"unit": 50}, stock_row={"count": 10})
    leg = _coin_leg()
    with pytest.raises(TradeRefused) as e:
        buy(conn, "ironworks", "cannonball", 1, confirmed_unit=40, coin_leg=leg)
    assert e.value.price_changed is True
    assert e.value.unit == 50
    leg.assert_not_called()
    assert not any("update shop.__shop_storage" in s.lower() for s, _ in calls)


@pytest.mark.unit
def test_a_context_price_resolver_runs_under_the_stock_lock_and_supplies_the_unit():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    resolver = MagicMock(return_value=46)
    leg = _coin_leg()
    result = buy(conn, "market", "grain", 2, confirmed_unit=46, coin_leg=leg, price_resolver=resolver)
    assert result["success"] is True
    assert leg.call_args.args[0] == 92
    assert resolver.call_args.args == (conn, "market", "grain", "buy")
    lock_at = next(i for i, (sql, _) in enumerate(calls) if "for update" in sql)
    price_at = next(i for i, (sql, _) in enumerate(calls) if "shop.__shop_item" in sql)
    assert lock_at < price_at


@pytest.mark.unit
def test_a_context_price_change_refuses_without_moving_coin_or_stock():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    leg = _coin_leg()
    with pytest.raises(TradeRefused) as exc:
        sell(conn, "market", "grain", 2, confirmed_unit=46, coin_leg=leg,
             price_resolver=lambda *_: 47)
    assert exc.value.price_changed is True
    assert exc.value.unit == 47
    leg.assert_not_called()
    assert not any("update shop.__shop_storage" in sql.lower() for sql, _ in calls)


# ---- locking, ordering, and refusals ----------------------------------------

@pytest.mark.unit
def test_the_stock_row_is_locked_before_the_price_is_read():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    buy(conn, "ironworks", "cannonball", 1, confirmed_unit=40, coin_leg=_coin_leg())
    lock_at = next(i for i, (s, _) in enumerate(calls) if "for update" in s)
    price_at = next(i for i, (s, _) in enumerate(calls) if "shop.__shop_item" in s)
    assert lock_at < price_at


@pytest.mark.unit
def test_a_refused_coin_leg_does_not_move_the_stock():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    leg = _coin_leg(ok=False, message="cannot pay")
    with pytest.raises(TradeRefused, match="cannot pay"):
        sell(conn, "ironworks", "cannonball", 1, confirmed_unit=40, coin_leg=leg)
    assert not any("update shop.__shop_storage" in s.lower() for s, _ in calls)


@pytest.mark.unit
def test_a_count_below_one_is_refused():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    with pytest.raises(TradeRefused, match="at least one"):
        buy(conn, "ironworks", "cannonball", 0, confirmed_unit=40, coin_leg=_coin_leg())


@pytest.mark.unit
def test_the_shop_is_named_by_its_moniker_in_every_stock_query():
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    buy(conn, "market", "cannonball", 1, confirmed_unit=40, coin_leg=_coin_leg())
    stock_calls = [(s, params) for s, params in calls if "shop.__shop_storage" in s]
    assert stock_calls
    assert all("'market'" in s or (params is not None and "market" in params) for s, params in stock_calls)


@pytest.mark.unit
def test_the_trade_does_not_commit_or_roll_back_on_its_own():
    """The caller owns the transaction, as in restock and stock."""
    conn, cur, calls = _conn(price_row={"unit": 40}, stock_row={"count": 10})
    buy(conn, "ironworks", "cannonball", 1, confirmed_unit=40, coin_leg=_coin_leg())
    conn.commit.assert_not_called()
    conn.rollback.assert_not_called()
