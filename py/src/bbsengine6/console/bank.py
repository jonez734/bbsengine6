"""The console's bank screen. Its first feature is issue: printing money into an app's bank account.

A thin caller of BankService.issue, sysop only. The screen collects the app, amount and reason and shows the bank's
answer. It applies no rule of its own: a refusal (unknown account, blank reason, non-positive amount) comes from the bank,
so the menu cannot print money the bank would refuse.
"""

from __future__ import annotations

from typing import Any

from .. import bank as bankpkg
from .. import io


def issue_screen(args: Any, **kwargs: Any) -> bool:
    """[I] Issue money to an app's bank. Returns True when the bank accepted an issue."""
    svc = bankpkg.BankService(args)
    io.echo("{var:optioncolor}[I]{var:labelcolor} Issue money")
    app = io.inputstring("{var:promptcolor}app (e.g. zoid6): {var:inputcolor}", "", **kwargs)
    amount = io.inputinteger("{var:promptcolor}amount: {var:inputcolor}", **kwargs)
    reason = io.inputstring("{var:promptcolor}reason: {var:inputcolor}", "", **kwargs)
    result = svc.issue(app or "", amount if amount is not None else 0, reason or "", sysop=True)
    io.echo(result.get("message", "done"), level="ok" if result.get("success") else "error")
    return bool(result.get("success"))
