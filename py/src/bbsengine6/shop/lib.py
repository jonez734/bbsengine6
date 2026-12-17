"""The shared shop record (shop.__shop) as a dataclass, and ensure_shop to create it. Any shop, by moniker.

A shop is named by its moniker and holds its bank account, its owner (an engine member, or none), and its module path.
bbsengine6 never creates a bank account: the caller creates the account before it calls ensure_shop, because the
shop row references it. ensure_shop does not commit; the caller owns the transaction.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from bbsengine6 import database

STATUSES = ("open", "closed")
COLUMNS = ("moniker", "bankaccount", "modulepath", "ownermoniker", "status", "datecreated", "dateupdated")


@dataclass
class ShopRecord:
    moniker: str
    bankaccount: str
    modulepath: str
    ownermoniker: Optional[str] = None
    status: str = "open"
    datecreated: Optional[datetime] = None
    dateupdated: Optional[datetime] = None

    def __post_init__(self):
        if not isinstance(self.moniker, str) or not self.moniker.strip():
            raise ValueError("a shop needs a moniker")
        if not isinstance(self.bankaccount, str) or not self.bankaccount.strip():
            raise ValueError(f"shop {self.moniker!r} needs a bank account")
        if self.status not in STATUSES:
            raise ValueError(f"shop {self.moniker!r} status must be one of {STATUSES}, not {self.status!r}")

    @classmethod
    def from_row(cls, row):
        """Build a record from one shop.__shop row: a dict row by column name, or a tuple in COLUMNS order."""
        values = {c: row.get(c) for c in COLUMNS} if isinstance(row, dict) else dict(zip(COLUMNS, row))
        return cls(**values)


def ensure_shop(conn, moniker: str, bankaccount: str, modulepath: str, ownermoniker: Optional[str] = None) -> ShopRecord:
    """Create the shop's shared record if it is missing, and return it. A rerun finds the row and changes nothing.

    Validates before it writes. The bank account must already exist on ``conn``: it is checked there first, and a
    missing account is refused before the shop row is written. This function does not create the account, and it does
    not commit.
    """
    rec = ShopRecord(moniker=moniker, bankaccount=bankaccount, modulepath=modulepath, ownermoniker=ownermoniker)
    with conn.cursor() as cur:
        # The shop row references the account, so the account must be visible on this same connection first. The
        # check runs on the caller's conn; a missing account is refused here rather than failing the insert.
        database.execute(cur, database.query(
            "select moniker from bank.__account where moniker = :bankaccount",
            bankaccount=rec.bankaccount,
        ))
        if cur.fetchone() is None:
            raise ValueError(
                f"shop {rec.moniker!r} needs bank account {rec.bankaccount!r}, which does not exist on this connection"
            )
    result = database.insert(
        None,
        "shop.__shop",
        {"moniker": rec.moniker, "bankaccount": rec.bankaccount, "ownermoniker": rec.ownermoniker,
         "status": rec.status, "modulepath": rec.modulepath},
        primarykey="moniker",
        returnid=False,
        conn=conn,
        commit=False,
        on_conflict="nothing",
        conflict="moniker",
        raise_on_error=True,
    )
    if result is not True:
        raise RuntimeError(f"could not create Shop record {moniker}")
    with conn.cursor() as cur:
        database.execute(cur, database.query(
            "select moniker, bankaccount, modulepath, ownermoniker, status, datecreated, dateupdated "
            "from shop.__shop where moniker = :moniker",
            moniker=moniker,
        ))
        row = cur.fetchone()
    if row is None:
        raise LookupError(f"Shop record {moniker} is missing after ensure")
    return ShopRecord.from_row(row)
