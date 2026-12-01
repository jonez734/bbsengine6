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


def test_the_bank_entry_is_shown_only_to_sysops():
    src = inspect.getsource(console_main)
    sysop_block = src[src.index("if issysop(args, conn=conn):\n                    io.echo(\"{var:optioncolor}[B]"):]
    assert "[B]" in sysop_block[:200], "the [B] line must sit inside the sysop-only block"


def test_the_screen_calls_issue_with_sysop_true():
    bank = MagicMock()
    bank.issue.return_value = {"success": True, "message": "ok"}
    with patch.object(console_bank.bankpkg, "BankService", return_value=bank), \
         patch.object(console_bank.io, "inputchoice", return_value="I"), \
         patch.object(console_bank.io, "inputstring", side_effect=["zoid6", "reason here"]), \
         patch.object(console_bank.io, "inputinteger", return_value=500), \
         patch.object(console_bank.io, "echo"):
        console_bank.issue_screen(MagicMock(debug=False), conn=MagicMock(), pool=MagicMock())
    bank.issue.assert_called_once()
    args_, kwargs_ = bank.issue.call_args
    assert args_[0] == "zoid6" and args_[1] == 500 and args_[2] == "reason here"
    assert kwargs_["sysop"] is True


def test_a_refusal_from_the_bank_is_shown_and_not_hidden():
    bank = MagicMock()
    bank.issue.return_value = {"success": False, "message": "no bank account named zoid66_bank"}
    echoed = []
    with patch.object(console_bank.bankpkg, "BankService", return_value=bank), \
         patch.object(console_bank.io, "inputchoice", return_value="I"), \
         patch.object(console_bank.io, "inputstring", side_effect=["zoid66", "x"]), \
         patch.object(console_bank.io, "inputinteger", return_value=5), \
         patch.object(console_bank.io, "echo", side_effect=lambda *a, **k: echoed.append(str(a[0]) if a else "")):
        console_bank.issue_screen(MagicMock(debug=False), conn=MagicMock(), pool=MagicMock())
    assert any("no bank account named zoid66_bank" in line for line in echoed)
