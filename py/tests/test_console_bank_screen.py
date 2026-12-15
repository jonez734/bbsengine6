"""The console bank screen: members can see only their own bank; sysops can use the full bank operation menu.

Account selection tab-completes bank.__account.moniker. A personal account is <member>_bank, and a missing one is created
only after a confirmation prompt, with the bank default currency.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.console import bank as console_bank
from bbsengine6.bank.account import Account


def _args():
    return MagicMock(debug=False, databasename="banktest")


def _conn():
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn


@pytest.mark.unit
def test_member_menu_offers_only_own_balance_history_and_exit():
    conn = _conn()
    options = []
    with patch.object(console_bank, "issysop", return_value=False), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="alice"), \
         patch.object(Account, "get", return_value={"moniker": "alice_bank", "balance": 12, "currency": "credits"}), \
         patch.object(console_bank.io, "inputchoice", side_effect=lambda prompt, keys, default, **kw: options.append(keys) or "X"), \
         patch.object(console_bank.io, "echo"):
        assert console_bank.bank_screen(_args(), conn=conn, pool=MagicMock()) is True
    assert options and set(options[0]) <= set("BHX")
    assert "A" not in options[0] and "L" not in options[0] and "I" not in options[0]


@pytest.mark.unit
def test_member_personal_account_is_created_only_after_confirmation():
    conn = _conn()
    ensure = MagicMock(return_value={"moniker": "alice_bank", "balance": 0, "currency": Account.DEFAULT_CURRENCY})
    with patch.object(console_bank, "issysop", return_value=False), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="alice"), \
         patch.object(Account, "get", return_value=None), \
         patch.object(Account, "ensure", ensure), \
         patch.object(console_bank.io, "inputboolean", return_value=True) as ask, \
         patch.object(console_bank.io, "inputchoice", return_value="X"), \
         patch.object(console_bank.io, "echo"):
        console_bank.bank_screen(_args(), conn=conn, pool=MagicMock())
    ask.assert_called_once()
    ensure.assert_called_once_with("alice_bank", currency=Account.DEFAULT_CURRENCY, conn=conn)


@pytest.mark.unit
def test_member_declining_account_creation_does_not_create_it():
    conn = _conn()
    with patch.object(console_bank, "issysop", return_value=False), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="alice"), \
         patch.object(Account, "get", return_value=None), \
         patch.object(Account, "ensure") as ensure, \
         patch.object(console_bank.io, "inputboolean", return_value=False), \
         patch.object(console_bank.io, "echo"):
        console_bank.bank_screen(_args(), conn=conn, pool=MagicMock())
    ensure.assert_not_called()


@pytest.mark.unit
def test_sysop_menu_exposes_the_bank_operations():
    conn = _conn()
    options = []
    with patch.object(console_bank, "issysop", return_value=True), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="jam"), \
         patch.object(console_bank.io, "inputchoice", side_effect=lambda prompt, keys, default, **kw: options.append(keys) or "X"), \
         patch.object(console_bank.io, "echo"):
        console_bank.bank_screen(_args(), conn=conn, pool=MagicMock())
    assert options and set("VBHARLIECUSTX") <= set(options[0])


@pytest.mark.unit
def test_bank_account_prompt_uses_tab_completion_on_bank_accounts():
    conn = _conn()
    with patch.object(console_bank.io, "inputstring", return_value="alice_bank") as ask, \
         patch.object(Account, "get", return_value={"moniker": "alice_bank", "balance": 0, "currency": "credits"}):
        result = console_bank.prompt_bank_account(_args(), conn=conn)
    assert result == "alice_bank"
    completer = ask.call_args.kwargs["completer"]
    assert completer.table == "bank.__account"
    assert completer.columns == ["moniker"]


@pytest.mark.unit
def test_personal_account_name_has_bank_suffix():
    assert console_bank.personal_account_name("alice") == "alice_bank"


@pytest.mark.unit
def test_missing_personal_account_prompts_and_uses_the_bank_default_currency():
    conn = _conn()
    with patch.object(Account, "get", return_value=None), \
         patch.object(console_bank.member, "getbymoniker", return_value={"moniker": "alice"}), \
         patch.object(console_bank.io, "inputboolean", return_value=True) as ask, \
         patch.object(Account, "ensure", return_value={"moniker": "alice_bank", "currency": Account.DEFAULT_CURRENCY}) as ensure:
        result = console_bank.prompt_bank_account(_args(), conn=conn, account="alice_bank")
    assert result == "alice_bank"
    ask.assert_called_once()
    ensure.assert_called_once_with("alice_bank", currency=Account.DEFAULT_CURRENCY, conn=conn)


@pytest.mark.unit
def test_missing_nonpersonal_account_is_not_created():
    conn = _conn()
    args = _args()
    with patch.object(Account, "get", return_value=None), \
         patch.object(console_bank.member, "getbymoniker", return_value=None) as get_member, \
         patch.object(Account, "ensure") as ensure:
        assert console_bank.prompt_bank_account(args, conn=conn, account="treasury_bank") is None
    get_member.assert_called_once_with(args, "treasury", conn=conn)
    ensure.assert_not_called()


@pytest.mark.unit
def test_missing_personal_account_requires_confirmation():
    conn = _conn()
    with patch.object(Account, "get", return_value=None), \
         patch.object(console_bank.member, "getbymoniker", return_value={"moniker": "alice"}), \
         patch.object(console_bank.io, "inputboolean", return_value=False), \
         patch.object(Account, "ensure") as ensure:
        assert console_bank.prompt_bank_account(_args(), conn=conn, account="alice_bank") is None
    ensure.assert_not_called()


@pytest.mark.unit
def test_sysop_can_enter_without_a_member_identity():
    conn = _conn()
    offered = []
    with patch.object(console_bank, "issysop", return_value=True), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value=None), \
         patch.object(console_bank.io, "inputchoice", side_effect=lambda prompt, options, default, **kw: offered.append(options) or "X"), \
         patch.object(console_bank.io, "echo"):
        assert console_bank.bank_screen(_args(), conn=conn, pool=MagicMock()) is True
    assert offered and set("VARLICUTX") <= set(offered[0])


@pytest.mark.unit
def test_sysop_credit_uses_bankservice_with_a_reason_and_the_actor():
    conn = _conn()
    account = {"moniker": "reserve_bank", "balance": 0, "currency": Account.DEFAULT_CURRENCY}
    with patch.object(console_bank, "issysop", return_value=True), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="jam"), \
         patch.object(console_bank.io, "inputchoice", side_effect=["A", "X"]), \
         patch.object(console_bank.io, "inputstring", side_effect=["reserve_bank", "allocation correction"]), \
         patch.object(console_bank.io, "inputinteger", return_value=25), \
         patch.object(Account, "get", return_value=account), \
         patch.object(console_bank.bankpkg, "BankService") as service, \
         patch.object(console_bank.io, "echo"):
        service.return_value.add_funds.return_value = {"success": True, "message": "credited"}
        assert console_bank.bank_screen(_args(), conn=conn, pool=MagicMock()) is True
    call = service.return_value.add_funds.call_args
    assert call.args[:2] == ("reserve_bank", 25)
    assert call.kwargs["description"] == "allocation correction"
    assert call.kwargs["member_moniker"] == "jam"
    assert call.kwargs["conn"] is conn
    conn.commit.assert_called_once()


@pytest.mark.unit
def test_member_cannot_invoke_a_sysop_credit_even_if_the_key_is_returned():
    conn = _conn()
    account = {"moniker": "alice_bank", "balance": 0, "currency": Account.DEFAULT_CURRENCY}
    with patch.object(console_bank, "issysop", return_value=False), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="alice"), \
         patch.object(Account, "get", return_value=account), \
         patch.object(console_bank.io, "inputchoice", side_effect=["A", "X"]), \
         patch.object(console_bank.bankpkg, "BankService") as service, \
         patch.object(console_bank.io, "echo"):
        assert console_bank.bank_screen(_args(), conn=conn, pool=MagicMock()) is True
    service.return_value.add_funds.assert_not_called()
    service.return_value.remove_funds.assert_not_called()


@pytest.mark.unit
def test_sysop_exchange_uses_the_selected_target_currency_and_ratio():
    conn = _conn()
    with patch.object(console_bank, "issysop", return_value=True), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="jam"), \
         patch.object(console_bank.io, "inputchoice", side_effect=["E", "X"]), \
         patch.object(console_bank.io, "inputstring", side_effect=["reserve_bank", "token_bank"]), \
         patch.object(console_bank.io, "inputinteger", side_effect=[10, 2, 1]), \
         patch.object(Account, "get", return_value={"moniker": "token_bank", "currency": "tokens", "balance": 0}), \
         patch.object(console_bank.bankpkg, "BankService") as service, \
         patch.object(console_bank.io, "echo"):
        service.return_value.exchange.return_value = {"success": True, "message": "exchanged"}
        assert console_bank.bank_screen(_args(), conn=conn, pool=MagicMock()) is True
    call = service.return_value.exchange.call_args
    assert call.args == ("reserve_bank", 10)
    assert call.kwargs["to"] == "tokens"
    assert call.kwargs["ratio"] == (2, 1)
    assert call.kwargs["token_moniker"] == "token_bank"
    assert call.kwargs["conn"] is conn


@pytest.mark.unit
def test_nonmember_non_sysop_is_refused():
    with patch.object(console_bank, "issysop", return_value=False), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value=None), \
         patch.object(console_bank.io, "inputchoice") as choose:
        assert console_bank.bank_screen(_args(), conn=_conn(), pool=MagicMock()) is False
    choose.assert_not_called()
