"""The ledger rows the bank writes, pinned before any write is moved to database.insert.

Each balance change writes one bank.__transaction row. These tests record the SQL and the parameters each write produces,
through a fake cursor, and assert the row's columns and values. A change to a write's shape, its amount sign, or its
type fails here before it can reach the money path.

The writes are in bank.py (balance adjustments, exchange, transfers) and transfer.py (approval). No database is used.
"""

from unittest.mock import MagicMock

import pytest

from bbsengine6.bank import bank as bank_mod
from bbsengine6.bank import transfer as transfer_mod


class Recorder:
    """A cursor that records each statement and answers each query from a queue."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []
        self.rowcount = 1
        self._last = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        text = sql.as_string(None) if hasattr(sql, "as_string") else str(sql)
        text = " ".join(text.replace('"', "").split())
        self.calls.append((text, params))
        self._last = self.answers.pop(0) if self.answers and (text.lstrip().lower().startswith("select") or "returning" in text.lower()) else None

    def fetchone(self):
        return self._last

    def fetchall(self):
        return self._last if isinstance(self._last, list) else [self._last]

    def ledger_rows(self):
        """Each INSERT into bank.__transaction as (sql, params)."""
        return [(s, p) for s, p in self.calls if "insert into bank.__transaction" in s.lower()]


def _conn(cur):
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn


def _args():
    return MagicMock(debug=False, databasename="zoid6test")


@pytest.mark.unit
def test_add_funds_writes_one_row_with_a_positive_amount_and_the_given_type():
    # add_funds: upsert (no answer), the balance update (returns the new balance), the id lookup, then the ledger insert.
    cur = Recorder([{"balance": 150}, {"id": 7}])
    svc = bank_mod.BankService(_args())
    conn = _conn(cur)
    with _patched_conn(conn):
        svc.add_funds("empyre_bank", 50, transaction_type="deposit", description="test", conn=conn)
    rows = cur.ledger_rows()
    assert len(rows) == 1, rows
    _, params = rows[0]
    assert params[1] == 50, "the ledger amount is the positive amount moved"
    assert params[2] == "deposit"


@pytest.mark.unit
def test_remove_funds_writes_a_positive_amount_with_its_own_type_not_a_negative_amount():
    """The ledger stores the amount as positive; the direction is in transactiontype (bank spec)."""
    # remove_funds' success path: one UPDATE ... RETURNING id, balance, then the ledger insert on that id.
    cur = Recorder([{"id": 7, "balance": 60}])
    svc = bank_mod.BankService(_args())
    conn = _conn(cur)
    with _patched_conn(conn):
        svc.remove_funds("zoid6_bank", 40, transaction_type="building_seed", description="seed", conn=conn)
    rows = cur.ledger_rows()
    assert rows, "a removal writes a ledger row"
    _, params = rows[0]
    assert params[1] == 40, "the amount is positive"
    assert params[2] == "building_seed"


@pytest.mark.unit
def test_a_transfer_approval_writes_a_debit_and_a_credit_on_the_two_accounts():
    """approve() writes one 'debit' row on the sender and one 'credit' row on the receiver, both with the amount."""
    cur = Recorder([
        {"id": 1, "fromaccountid": 1, "toaccountid": 2, "amount": 25, "requestedby": "a", "status": "pending"},
        [{"id": 1, "moniker": "from_acct", "balance": 100, "currency": "credits"},
         {"id": 2, "moniker": "to_acct", "balance": 0, "currency": "credits"}],
        {"balance": 75},
        {"balance": 25},
    ])
    svc = transfer_mod.Transfer(_args())
    conn = _conn(cur)
    with _patched_conn(conn):
        svc.approve(1, "b")
    rows = cur.ledger_rows()
    assert len(rows) == 2, rows
    assert rows[0][1][2] == "debit" and rows[1][1][2] == "credit"
    assert rows[0][1][0] == 1 and rows[1][1][0] == 2, "the debit is on the sender, the credit on the receiver"
    assert rows[0][1][1] == 25 and rows[1][1][1] == 25, "both legs carry the transferred amount"


@pytest.mark.unit
def test_the_ledger_writes_are_inside_the_same_cursor_as_their_balance_change():
    """A ledger row is written in the same cursor as the balance it records, so the two commit together."""
    cur = Recorder([{"balance": 150}, {"id": 7}])
    svc = bank_mod.BankService(_args())
    conn = _conn(cur)
    with _patched_conn(conn):
        svc.add_funds("empyre_bank", 50, transaction_type="deposit", description="test", conn=conn)
    kinds = [s.split()[0].lower() for s, _ in cur.calls]
    assert "update" in kinds and any("insert into bank.__transaction" in s.lower() for s, _ in cur.calls)
    assert conn.commit.call_count == 0, "a passed connection is never committed by the write"


class _patched_conn:
    """Make database.connect yield the given fake connection. bank.py imports database inside each method, so the
    patch goes on bbsengine6.database itself, which every method reads at call time."""

    def __init__(self, conn):
        self.conn = conn
        self.patch = None

    def __enter__(self):
        from unittest.mock import patch
        self.patch = patch("bbsengine6.database.connect", lambda *a, **k: _Ctx(self.conn))
        self.patch.start()
        return self

    def __exit__(self, *exc):
        if self.patch is not None:
            self.patch.stop()
        return False


class _Ctx:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self.conn

    def __exit__(self, *exc):
        return False
