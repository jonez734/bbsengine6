"""completemoniker - tab completion of existing monikers at a prompt.

A callable that follows inputstring's completer contract: called as
``completer(word, curpos=..., **kwargs)`` and returns a list of strings.

Matching is a case-insensitive prefix match (the columns are citext). The
table and columns are quoted through ``psycopg.sql.Identifier``, never spliced
into the SQL as text.
"""

from psycopg import sql


class completemoniker:
    """Complete a word against one or more columns of a table.

    Args:
        conn: an open psycopg connection (used for the query only).
        table: schema-qualified table name, e.g. ``"engine.__member"``.
        columns: column names to match against, e.g. ``["moniker"]``.
    """

    def __init__(self, conn, table: str, columns: list[str]):
        self.conn = conn
        self.table = table
        self.columns = list(columns)

    def _table_identifier(self):
        schema, _, name = self.table.rpartition(".")
        if schema:
            return sql.Identifier(schema, name)
        return sql.Identifier(name)

    def _query(self, word: str):
        table = self._table_identifier()
        selects = [
            sql.SQL("select distinct {col} as value from {tbl} where {col} like %s").format(
                col=sql.Identifier(col), tbl=table
            )
            for col in self.columns
        ]
        union = sql.SQL(" union ").join(selects)
        query = sql.SQL("select value from ({u}) as m order by value").format(u=union)
        # One LIKE per column, so one parameter per column.
        return query, (f"{word}%",) * len(self.columns)

    def __call__(self, word: str, **kwargs) -> list[str]:
        if not self.columns:
            return []
        query, params = self._query(word or "")
        with self.conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
        # union dedupes exact strings only; columns are citext, so drop case-only repeats too.
        seen: set[str] = set()
        out: list[str] = []
        for row in rows:
            value = row[0]
            key = value.lower()
            if key not in seen:
                seen.add(key)
                out.append(value)
        return out
