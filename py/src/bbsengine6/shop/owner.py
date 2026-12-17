"""Assign and clear the owner of any shop (the shared shop.__shop record). Sysop only.

The owner is an engine member: shop.__shop.ownermoniker references engine.__member, and the assign path checks the name
is a member before writing. A shop is named by its moniker; nothing here names one. Works with dict or tuple rows.
"""

from datetime import datetime, timezone

import psycopg

from bbsengine6 import database


def assign(conn, shop: str, playermoniker: str, sysop: bool, *, args=None) -> dict:
    """Make ``playermoniker`` the owner of ``shop``. Refused for a non-sysop or a name that is not an engine member."""
    if sysop is not True:
        return {"success": False, "message": "only a sysop may change a shop's owner"}
    with conn.cursor() as cur:
        database.execute(cur, database.query(
            "select 1 from $engine.__member where moniker = :moniker",
            args=args,
            moniker=playermoniker,
        ))
        if cur.fetchone() is None:
            return {"success": False, "message": f"no member named {playermoniker}"}
        database.execute(cur, database.query(
            "select moniker from shop.__shop where moniker = :shop",
            shop=shop,
        ))
        if cur.fetchone() is None:
            return {"success": False, "message": f"no shop named {shop}"}
    try:
        updated = database.update(
            args,
            "shop.__shop",
            shop,
            {"ownermoniker": playermoniker, "dateupdated": datetime.now(timezone.utc)},
            primarykey="moniker",
            conn=conn,
            commit=False,
            raise_on_error=True,
        )
    except psycopg.Error as e:
        return {"success": False, "message": str(e).splitlines()[0]}
    if updated is not True:
        return {"success": False, "message": f"no shop named {shop}"}
    return {"success": True, "message": f"{shop} is owned by {playermoniker}"}


def clear(conn, shop: str, sysop: bool, *, args=None) -> dict:
    """Clear ``shop``'s owner: the shop is unowned. Sysop only."""
    if sysop is not True:
        return {"success": False, "message": "only a sysop may change a shop's owner"}
    try:
        updated = database.update(
            args,
            "shop.__shop",
            shop,
            {"ownermoniker": None, "dateupdated": datetime.now(timezone.utc)},
            primarykey="moniker",
            conn=conn,
            commit=False,
            raise_on_error=True,
        )
    except psycopg.Error as e:
        return {"success": False, "message": str(e).splitlines()[0]}
    if updated is not True:
        return {"success": False, "message": f"no shop named {shop}"}
    return {"success": True, "message": f"{shop} has no owner"}
