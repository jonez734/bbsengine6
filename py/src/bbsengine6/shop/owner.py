"""Assign and clear the owner of any shop (the shared shop.__shop record). Sysop only.

The owner is an engine member: shop.__shop.ownermoniker references engine.__member, and the assign path checks the name
is a member before writing. A shop is named by its moniker; nothing here names one. Works with dict or tuple rows.
"""

import psycopg


def assign(conn, shop: str, playermoniker: str, sysop: bool) -> dict:
    """Make ``playermoniker`` the owner of ``shop``. Refused for a non-sysop or a name that is not an engine member."""
    if sysop is not True:
        return {"success": False, "message": "only a sysop may change a shop's owner"}
    with conn.cursor() as cur:
        cur.execute("select 1 from engine.__member where moniker = %s", (playermoniker,))
        if cur.fetchone() is None:
            return {"success": False, "message": f"no member named {playermoniker}"}
        try:
            cur.execute("update shop.__shop set ownermoniker = %s, dateupdated = now() where moniker = %s",
                        (playermoniker, shop))
        except psycopg.Error as e:
            conn.rollback()
            return {"success": False, "message": str(e).splitlines()[0]}
    return {"success": True, "message": f"{shop} is owned by {playermoniker}"}


def clear(conn, shop: str, sysop: bool) -> dict:
    """Clear ``shop``'s owner: the shop is unowned. Sysop only."""
    if sysop is not True:
        return {"success": False, "message": "only a sysop may change a shop's owner"}
    with conn.cursor() as cur:
        cur.execute("update shop.__shop set ownermoniker = null, dateupdated = now() where moniker = %s", (shop,))
    return {"success": True, "message": f"{shop} has no owner"}
