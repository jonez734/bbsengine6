"""The shop office, generic over any shop (handbook/todo/shop-list-help-office.md).

R restock (sysop only), L accounting log, I detailed inventory, O assign owner (sysop only), X back.
Access: a sysop, or the shop's owner, decided from the shared shop record before any figure is read. A shop is named by
its moniker; nothing here names one.
"""

import argparse

from .. import database, io, member

from . import owner as shop_owner
from . import ledger as shop_ledger
from . import record
from . import restock as shop_restock


def choice_letters(sysop: bool) -> str:
    """The office letters for this role. The owner, who is not a sysop, gets L and I only."""
    return "RLIOX" if sysop else "LIX"


def office_help(**_kw) -> None:
    io.echo("{f6}The office.")
    io.echo("R restock  L ledger  I inventory  O owner (assign or clear)  X back")


def _detailed_inventory(conn, shop: str) -> None:
    io.echo(f"Detailed inventory for {shop}:")
    with conn.cursor() as cur:
        database.execute(cur, database.query(
            "select s.itemmoniker, s.count, i.price, i.buyprice from shop.__shop_storage s "
            "join shop.__shop_item i on i.moniker = s.itemmoniker where s.shopmoniker = :shop "
            "order by s.itemmoniker",
            shop=shop,
        ))
        rows = cur.fetchall()
    for r in rows:
        item, count, price, buy = (r["itemmoniker"], r["count"], r["price"], r["buyprice"]) if isinstance(r, dict) else r
        io.echo(f"  {item:<14} {int(count):>8} {price if price is not None else '-':>8} "
                f"{buy if buy is not None else '-':>8}")


def _ledger(conn, shop: str) -> None:
    io.echo(f"Accounting log for {shop}:")
    rows = shop_ledger.entries(conn, shop, limit=50)
    if not rows:
        io.echo("  No transactions yet.")
    for r in rows:
        io.echo(f"  {str(r['dateposted'])[:19]}  {r['transactiontype']:<18} {int(r['amount']):>8}  {r['description'] or ''}")


def ask_restock(shop: str):
    """Ask which item and how many to add. Returns (item, count), or None if the sysop cancels."""
    item = (io.inputstring(f"{{promptcolor}}Restock which item in '{{valuecolor}}{shop}{{valuecolor}}'? {{inputcolor}}") or "").strip()
    if not item:
        return None
    count = io.inputinteger(f"{{promptcolor}}How many '{{valuecolor}}{item}{{promptcolor}}' to add? {{inputcolor}}", 0)
    if count is None or count < 1:
        return None
    return item, count


def buildargs(args: argparse.Namespace, **kwargs) -> argparse.ArgumentParser | None:
    """The office takes no command-line arguments: the shop and the player come in as keywords. None, as the other modules."""
    return None


def init(args: argparse.Namespace, **kwargs) -> bool | None:
    return True


def access(args: argparse.Namespace, op: str, **kwargs) -> bool | None:
    return True


def main(args: argparse.Namespace, **kwargs) -> bool:
    """Open the office for ``shop``. A sysop, or the shop's owner, may use it; anyone else is refused with no figure read.

    ``member_table`` names the table the owner's completer draws from (a game's player table, or engine.__member). The
    default is engine.__member, so bbsengine6 names no game table. A caller may supply ``owner_sync(conn, shop, owner)``
    to synchronize an application-specific parent record in the same transaction; returning ``{"success": False}``
    refuses and rolls the Shop owner change back.
    """
    player = kwargs.get("player")
    shop = kwargs.get("shop")
    if player is None:
        io.echo("You do not exist! Go Away!", level="error")
        return False
    if not shop:
        io.echo("No shop named.", level="error")
        return False
    pool = kwargs.get("pool")
    owner_sync = kwargs.get("owner_sync")
    sysop = member.checkflag(args, "SYSOP", moniker=player.moniker, **kwargs) is True
    with database.connect(args, pool=pool) as conn:
        if not sysop:
            if record.owner(conn, shop) != player.moniker:
                io.echo("Only a sysop or the owner of this shop may use the office.", level="error")
                return False
        letters = choice_letters(sysop)
        while True:
            choice = io.inputchoice(f"office [{letters}]: ", letters, "X", help=office_help)
            if choice in (None, "", "X"):
                return True
            if choice == "I":
                _detailed_inventory(conn, shop)
            elif choice == "O" and sysop:
                # The name is tab-completed over the player records. The lookup connection serves completion only.
                from ..io.completemoniker import completemoniker
                member_table = kwargs.get("member_table", "engine.__member")
                with database.connect(args, pool=pool) as lookup:
                    answer = io.inputstring("Owner moniker (blank to clear): ",
                                            completer=completemoniker(lookup, member_table, ["moniker"]))
                name = (answer or "").strip()
                result = (shop_owner.assign(conn, shop, name, sysop=True, args=args) if name
                          else shop_owner.clear(conn, shop, sysop=True, args=args))
                if result["success"] and owner_sync is not None:
                    try:
                        synced = owner_sync(conn, shop, name or None)
                        if isinstance(synced, dict) and synced.get("success") is False:
                            result = synced
                    except Exception as e:
                        result = {"success": False, "message": str(e).splitlines()[0]}
                if result["success"]:
                    conn.commit()
                else:
                    conn.rollback()
                io.echo(result["message"], level="success" if result["success"] else "error")
            elif choice == "L":
                _ledger(conn, shop)
            elif choice == "R" and sysop:
                item_count = ask_restock(shop)
                if item_count is not None:
                    item, count = item_count
                    result = shop_restock.add(conn, shop, item, count, sysop=True, args=args)
                    conn.commit()
                    io.echo(result["message"], level="success" if result["success"] else "error")
