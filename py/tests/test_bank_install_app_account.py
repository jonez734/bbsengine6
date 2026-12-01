"""install_app_account: create <app>_bank and fund it from the pool once. A rerun moves nothing.

It funds by calling allocate from the pool account (zoid6_bank by default). If the app account already exists with a
balance, the install does nothing.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.bank import bank as bankmod


def _svc():
    return bankmod.BankService(MagicMock(debug=False))


def test_a_fresh_app_is_created_and_funded_from_the_pool():
    svc = _svc()
    svc.get_balance = MagicMock(return_value=0)
    svc.allocate = MagicMock(return_value={"success": True})
    with patch.object(svc, "_account_exists", return_value=False):
        result = svc.install_app_account("empyre", 100_000, pool="zoid6_bank")
    assert result["success"] is True
    svc.allocate.assert_called_once_with("zoid6_bank", "empyre_bank", 100_000, "empyre install")


def test_a_rerun_on_a_funded_app_moves_nothing():
    svc = _svc()
    svc.allocate = MagicMock(return_value={"success": True})
    with patch.object(svc, "_account_exists", return_value=True), \
         patch.object(svc, "get_balance", return_value=100_000):
        result = svc.install_app_account("empyre", 100_000, pool="zoid6_bank")
    assert result["success"] is True
    assert result.get("skipped") is True
    svc.allocate.assert_not_called()


def test_an_existing_but_empty_app_account_is_funded_once():
    svc = _svc()
    svc.allocate = MagicMock(return_value={"success": True})
    with patch.object(svc, "_account_exists", return_value=True), \
         patch.object(svc, "get_balance", return_value=0):
        svc.install_app_account("casino", 100_000, pool="zoid6_bank")
    svc.allocate.assert_called_once_with("zoid6_bank", "casino_bank", 100_000, "casino install")


def test_a_refused_allocation_is_reported_not_hidden():
    svc = _svc()
    svc.allocate = MagicMock(return_value={"success": False, "message": "insufficient funds"})
    with patch.object(svc, "_account_exists", return_value=False):
        result = svc.install_app_account("empyre", 100_000, pool="zoid6_bank")
    assert result["success"] is False
    assert "insufficient funds" in result["message"]


@pytest.mark.parametrize("app", ["", "  "])
def test_a_blank_app_is_refused(app):
    svc = _svc()
    svc.allocate = MagicMock()
    result = svc.install_app_account(app, 100_000, pool="zoid6_bank")
    assert result["success"] is False
    svc.allocate.assert_not_called()


def test_a_non_positive_amount_is_refused():
    svc = _svc()
    svc.allocate = MagicMock()
    result = svc.install_app_account("empyre", 0, pool="zoid6_bank")
    assert result["success"] is False
    svc.allocate.assert_not_called()
