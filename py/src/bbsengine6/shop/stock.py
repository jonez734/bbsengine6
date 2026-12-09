"""Stock for any shop: the count of an item a shop holds, in shop.__shop_storage. A shop is named by its moniker.

Works with dict or tuple rows. Changing stock goes through the trade core's explicit-delta adapter, not here."""


def _count_of(row):
    if row is None:
        return None
    return row["count"] if isinstance(row, dict) else row[0]


def count(conn, shop: str, item: str):
    """How many of ``item`` the shop holds, or None if it has no stock row for that item."""
    with conn.cursor() as cur:
        cur.execute("select count from shop.__shop_storage where shopmoniker = %s and itemmoniker = %s",
                    (shop, item))
        return _count_of(cur.fetchone())


def can_cover(stock_count: int, count: int) -> bool:
    """A sale of ``count`` needs the stock to hold at least that many."""
    return int(stock_count) >= int(count)


def lock(conn, shop: str, item: str) -> None:
    """Lock the shop's stock row for ``item`` for the rest of the transaction. Refused (LookupError) if it has none."""
    with conn.cursor() as cur:
        cur.execute("select count from shop.__shop_storage where shopmoniker = %s and itemmoniker = %s for update",
                    (shop, item))
        if _count_of(cur.fetchone()) is None:
            raise LookupError(f"the {shop} has no {item} stock row")


def check(conn, shop: str, item: str, delta: int):
    """``delta`` is the change in the player's holding, as trade_core passes it. The shop moves the other way: a
    player's buy (delta > 0) takes stock out. None if the shop can cover it; otherwise the refusal message."""
    have = count(conn, shop, item)
    if have is None:
        return f"the {shop} has no {item} stock row"
    if int(have) - int(delta) < 0:
        return f"the {shop} has only {have} {item} left"
    return None


def apply(conn, shop: str, item: str, delta: int) -> None:
    """Move the shop's stock for ``item`` opposite to ``delta``, the player's change. Call under lock() and after check()."""
    with conn.cursor() as cur:
        cur.execute("update shop.__shop_storage set count = count - %s, dateupdated = now() "
                    "where shopmoniker = %s and itemmoniker = %s", (int(delta), shop, item))
