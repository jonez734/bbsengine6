"""Restock a shop's item: a sysop adds stock to an item the shop holds. Takes no coins, and names no shop.

The caller owns the connection and the commit. The row is locked for update, so two restocks cannot race."""


def _count_of(row) -> int:
    return int(row["count"] if isinstance(row, dict) else row[0])


def add(conn, shop: str, item: str, count: int, sysop: bool) -> dict:
    """Add ``count`` of ``item`` to ``shop``'s stock. Sysop only; count must be at least one."""
    if sysop is not True:
        return {"success": False, "message": "only a sysop may restock a shop"}
    if int(count) < 1:
        return {"success": False, "message": "restock at least one"}
    with conn.cursor() as cur:
        cur.execute("select count from shop.__shop_storage where shopmoniker = %s and itemmoniker = %s for update",
                    (shop, item))
        row = cur.fetchone()
        if row is None:
            return {"success": False, "message": f"{shop} has no {item} stock row"}
        new = _count_of(row) + int(count)
        cur.execute("update shop.__shop_storage set count = %s, dateupdated = now() "
                    "where shopmoniker = %s and itemmoniker = %s", (new, shop, item))
    return {"success": True, "message": f"restocked {count} {item}; now {new}", "count": new}
