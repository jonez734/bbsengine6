"""Read a shop's record from the shared shop.__shop table. Any shop, by moniker.

Works with either row type: a dict cursor (database.cursor) or a plain tuple cursor.
"""


def _column(row, name: str, position: int):
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get(name)
    return row[position]


def bank_account(conn, moniker: str):
    """The bank account a shop trades through, or None if the shop has no record."""
    with conn.cursor() as cur:
        cur.execute("select bankaccount from shop.__shop where moniker = %s", (moniker,))
        return _column(cur.fetchone(), "bankaccount", 0)


def owner(conn, moniker: str):
    """The shop's owner (an engine member moniker), or None."""
    with conn.cursor() as cur:
        cur.execute("select ownermoniker from shop.__shop where moniker = %s", (moniker,))
        return _column(cur.fetchone(), "ownermoniker", 0)
