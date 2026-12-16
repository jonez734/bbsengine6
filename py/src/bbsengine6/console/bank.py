"""The console bank screen. Members can see their own account; sysops can manage any bank account."""

from __future__ import annotations

from typing import Any

from .. import bank as bankpkg
from .. import io, member
from ..backend.lib import issysop


SYSOP_KEYS = "VBHARLIECUSTX"
MEMBER_KEYS = "BHX"


def personal_account_name(moniker: str) -> str:
    """The member's bank account uses the exact member moniker, matching member.getbalance_info()."""
    if not isinstance(moniker, str) or not moniker.strip():
        raise ValueError("a member moniker is required")
    return moniker.strip()


def _account(args, conn, moniker: str):
    return bankpkg.Account(args).get(moniker, conn=conn)


def _ensure_personal_account(args, conn, moniker: str):
    """Find or, after confirmation, create ``<moniker>_bank`` at the bank default currency."""
    name = personal_account_name(moniker)
    row = _account(args, conn, name)
    if row is not None:
        return row
    io.echo(f"Personal bank account {name} does not exist.", level="warn")
    if io.inputboolean(
        f"{{var:promptcolor}}Create {name} in {bankpkg.Account.DEFAULT_CURRENCY}? [yN] {{var:inputcolor}}",
        "N",
        args=args,
        conn=conn,
    ) is not True:
        return None
    row = bankpkg.Account(args).ensure(
        name, currency=bankpkg.Account.DEFAULT_CURRENCY, conn=conn
    )
    conn.commit()
    io.echo(f"Created {name} ({row['currency']}).", level="ok")
    return row


def prompt_bank_account(args, *, conn, account: str | None = None):
    """Prompt for an existing bank account with tab-completion; create a missing personal account only after
    verifying the member and asking first. Arbitrary misspellings never create accounts.
    """
    if account is None:
        account = io.inputstring(
            "{var:promptcolor}bank account: {var:inputcolor}",
            "",
            args=args,
            conn=conn,
            completer=io.completemoniker(conn, "bank.__account", ["moniker"]),
            completerdelims="",
        )
    account = (account or "").strip()
    if not account:
        return None
    row = _account(args, conn, account)
    if row is not None:
        return account
    # A missing exact member moniker may become that member's personal account. App accounts keep their _bank suffix;
    # a typo such as a missing app_bank is never auto-created here.
    member_row = member.getbymoniker(args, account, conn=conn)
    if member_row is None:
        io.echo(f"No bank account or member named {account!r}; refusing to create it.", level="error")
        return None
    created = _ensure_personal_account(args, conn, account)
    return account if created is not None else None


def _show_account(args, svc, account: str, *, conn, history: bool = False) -> None:
    row = _account(args, conn, account)
    if row is None:
        io.echo(f"No bank account named {account}.", level="error")
        return
    io.echo(f"{row['moniker']}: {row['balance']} {row['currency']}")
    if history:
        rows = svc.get_history(account, limit=20, conn=conn)
        if not rows:
            io.echo("No transactions.")
        for item in rows:
            io.echo(f"{item['dateposted']}  {item['transactiontype']} {item['amount']}  {item['description']}")


def _amount_reason():
    amount = io.inputinteger("{var:promptcolor}amount: {var:inputcolor}")
    if amount is None or amount <= 0:
        io.echo("Amount must be positive.", level="error")
        return None, None
    reason = (io.inputstring("{var:promptcolor}reason: {var:inputcolor}", "") or "").strip()
    if not reason:
        io.echo("A reason is required.", level="error")
        return None, None
    return amount, reason


def _finish(conn, result) -> bool:
    if result.get("success") is True:
        conn.commit()
        io.echo(result.get("message", "done"), level="ok")
        return True
    conn.rollback()
    io.echo(result.get("message", "operation refused"), level="error")
    return False


def _create_personal_for_member(args, *, conn):
    moniker = io.inputstring(
        "{var:promptcolor}member: {var:inputcolor}",
        "",
        args=args,
        conn=conn,
        completer=io.completemoniker(conn, "engine.__member", ["moniker"]),
        completerdelims="",
    )
    moniker = (moniker or "").strip()
    if not moniker:
        return None
    row = member.getbymoniker(args, moniker, conn=conn)
    if row is None:
        io.echo(f"No member {moniker!r}.", level="error")
        return None
    return _ensure_personal_account(args, conn, moniker)


