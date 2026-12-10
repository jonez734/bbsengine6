"""Restock a shop's item: a sysop adds stock to an item the shop holds, and the shop's own bank account pays for it.

The charge is the item's buy-back price (shop.__shop_item.buyprice) times the count, debited from the shop's account
(shop.__shop.bankaccount). It is one transaction with the stock: the stock row is locked, the account is debited, the ledger
row is written as a shop sale, and the stock is raised. Any refusal leaves the stock and the account unchanged.

The caller owns the connection and the commit. Names no shop.
"""

from .. import bank


def _count_of(row) -> int:
    return int(row["count"] if isinstance(row, dict) else row[0])


def _field(row, name: str, position: int):
    if row is None:
        return None
    return row[name] if isinstance(row, dict) else row[position]


def add(conn, shop: str, item: str, count: int, sysop: bool) -> dict:
    """Add ``count`` of ``item`` to ``shop``'s stock, charged to the shop's account at the item's buyprice.

    Refused with nothing changed when the caller is not a sysop, the count is below one, the shop has no stock row for the
    item, the item has no buy price, or the shop's account cannot pay.
    """
    if sysop is not True:
        return {"success": False, "message": "only a sysop may restock a shop"}
    if int(count) < 1:
        return {"success": False, "message": "restock at least one"}
    n = int(count)
    with conn.cursor() as cur:
        cur.execute("select count from shop.__shop_storage where shopmoniker = %s and itemmoniker = %s for update",
                    (shop, item))
        row = cur.fetchone()
        if row is None:
            return {"success": False, "message": f"{shop} has no {item} stock row"}
        cur.execute("select buyprice from shop.__shop_item where moniker = %s", (item,))
        price_row = cur.fetchone()
        buyprice = _field(price_row, "buyprice", 0)
        if buyprice is None:
            return {"success": False, "message": f"{item} has no buy price, so it cannot be restocked"}
        cur.execute("select bankaccount from shop.__shop where moniker = %s", (shop,))
        account = _field(cur.fetchone(), "bankaccount", 0)
    cost = n * int(buyprice)

    svc = bank.BankService(None)
    debit = svc.remove_funds(account, cost, transaction_type="shop_sale", description=f"restock {n} {item}",
                             conn=conn, shopmoniker=shop)
    if not debit.get("success"):
        return {"success": False, "message": debit.get("message", f"{shop}'s account cannot pay {cost}")}

    new = _count_of(row) + n
    with conn.cursor() as cur:
        cur.execute("update shop.__shop_storage set count = %s, dateupdated = now() "
                    "where shopmoniker = %s and itemmoniker = %s", (new, shop, item))
    return {"success": True, "message": f"restocked {n} {item} for {cost}; now {new}", "count": new, "cost": cost}
