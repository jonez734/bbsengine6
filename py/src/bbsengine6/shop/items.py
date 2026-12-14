"""Write a shop's items and their starting stock, for any shop.

The item rows (shop.__shop_item) and the shop's stock rows (shop.__shop_storage) are generic: any game can offer items
in any shop. Each write is on the caller's connection and does not commit, so an install is one transaction. A row that
already exists is left alone, so a rerun changes nothing. Failed writes raise, so the caller stops.

Items carry no hotkey: a key is menu UI, not shared item data.
"""

from datetime import datetime, timezone
from typing import Any

from bbsengine6 import database


def ensure_items(args: Any, conn: Any, shop: str, items: dict) -> None:
    """Write each item and the shop's stock of it, once.

    ``items`` maps an item moniker to {"price": int, "buyprice": int, "stock": int}. Stock must be zero or more; a
    negative count is refused before any write.
    """
    for name, spec in items.items():
        stock = int(spec.get("stock", 0) or 0)
        if stock < 0:
            raise ValueError(f"{shop} item {name!r} stock must be zero or more, not {stock}")
        stamp = datetime.now(timezone.utc)
        database.insert(
            args,
            "shop.__shop_item",
            {
                "moniker": name,
                "status": "open",
                "dateupdated": stamp,
                "modulepath": shop,
                "price": int(spec["price"]),
                "buyprice": int(spec["buyprice"]),
            },
            conn=conn,
            returnid=False,
            commit=False,
            on_conflict="nothing",
            conflict=["moniker"],
            raise_on_error=True,
        )
        database.insert(
            args,
            "shop.__shop_storage",
            {
                "shopmoniker": shop,
                "itemmoniker": name,
                "count": stock,
                "dateupdated": stamp,
                "modulepath": shop,
            },
            conn=conn,
            returnid=False,
            commit=False,
            on_conflict="nothing",
            conflict=["shopmoniker", "itemmoniker"],
            raise_on_error=True,
        )
