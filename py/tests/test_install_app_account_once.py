"""install_app_account funds an app once. The install's own ledger row is the marker, not the balance.

A balance is not a target: an app account legitimately spends (shop floats, sawmill), so a balance below the allocation
is not a shortfall to refill. Refilling it re-draws the pool and creates money. A rerun checks for the app's allocation
row and moves nothing when it exists.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank.bank import BankService


def _svc():
    return BankService(MagicMock(debug=False, databasename="zoid6test"))


@pytest.mark.unit
def test_an_app_already_allocated_moves_nothing_even_when_its_balance_is_low():
    svc = _svc()
    with patch.object(svc, "_already_allocated", return_value=True), \
         patch.object(svc, "allocate") as alloc:
        result = svc.install_app_account("empyre", 100_000, pool="zoid6_bank", conn=MagicMock())
    assert result["skipped"] is True
    alloc.assert_not_called()


@pytest.mark.unit
def test_an_app_never_allocated_is_funded_with_the_full_allocation():
    svc = _svc()
    with patch.object(svc, "_already_allocated", return_value=False), \
         patch.object(svc, "allocate", return_value={"success": True}) as alloc:
        svc.install_app_account("empyre", 100_000, pool="zoid6_bank", conn=MagicMock())
    assert alloc.call_args.args[2] == 100_000


@pytest.mark.unit
def test_the_marker_is_the_install_allocation_row_for_that_account_and_reason():
    svc = _svc()
    conn = MagicMock()
    cur = MagicMock()
    cur.fetchone.return_value = {"exists": True}
    conn.cursor.return_value.__enter__.return_value = cur
    assert svc._already_allocated("empyre_bank", "empyre install", conn=conn) is True
    sql = cur.execute.call_args.args[0]
    assert "allocate_in" in sql and "description" in sql


@pytest.mark.unit
def test_no_balance_is_consulted_to_decide_whether_to_fund():
    svc = _svc()
    with patch.object(svc, "_already_allocated", return_value=True), \
         patch.object(svc, "get_balance", side_effect=AssertionError("balance must not decide")), \
         patch.object(svc, "_account_exists", side_effect=AssertionError("existence must not decide")):
        result = svc.install_app_account("empyre", 100_000, pool="zoid6_bank", conn=MagicMock())
    assert result["skipped"] is True


@pytest.mark.unit
def test_the_marker_reads_the_named_column_from_a_dict_row():
    """database.cursor returns dict rows by default; the marker must read 'exists', not row[0]."""
    svc = _svc()
    conn = MagicMock()
    cur = MagicMock()
    cur.fetchone.return_value = {"exists": True}
    conn.cursor.return_value.__enter__.return_value = cur
    assert svc._already_allocated("empyre_bank", "empyre install", conn=conn) is True


@pytest.mark.unit
def test_the_marker_matches_the_description_allocate_actually_writes():
    """allocate writes 'allocate from <pool>: <reason>' on the receiving account. The marker must match that text, or every
    rerun funds the app again. This is the bug that moved 100,000 on the second live run."""
    svc = _svc()
    conn = MagicMock()
    cur = MagicMock()
    cur.fetchone.return_value = {"exists": True}
    conn.cursor.return_value.__enter__.return_value = cur
    svc._already_allocated("empyre_bank", "empyre install", conn=conn)
    params = cur.execute.call_args.args[1]
    assert params == ("empyre_bank", "allocate from %: empyre install")
