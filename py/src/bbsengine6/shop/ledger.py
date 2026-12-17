"""A shop's accounting log: the ledger rows whose shopmoniker is that shop (bank.__transaction), newest first.

Filtering on the shop column, not the account, keeps two shops on one account apart. Works with dict or tuple rows;
returns dicts.
"""

from bbsengine6 import database

_COLUMNS = ("transactiontype", "amount", "description", "dateposted")


def _as_dict(row) -> dict:
    if isinstance(row, dict):
        return row
    return dict(zip(_COLUMNS, row))


def entries(conn, shop: str, limit: int = 50) -> list:
    """The shop's most recent ledger rows, newest first. An empty log is an empty list."""
    with conn.cursor() as cur:
        database.execute(cur, database.query(
            "select transactiontype, amount, description, dateposted from bank.__transaction "
            "where shopmoniker = :shop order by dateposted desc, id desc limit :limit",
            shop=shop,
            limit=int(limit),
        ))
        return [_as_dict(r) for r in cur.fetchall()]
