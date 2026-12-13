"""database.insert and database.update: the options the install writes need.

- insert(..., on_conflict="nothing"): idempotent insert; a row that already exists is left alone.
- update(..., where={...}): a guarded update, matching several columns, ANDed.
- raise_on_error=True: a database error is raised to the caller. The default stays False, so existing callers that
  branch on the return value keep working.

A fake connection and cursor record the SQL, so the statements are pinned without a database.
"""

from unittest.mock import MagicMock

import pytest

from bbsengine6 import database


class _Cur:
    def __init__(self, fail=None, returning=None, rowcount=1):
        self.fail = fail
        self.returning = returning
        self.rowcount = rowcount
        self.executed = []
        self._last = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        if self.fail is not None:
            raise self.fail
        text = query.as_string(None) if hasattr(query, "as_string") else str(query)
        self.executed.append((" ".join(text.split()), params))
        self._last = self.returning

    def fetchone(self):
        return self._last


def _conn(fail=None, returning=None, rowcount=1):
    cur = _Cur(fail=fail, returning=returning, rowcount=rowcount)
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


def _args():
    return MagicMock(debug=False, databasename="zoid6test")


# ---- insert(on_conflict="nothing") ---------------------------------------------

@pytest.mark.unit
def test_insert_with_on_conflict_nothing_adds_do_nothing():
    conn, cur = _conn(returning={"id": 1})
    database.insert(_args(), "bank.__account", {"moniker": "empyre_bank", "balance": 0},
                    conn=conn, returnid=False, on_conflict="nothing", conflict=["moniker"], commit=False)
    sql, _ = cur.executed[0]
    assert 'on conflict ("moniker") do nothing' in sql.lower()


@pytest.mark.unit
def test_insert_on_conflict_requires_the_conflict_columns():
    conn, cur = _conn()
    with pytest.raises(ValueError, match="conflict"):
        database.insert(_args(), "bank.__account", {"moniker": "x"}, conn=conn, returnid=False,
                        on_conflict="nothing", raise_on_error=True)


@pytest.mark.unit
def test_insert_without_on_conflict_has_no_conflict_clause():
    conn, cur = _conn(returning={"id": 1})
    database.insert(_args(), "bank.__account", {"moniker": "x"}, conn=conn, commit=False)
    sql, _ = cur.executed[0]
    assert "on conflict" not in sql.lower()


@pytest.mark.unit
def test_insert_on_conflict_rejects_an_unknown_action():
    conn, cur = _conn()
    with pytest.raises(ValueError, match="on_conflict"):
        database.insert(_args(), "bank.__account", {"moniker": "x"}, conn=conn, returnid=False,
                        on_conflict="update", conflict=["moniker"], raise_on_error=True)
    assert cur.executed == []


# ---- update(where=...) -----------------------------------------------------

@pytest.mark.unit
def test_update_where_matches_every_given_column():
    conn, cur = _conn()
    database.update(_args(), "bank.__account", None, {"currency": "coins"},
                    conn=conn, commit=False, where={"moniker": "empyre_bank", "currency": "tokens"})
    sql, params = cur.executed[0]
    assert "where" in sql.lower()
    assert "moniker" in sql.lower() and "currency" in sql.lower()
    assert "empyre_bank" in params and "tokens" in params


@pytest.mark.unit
def test_update_where_can_express_a_not_equal_guard():
    """set currency only where it is not already coins: the guard is an operator, not an equality."""
    conn, cur = _conn()
    database.update(_args(), "bank.__account", None, {"currency": "coins"},
                    conn=conn, commit=False, where={"moniker": "empyre_bank"}, where_not={"currency": "coins"})
    sql, _ = cur.executed[0]
    assert "<>" in sql or "!=" in sql


@pytest.mark.unit
def test_update_without_where_keeps_the_primary_key_match():
    conn, cur = _conn()
    database.update(_args(), "shop.__shop", "ironworks", {"status": "closed"}, conn=conn, commit=False,
                    primarykey="moniker")
    sql, params = cur.executed[0]
    assert "where" in sql.lower() and "moniker" in sql.lower()
    assert "ironworks" in params


# ---- raise_on_error -------------------------------------------------------

@pytest.mark.unit
def test_insert_default_still_returns_false_on_a_database_error():
    conn, cur = _conn(fail=RuntimeError("boom"))
    result = database.insert(_args(), "bank.__account", {"moniker": "x"}, conn=conn, commit=False)
    assert result is False


@pytest.mark.unit
def test_insert_raise_on_error_raises_the_database_error():
    conn, cur = _conn(fail=RuntimeError("boom"))
    with pytest.raises(RuntimeError, match="boom"):
        database.insert(_args(), "bank.__account", {"moniker": "x"}, conn=conn, commit=False,
                        raise_on_error=True)


@pytest.mark.unit
def test_update_default_still_returns_false_on_a_database_error():
    conn, cur = _conn(fail=RuntimeError("boom"))
    assert database.update(_args(), "bank.__account", "x", {"balance": 1}, conn=conn, commit=False) is False


@pytest.mark.unit
def test_update_raise_on_error_raises_the_database_error():
    conn, cur = _conn(fail=RuntimeError("boom"))
    with pytest.raises(RuntimeError, match="boom"):
        database.update(_args(), "bank.__account", "x", {"balance": 1}, conn=conn, commit=False,
                        raise_on_error=True)


@pytest.mark.unit
def test_update_raise_on_error_raises_on_the_pool_path_too():
    """The pool path used to return False on a database error with no exception: that is the silent failure."""
    pool = MagicMock()
    conn, cur = _conn(fail=RuntimeError("boom"))
    pool.getconn.return_value = conn
    with pytest.raises(RuntimeError, match="boom"):
        database.update(_args(), "bank.__account", "x", {"balance": 1}, pool=pool, raise_on_error=True)


@pytest.mark.unit
def test_insert_raise_on_error_rolls_back_before_raising():
    conn, cur = _conn(fail=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        database.insert(_args(), "bank.__account", {"moniker": "x"}, conn=conn, commit=False,
                        raise_on_error=True)
    conn.rollback.assert_called()
