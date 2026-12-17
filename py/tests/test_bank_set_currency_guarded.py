"""bank.set_currency_guarded: set a list of accounts to one currency, on the caller's connection, changing only what differs.

Generic: the caller names the accounts and the currency. It names no game, and it never commits: the install owns the
transaction. An unknown currency is refused before any write. Accounts already in the currency are left alone.
"""

import ast
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.bank import account as account_mod
from bbsengine6.bank.account import set_currency_guarded

SRC = Path(account_mod.__file__).read_text(encoding="utf-8")


def _sql_text(query):
    text = query.as_string(None) if hasattr(query, "as_string") else str(query)
    return text.replace('"', "")


def _args():
    return MagicMock(debug=False, databasename="zoid6test")


@pytest.mark.unit
def test_the_function_names_no_game_and_no_account():
    code = "".join(
        ast.unparse(n) for n in ast.parse(SRC).body
        if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))
    )
    for word in ("empyre", "casino", "barbarians", "ironworks", "zoid6_bank", "tokens", "coins"):
        assert word not in code.split("def set_currency_guarded")[-1], word


@pytest.mark.unit
def test_an_unknown_currency_is_refused_before_any_write():
    conn = MagicMock()
    with pytest.raises(ValueError, match="unknown currency"):
        set_currency_guarded(_args(), conn, ["a_bank"], "dollars")
    conn.cursor.assert_not_called()


@pytest.mark.unit
def test_each_account_is_changed_only_where_it_differs():
    conn = MagicMock()
    cur = MagicMock()
    cur.rowcount = 1
    conn.cursor.return_value.__enter__.return_value = cur
    set_currency_guarded(_args(), conn, ["a_bank", "b_bank"], "coins")
    sqls = [_sql_text(c.args[0]) for c in cur.execute.call_args_list]
    updates = [s for s in sqls if s.lower().startswith("update bank.__account")]
    assert len(updates) == 2
    assert all("currency <> %s" in s for s in updates)


@pytest.mark.unit
def test_it_writes_on_the_callers_connection_and_never_commits():
    conn = MagicMock()
    cur = MagicMock()
    cur.rowcount = 0
    conn.cursor.return_value.__enter__.return_value = cur
    result = set_currency_guarded(_args(), conn, ["a_bank"], "coins")
    conn.commit.assert_not_called()
    conn.rollback.assert_not_called()
    assert result["changed"] == 0


@pytest.mark.unit
def test_the_result_counts_the_accounts_changed():
    conn = MagicMock()
    cur = MagicMock()
    rowcounts = iter([1, 0, 1])
    type(cur).rowcount = property(lambda self: next(rowcounts))
    conn.cursor.return_value.__enter__.return_value = cur
    result = set_currency_guarded(_args(), conn, ["a", "b", "c"], "coins")
    assert result == {"success": True, "currency": "coins", "accounts": 3, "changed": 2}


@pytest.mark.unit
def test_an_empty_list_changes_nothing():
    conn = MagicMock()
    result = set_currency_guarded(_args(), conn, [], "coins")
    conn.cursor.assert_not_called()
    assert result["changed"] == 0
