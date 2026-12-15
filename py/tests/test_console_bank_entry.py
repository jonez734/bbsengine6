"""The console main menu has a [B] Bank entry, shown only to sysops. It opens a bank screen whose first feature is issue.

The screen is a thin caller: it asks for the app and amount and reason, then calls BankService.issue with sysop=True.
It applies no rule of its own, so every refusal comes from the bank.
"""

import inspect
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.console import main as console_main
from bbsengine6.console import bank as console_bank


def test_b_is_a_console_menu_key_and_not_already_used():
    src = inspect.getsource(console_main)
    assert '"ASMBKXQ"' in src, "the menu's accepted keys must include B"
    assert 'ch == "B"' in src


def test_the_bank_entry_is_shown_to_members_and_sysops():
    src = inspect.getsource(console_main)
    bank_line = src.index('io.echo("{var:optioncolor}[B]{var:labelcolor} Bank")')
    sysop_line = src.index("if issysop(args, conn=conn):", bank_line)
    assert bank_line < sysop_line, "the Bank entry is visible before the sysop-only entries"
    assert 'from .bank import bank_screen' in src


def test_the_bank_menu_delegates_permissions_to_bank_screen():
    src = inspect.getsource(console_main)
    branch = src[src.index('elif ch == "B":'):src.index('elif ch == "K":')]
    assert "bank_screen(args" in branch
    assert "sysop only" not in branch


def test_the_screen_calls_issue_with_sysop_true():
    bank = MagicMock()
    bank.issue.return_value = {"success": True, "message": "ok"}
    with patch.object(console_bank.bankpkg, "BankService", return_value=bank), \
         patch.object(console_bank.bankpkg.Account, "get", return_value={"moniker": "reserve_bank", "balance": 0, "currency": "credits"}), \
         patch.object(console_bank, "issysop", return_value=True), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="jam"), \
         patch.object(console_bank.io, "inputchoice", side_effect=["I", "X"]), \
         patch.object(console_bank.io, "inputstring", side_effect=["reserve_bank", "reason here"]), \
         patch.object(console_bank.io, "inputinteger", return_value=500), \
         patch.object(console_bank.io, "echo"):
        console_bank.issue_screen(MagicMock(debug=False), conn=MagicMock(), pool=MagicMock())
    bank.issue.assert_called_once()
    args_, kwargs_ = bank.issue.call_args
    assert args_[0] == "reserve" and args_[1] == 500 and args_[2] == "reason here"
    assert kwargs_["sysop"] is True


def test_a_refusal_from_the_bank_is_shown_and_not_hidden():
    bank = MagicMock()
    bank.issue.return_value = {"success": False, "message": "no bank account named zoid66_bank"}
    echoed = []
    with patch.object(console_bank.bankpkg, "BankService", return_value=bank), \
         patch.object(console_bank.bankpkg.Account, "get", return_value={"moniker": "reserve_bank", "balance": 0, "currency": "credits"}), \
         patch.object(console_bank, "issysop", return_value=True), \
         patch.object(console_bank.member, "getcurrentmoniker", return_value="jam"), \
         patch.object(console_bank.io, "inputchoice", side_effect=["I", "X"]), \
         patch.object(console_bank.io, "inputstring", side_effect=["reserve_bank", "x"]), \
         patch.object(console_bank.io, "inputinteger", return_value=5), \
         patch.object(console_bank.io, "echo", side_effect=lambda *a, **k: echoed.append(str(a[0]) if a else "")):
        console_bank.issue_screen(MagicMock(debug=False), conn=MagicMock(), pool=MagicMock())
    assert any("no bank account named zoid66_bank" in line for line in echoed)
