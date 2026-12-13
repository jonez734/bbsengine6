"""A shop's side of a buy or a sell, for any shop by moniker.

The shop sells at shop.__shop_item.price (a player's buy) and buys back at shop.__shop_item.buyprice (a player's sell).
The price is read under the item's stock lock, and the player's confirmed unit price must still match it: a price
changed after the confirm refuses the trade. The shop's stock is checked and moved here, through shop.stock.

The coin movement is the caller's: a game passes in a coin_leg callable, called as coin_leg(total, direction) once the
stock is known to move. If it refuses, the stock is not changed. This module names no game and no player table.

The caller owns the connection and the transaction: nothing here commits or rolls back.
"""

from . import stock


class TradeRefused(Exception):
    """The trade cannot happen. ``price_changed`` and ``unit`` are set when the price moved since the player confirmed."""

    def __init__(self, message: str, price_changed: bool = False, unit=None):
        super().__init__(message)
        self.price_changed = price_changed
        self.unit = unit


_PRICE_COLUMN = {"buy": "price", "sell": "buyprice"}


def _price_unit(conn, item: str, direction: str):
    """The item's unit price for this direction, or None when the shop does not trade it."""
    column = _PRICE_COLUMN[direction]
    with conn.cursor() as cur:
        cur.execute(f"select {column} as unit from shop.__shop_item where moniker = %s and status = 'open'", (item,))
        row = cur.fetchone()
    if row is None:
        return None
    return int(row["unit"] if isinstance(row, dict) else row[0])


def _trade(conn, shop: str, item: str, count: int, direction: str, confirmed_unit: int, coin_leg) -> dict:
    if int(count) < 1:
        raise TradeRefused("at least one")

    # Lock the stock row first: the price and the count are read while nothing else can change them.
    stock.lock(conn, shop, item)

    current = _price_unit(conn, item, direction)
    if current is None:
        raise TradeRefused(f"the {shop} does not trade {item}")
    if current != int(confirmed_unit):
        raise TradeRefused(f"the price changed to {current} each; confirm again", price_changed=True, unit=current)

    # delta is the player's change in the item. A buy takes stock out of the shop; a sell puts it in.
    delta = int(count) if direction == "buy" else -int(count)
    refusal = stock.check(conn, shop, item, delta)
    if refusal is not None:
        raise TradeRefused(refusal)

    total = int(count) * current
    moved = coin_leg(total, direction)
    if not moved or moved.get("success") is not True:
        raise TradeRefused((moved or {}).get("message", "the coins cannot move"))

    stock.apply(conn, shop, item, delta)
    return {"success": True, "message": f"{direction} {count} {item} for {total}", "total": total, "unit": current}


def buy(conn, shop: str, item: str, count: int, confirmed_unit: int, coin_leg) -> dict:
    """The player buys ``count`` of ``item`` from ``shop`` at the sale price they confirmed."""
    return _trade(conn, shop, item, count, "buy", confirmed_unit, coin_leg)


def sell(conn, shop: str, item: str, count: int, confirmed_unit: int, coin_leg) -> dict:
    """The player sells ``count`` of ``item`` to ``shop`` at the buy-back price they confirmed."""
    return _trade(conn, shop, item, count, "sell", confirmed_unit, coin_leg)
