"""bank.account: get_or_create uses the caller's session, and ensure creates an account with an explicit currency.

Per specs/CONN_POOL_PATTERN.md: conn and pool come from **kwargs, and a passed conn is the only session used. The
account row is written on the caller's transaction, so a shop row that references it, written later on the same
session, sees it. These tests use a fake connection; the rules are checked without a database.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank.account import Account


class _Cur:
    def __init__(self, rows):
        self.rows = list(rows)
        self.executed = []
        self._last = None
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        text = sql.as_string(None) if hasattr(sql, "as_string") else str(sql)
        self.executed.append((" ".join(text.replace('"', "").split()), params))
        self._last = self.rows.pop(0) if text.lstrip().lower().startswith("select") and self.rows else None

    def fetchone(self):
        return self._last


def _conn(rows=()):
    cur = _Cur(rows)
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


def database_connect_passthrough():
    """The real connect(): it yields a passed conn unchanged, so a test can see which session was used."""
    from bbsengine6 import database
    return database.connect


def _args():
    return MagicMock(debug=False, databasename="zoid6test")


def _row(**over):
    base = {"id": 7, "moniker": "empyre_bank", "balance": 0, "minbalance": 0, "maxtransfer": 1000,
            "attrs": {}, "created": None, "currency": "coins"}
    base.update(over)
    return base


# ---- get_or_create: the caller's session --------------------------------------

@pytest.mark.unit
def test_get_or_create_uses_a_passed_conn_and_opens_no_second_session():
    """With a conn passed, the only session is that one: connect() must yield it, never check out another."""
    conn, cur = _conn(rows=[_row()])
    pool = MagicMock()
    with patch("bbsengine6.database.connect", wraps=database_connect_passthrough()) as connect:
        Account(_args()).get_or_create("empyre_bank", 0, conn=conn, pool=pool)
    pool.getconn.assert_not_called()
    assert connect.call_args.kwargs["conn"] is conn


@pytest.mark.unit
def test_get_or_create_returns_an_existing_account_without_inserting():
    conn, cur = _conn(rows=[_row()])
    got = Account(_args()).get_or_create("empyre_bank", 0, conn=conn)
    assert got["moniker"] == "empyre_bank"
    assert not any("insert into" in sql.lower() for sql, _ in cur.executed)


@pytest.mark.unit
def test_get_or_create_inserts_a_missing_account_on_the_passed_conn():
    conn, cur = _conn(rows=[None, _row(balance=0)])
    got = Account(_args()).get_or_create("empyre_bank", 0, conn=conn)
    assert got["moniker"] == "empyre_bank"
    assert any("insert into bank.__account" in sql.lower() for sql, _ in cur.executed)


@pytest.mark.unit
def test_get_or_create_keeps_its_positional_signature():
    """Existing callers pass (moniker, initial_balance) positionally; that must keep working."""
    conn, cur = _conn(rows=[_row()])
    Account(_args()).get_or_create("empyre_bank", 0, conn=conn)


# ---- ensure: a currency is required and explicit -------------------------------

@pytest.mark.unit
def test_ensure_refuses_an_unknown_currency_before_any_write():
    conn, cur = _conn()
    with pytest.raises(ValueError, match="unknown currency"):
        Account(_args()).ensure("empyre_bank", currency="dollars", conn=conn)
    assert cur.executed == [], "nothing may be written for a refused currency"


@pytest.mark.unit
@pytest.mark.parametrize("currency", ["credits", "coins", "tokens"])
def test_ensure_accepts_each_known_currency(currency):
    conn, cur = _conn(rows=[None, _row(currency=currency)])
    Account(_args()).ensure("zz_acct", currency=currency, conn=conn)
    inserts = [p for sql, p in cur.executed if "insert into bank.__account" in sql.lower()]
    assert inserts and currency in inserts[0], f"{currency} must be the value written"


@pytest.mark.unit
def test_ensure_writes_the_currency_explicitly_on_insert():
    conn, cur = _conn(rows=[None, _row(currency="coins")])
    Account(_args()).ensure("empyre_bank", currency="coins", conn=conn)
    inserts = [(sql, p) for sql, p in cur.executed if "insert into bank.__account" in sql.lower()]
    assert inserts, "a missing account must be inserted"
    sql, params = inserts[0]
    assert "currency" in sql.lower(), "the currency column must be named in the insert"
    assert "coins" in params


@pytest.mark.unit
def test_ensure_never_changes_an_existing_accounts_currency():
    conn, cur = _conn(rows=[_row(currency="tokens")])
    Account(_args()).ensure("casino_bank", currency="coins", conn=conn)
    assert not any("update bank.__account" in sql.lower() for sql, _ in cur.executed)
    assert not any("insert into" in sql.lower() for sql, _ in cur.executed)


@pytest.mark.unit
def test_ensure_never_changes_an_existing_accounts_balance():
    conn, cur = _conn(rows=[_row(balance=500)])
    got = Account(_args()).ensure("empyre_bank", currency="coins", balance=0, conn=conn)
    assert got["balance"] == 500
    assert not any("update bank.__account" in sql.lower() for sql, _ in cur.executed)


@pytest.mark.unit
def test_ensure_uses_a_passed_conn_and_opens_no_second_session():
    conn, cur = _conn(rows=[None, _row(currency="coins")])
    pool = MagicMock()
    with patch("bbsengine6.database.connect", wraps=database_connect_passthrough()) as connect:
        Account(_args()).ensure("empyre_bank", currency="coins", conn=conn, pool=pool)
    pool.getconn.assert_not_called()
    assert connect.call_args.kwargs["conn"] is conn


@pytest.mark.unit
def test_ensure_does_not_commit_on_the_callers_session():
    """The caller owns the transaction: ensure writes and leaves the commit to the session's owner."""
    conn, cur = _conn(rows=[None, _row(currency="coins")])
    Account(_args()).ensure("empyre_bank", currency="coins", conn=conn)
    conn.commit.assert_not_called()


@pytest.mark.unit
def test_ensure_refuses_an_empty_moniker_before_writing():
    conn, cur = _conn()
    with pytest.raises(ValueError):
        Account(_args()).ensure("", currency="coins", conn=conn)
    assert cur.executed == []


@pytest.mark.unit
def test_ensure_refuses_a_negative_opening_balance_before_writing():
    conn, cur = _conn()
    with pytest.raises(ValueError):
        Account(_args()).ensure("empyre_bank", currency="coins", balance=-1, conn=conn)
    assert cur.executed == []


# ---- the currency list is the one source -------------------------------------

@pytest.mark.unit
def test_the_currency_list_is_the_one_bank_defines():
    assert Account.CURRENCIES == ("credits", "coins", "tokens")


@pytest.mark.unit
def test_account_rows_include_the_currency():
    row = _row(currency="tokens")
    assert Account(_args())._row_to_dict(row)["currency"] == "tokens"
