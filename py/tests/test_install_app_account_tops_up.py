"""install_app_account funds an app up to its allocation, once: a rerun moves only what is missing.

The rule used to be "any positive balance is funded", so a stale 10 coins blocked the real allocation. Now the target is the
allocation: the shortfall is moved, and nothing moves once the balance reaches it.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank.bank import BankService


def _svc():
    return BankService(MagicMock(debug=False, databasename="zoid6test"))


@pytest.mark.unit
def test_an_account_at_or_above_the_allocation_moves_nothing():
    svc = _svc()
    with patch.object(svc, "_account_exists", return_value=True), \
         patch.object(svc, "get_balance", return_value=1000), \
         patch.object(svc, "allocate") as alloc:
        result = svc.install_app_account("empyre", 1000, pool="zoid6_bank", conn=MagicMock())
    assert result["skipped"] is True
    alloc.assert_not_called()


@pytest.mark.unit
def test_a_partly_funded_account_is_topped_up_by_the_shortfall_only():
    svc = _svc()
    with patch.object(svc, "_account_exists", return_value=True), \
         patch.object(svc, "get_balance", return_value=10), \
         patch.object(svc, "allocate", return_value={"success": True}) as alloc:
        result = svc.install_app_account("empyre", 1000, pool="zoid6_bank", conn=MagicMock())
    assert result["success"] is True
    assert alloc.call_args.args[2] == 990


@pytest.mark.unit
def test_a_missing_account_is_funded_with_the_full_allocation():
    svc = _svc()
    with patch.object(svc, "_account_exists", return_value=False), \
         patch.object(svc, "allocate", return_value={"success": True}) as alloc:
        svc.install_app_account("empyre", 1000, pool="zoid6_bank", conn=MagicMock())
    assert alloc.call_args.args[2] == 1000


@pytest.mark.unit
def test_an_empty_account_is_funded_with_the_full_allocation():
    svc = _svc()
    with patch.object(svc, "_account_exists", return_value=True), \
         patch.object(svc, "get_balance", return_value=0), \
         patch.object(svc, "allocate", return_value={"success": True}) as alloc:
        svc.install_app_account("empyre", 1000, pool="zoid6_bank", conn=MagicMock())
    assert alloc.call_args.args[2] == 1000