def bank_screen(args: Any, **kwargs: Any) -> bool:
    """Member bank screen: members see only their own bank; sysops can perform all bank operations.

    Members may view their own balance/history and, after confirmation, create their own empty account named by their
    exact moniker.
    Sysops may inspect any account, credit/debit, allocate between same-currency accounts, issue to an app, set currency,
    change account settings, create personal accounts, and review transfer requests.
    """
    conn = kwargs.get("conn")
    if conn is None:
        raise ValueError("console bank screen needs conn= (the console session)")
    actor = member.getcurrentmoniker(args, conn=conn, pool=kwargs.get("pool"))
    sysop = issysop(args, conn=conn) is True
    if not sysop and actor is None:
        io.echo("Bank access requires a member or sysop session.", level="error")
        return False
    personal = None
    if not sysop:
        personal = _ensure_personal_account(args, conn, actor)
        if personal is None:
            return True

    svc = bankpkg.BankService(args)
    while True:
        if sysop:
            io.echo("{var:optioncolor}[B]{var:labelcolor} Balance  [H] History  [A] Add  [R] Remove  [L] Allocate")
            io.echo("{var:optioncolor}[I]{var:labelcolor} Issue  [E] Exchange  [C] Create member bank  [U] Currency  [S] Settings")
            io.echo("{var:optioncolor}[T]{var:labelcolor} Transfers  [X] Exit")
            keys = SYSOP_KEYS
        else:
            io.echo(f"{personal['moniker']}: {personal['balance']} {personal['currency']}")
            io.echo("{var:optioncolor}[B]{var:labelcolor} Balance  [H] History  [X] Exit")
            keys = MEMBER_KEYS
        input_kwargs = {key: value for key, value in kwargs.items() if key not in ("args", "conn")}
        ch = io.inputchoice("{var:promptcolor}bank: {var:inputcolor}", keys, "X",
                            args=args, conn=conn, **input_kwargs)
        if ch in (None, "X"):
            return True
        if ch in ("B", "H"):
            account = personal["moniker"] if not sysop else prompt_bank_account(args, conn=conn)
            if account:
                _show_account(args, svc, account, conn=conn, history=(ch == "H"))
            continue
        if not sysop:
            io.echo("That bank operation is sysop-only.", level="error")
            continue
        if ch == "C":
            _create_personal_for_member(args, conn=conn)
        elif ch in ("A", "R"):
            account = prompt_bank_account(args, conn=conn)
            amount, reason = _amount_reason()
            if account and amount is not None:
                if ch == "A":
                    result = svc.add_funds(account, amount, transaction_type="sysop_adjustment", description=reason,
                                           member_moniker=actor or "sysop", conn=conn)
                else:
                    result = svc.remove_funds(account, amount, transaction_type="sysop_adjustment", description=reason,
                                              member_moniker=actor or "sysop", conn=conn)
                _finish(conn, result)
        elif ch == "L":
            source = prompt_bank_account(args, conn=conn)
            destination = prompt_bank_account(args, conn=conn)
            amount, reason = _amount_reason()
            if source and destination and amount is not None:
                result = svc.allocate(source, destination, amount, f"sysop {actor or 'sysop'}: {reason}", conn=conn)
                _finish(conn, result)
        elif ch == "I":
            account = prompt_bank_account(args, conn=conn)
            amount, reason = _amount_reason()
            if account and amount is not None:
                if not account.endswith("_bank"):
                    io.echo("Issue is limited to an app account ending in _bank.", level="error")
                    continue
                app = account[:-5]
                result = svc.issue(app, amount, reason, sysop=True, member_moniker=actor or "sysop", conn=conn)
                _finish(conn, result)
        elif ch == "E":
            source = prompt_bank_account(args, conn=conn)
            destination = prompt_bank_account(args, conn=conn)
            amount = io.inputinteger("{var:promptcolor}amount to exchange: {var:inputcolor}")
            ratio_num = io.inputinteger("{var:promptcolor}tokens per ratio: numerator: {var:inputcolor}")
            ratio_den = io.inputinteger("{var:promptcolor}credits per ratio: denominator: {var:inputcolor}")
            if source and destination and amount and ratio_num and ratio_den:
                target = _account(args, conn, destination)
                if target is not None:
                    result = svc.exchange(source, amount, to=target["currency"], ratio=(ratio_num, ratio_den),
                                          token_moniker=destination, conn=conn)
                    _finish(conn, result)
        elif ch == "U":
            account = prompt_bank_account(args, conn=conn)
            if account:
                io.echo("Currencies: [C] credits  [O] coins  [T] tokens")
                choice = io.inputchoice("currency: ", "COT", "C")
                currency = {"C": "credits", "O": "coins", "T": "tokens"}.get(choice)
                if currency and io.inputboolean(f"Set {account} currency to {currency}? [yN] ", "N") is True:
                    result = bankpkg.Account(args).set_currency(account, currency, conn=conn)
                    _finish(conn, result)
        elif ch == "S":
            account = prompt_bank_account(args, conn=conn)
            if account:
                minimum = io.inputinteger("minimum balance: ")
                maximum = io.inputinteger("maximum transfer: ")
                if minimum is not None and maximum is not None:
                    row = bankpkg.Account(args).update_settings(account, minbalance=minimum, maxtransfer=maximum, conn=conn)
                    if row is not None:
                        conn.commit(); io.echo("Account settings updated.", level="ok")
                    else:
                        conn.rollback(); io.echo("Account not found.", level="error")
        elif ch == "T":
            _transfer_screen(args, svc, actor or "sysop", conn=conn)


def _transfer_screen(args, svc, actor: str, *, conn) -> None:
    """Sysop transfer request and review actions."""
    io.echo("{var:optioncolor}[N]{var:labelcolor} New request  [P] Pending requests  [X] Back")
    choice = io.inputchoice("transfers: ", "NPX", "X", args=args, conn=conn)
    if choice == "N":
        source = prompt_bank_account(args, conn=conn)
        destination = prompt_bank_account(args, conn=conn)
        amount = io.inputinteger("amount: ")
        if source and destination and amount:
            result = svc.transfer(source, destination, amount, actor, conn=conn)
            _finish(conn, result)
    elif choice == "P":
        pending = svc.get_pending_transfers(is_sysop=True, conn=conn)
        for row in pending:
            io.echo(f"{row['id']}: {row['from_moniker']} -> {row['to_moniker']} {row['amount']} {row['status']}")
        transfer_id = io.inputinteger("transfer id (0 to cancel): ")
        if transfer_id:
            decision = io.inputchoice("[A] Approve  [R] Reject  [X] Cancel: ", "ARX", "X", args=args, conn=conn)
            if decision == "A":
                _finish(conn, svc.approve_transfer(transfer_id, actor, conn=conn))
            elif decision == "R":
                _finish(conn, svc.reject_transfer(transfer_id, actor, conn=conn))
def issue_screen(args: Any, **kwargs: Any) -> bool:
    """Backward-compatible alias for the bank screen; no privilege bypass."""
    return bank_screen(args, **kwargs)
