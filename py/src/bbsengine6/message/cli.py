"""Bed auth and client bridge used by the shared ``message inbox`` command."""

from __future__ import annotations

import argparse
import os
from typing import Any, Optional, Tuple

from bbsengine6 import io
from bbsengine6.message.inbox import run_inbox

def _bed_args(args: Any) -> argparse.Namespace:
    return argparse.Namespace(
        bed_host=getattr(args, "bed_host", "localhost"),
        bed_port=int(getattr(args, "bed_port", 8765)),
        bed_path=getattr(args, "bed_path", "/"),
        bed_call_timeout=float(getattr(args, "bed_call_timeout", 5.0)),
        bed_probe_timeout=float(getattr(args, "bed_probe_timeout", 0.25)),
        debug=bool(getattr(args, "debug", False)),
        token_file=getattr(args, "token_file", None),
        account=getattr(args, "account", None),
        direct=False,
    )


def _token_path(args: Any, bed_token: Any) -> str:
    resolver = getattr(bed_token, "token_path_for", None)
    if callable(resolver):
        return resolver(
            account=getattr(args, "account", None),
            token_file=getattr(args, "token_file", None),
        )
    explicit = getattr(args, "token_file", None)
    if explicit:
        return explicit
    account = getattr(args, "account", None)
    base = bed_token.default_token_path()
    if account:
        from bed.tools._token import validate_account_name

        validate_account_name(account)
        return os.path.join(os.path.dirname(base), f"bed-{account}.token")
    return base


def _stored_token(args: Any, bed_args: argparse.Namespace, bed_auth: Any, bed_token: Any):
    """Return the best token path/token pair, preferring Bed's terminal session pointer."""
    if getattr(args, "token_file", None) or getattr(args, "account", None):
        path = _token_path(args, bed_token)
        return path, bed_token.read_token_file(path)

    directory = bed_auth.token_directory(bed_args)
    lookup = getattr(bed_auth, "stored_session_token", None)
    if callable(lookup):
        try:
            stored = lookup(directory=directory)
        except (OSError, ValueError, PermissionError) as exc:
            raise RuntimeError(f"cannot read Bed's terminal session: {exc}") from exc
        if stored:
            moniker, token = stored
            from bed.tools.token_name import token_file_path

            return token_file_path(directory, moniker), token

    # Older Bed versions may not provide a session pointer and use bed.token.
    path = bed_token.default_token_path()
    return path, bed_token.read_token_file(path)


def _reconnect(bed_args: argparse.Namespace, token: str) -> dict:
    from bed.client.authservice import BedAuthServiceClient
    from bed.client.connection import run_with_connection
    from bed.client.singleton import get_bed_connection

    connection = get_bed_connection(bed_args)
    client = BedAuthServiceClient(connection)
    return run_with_connection(connection, lambda: client.reconnect(token))


def _store_token(path: str, token: str) -> None:
    try:
        from bed.tools.store import store_token
    except ImportError:
        # Older Bed releases expose the same owner-only writer here.
        from bed.tools.auth import _write_token_file as store_token
    store_token(path, token)


def _set_context(args: Any, *, token: str, moniker: str, is_sysop: bool, path: str) -> None:
    args._bed_token = token
    args._session_moniker = moniker
    args._session_is_sysop = bool(is_sysop)
    args.token_file = path


def _prompt_for_auth(
    args: Any,
    bed_args: argparse.Namespace,
    bed_auth: Any,
    bed_token: Any,
    *,
    program: str = "message",
) -> Optional[Tuple[str, str, bool]]:
    directory = bed_auth.token_directory(bed_args)
    try:
        authenticate_status = getattr(bed_auth, "authenticate_status", None)
        if callable(authenticate_status):
            status, token, moniker = authenticate_status(
                directory=directory,
                title=f"{program} auth",
                store_token=True,
                debug=bool(getattr(args, "debug", False)),
            )
        else:
            # Casino and older Bed installs use authenticate()'s stable
            # (moniker, token) result instead of authenticate_status().
            authenticate = getattr(bed_auth, "authenticate", None)
            if not callable(authenticate):
                io.echo("message: installed Bed package has no shared authenticator", level="error")
                return None
            moniker, token = authenticate(
                directory=directory,
                title=f"{program} auth",
                store_token=True,
            )
            status = "ok" if token and moniker else "invalid_credentials"
    except Exception as exc:
        io.echo(f"message: Bed sign-in failed: {exc}", level="error")
        return None
    if status != "ok" or not token or not moniker:
        io.echo(f"message: sign-in refused ({status})", level="error")
        return None

    if getattr(args, "token_file", None) or getattr(args, "account", None):
        path = _token_path(args, bed_token)
        try:
            _store_token(path, token)
        except Exception as exc:
            io.echo(f"message: could not store Bed token at {path}: {exc}", level="error")
            return None
    else:
        # Use the exact terminal-scoped file written by Bed when possible.
        path, stored = _stored_token(args, bed_args, bed_auth, bed_token)
        if not stored:
            path = bed_token.default_token_path()
            try:
                _store_token(path, token)
            except Exception as exc:
                io.echo(f"message: could not store Bed token: {exc}", level="error")
                return None

    try:
        reply = _reconnect(bed_args, token)
    except Exception as exc:
        io.echo(f"message: Bed unavailable after sign-in: {exc}", level="error")
        return None
    if not reply.get("ok"):
        io.echo(
            f"message: Bed rejected the new session ({reply.get('code', 'unknown')})",
            level="error",
        )
        return None
    token = str(reply.get("token") or token).strip()
    moniker = str(reply.get("moniker") or moniker).strip()
    if not token or not moniker:
        io.echo("message: Bed sign-in returned an incomplete session", level="error")
        return None
    try:
        _store_token(path, token)
    except Exception as exc:
        io.echo(f"message: could not persist Bed token: {exc}", level="error")
        return None
    _set_context(
        args,
        token=token,
        moniker=moniker,
        is_sysop=bool(reply.get("is_sysop", False)),
        path=path,
    )
    return moniker, token, bool(reply.get("is_sysop", False))


def _authenticate_cli(
    args: Any, *, program: str = "message"
) -> Optional[Tuple[str, str, bool]]:
    """Reuse a valid token or prompt with Bed's shared login form if needed."""
    try:
        import bed.tools.authenticate as bed_auth
        from bed.tools import _token as bed_token
    except ImportError as exc:
        io.echo(f"message requires the bed client package: {exc}", level="error")
        return None
    bed_args = _bed_args(args)
    try:
        path, token = _stored_token(args, bed_args, bed_auth, bed_token)
    except (OSError, PermissionError, ValueError, RuntimeError) as exc:
        io.echo(f"message: cannot read Bed token: {exc}", level="error")
        return None

    if token:
        try:
            reply = _reconnect(bed_args, token)
        except Exception as exc:
            io.echo(f"message: Bed unavailable: {exc}", level="error")
            return None
        if reply.get("ok"):
            moniker = str(reply.get("moniker") or "").strip()
            rotated = str(reply.get("token") or token).strip()
            if not moniker or not rotated:
                io.echo("message: Bed authenticated the token without a member identity", level="error")
                return None
            try:
                if rotated != token:
                    _store_token(path, rotated)
            except Exception as exc:
                io.echo(f"message: could not store rotated Bed token: {exc}", level="error")
                return None
            _set_context(
                args,
                token=rotated,
                moniker=moniker,
                is_sysop=bool(reply.get("is_sysop", False)),
                path=path,
            )
            return moniker, rotated, bool(reply.get("is_sysop", False))
        code = str(reply.get("code") or "unknown")
        detail = str(reply.get("message") or "")
        if code == "bed_unavailable":
            io.echo(f"message: Bed unavailable: {detail}".rstrip(), level="error")
            return None
        io.echo(f"message: stored token is invalid ({code}); prompting for Bed authentication", level="warn")

    return _prompt_for_auth(args, bed_args, bed_auth, bed_token, program=program)


def _client_context(
    args: Any, *, program: str = "message"
) -> Optional[Tuple[Any, str, bool]]:
    try:
        from bbsengine6.message.transport import make_sync_client
    except ImportError as exc:
        io.echo(f"message: inbox transport unavailable: {exc}", level="error")
        return None
    auth = _authenticate_cli(args, program=program)
    if auth is None:
        return None
    moniker, _token, is_sysop = auth
    try:
        client = make_sync_client(args)
    except Exception as exc:
        io.echo(f"message: could not initialize Bed client: {exc}", level="error")
        return None
    return client, moniker, is_sysop


def run_inbox_cli(
    args: Any,
    *,
    authenticated: bool = False,
    moniker: Optional[str] = None,
) -> bool:
    """Run the shared inbox from Bed's existing ``message inbox`` command."""
    if authenticated:
        try:
            from bbsengine6.message.transport import make_sync_client

            actor = (moniker or getattr(args, "_session_moniker", None) or "").strip()
            if not actor:
                io.echo("message inbox requires an authenticated Bed member", level="error")
                return False
            client = make_sync_client(args)
            is_sysop = bool(getattr(args, "_session_is_sysop", False))
        except Exception as exc:
            io.echo(f"message inbox: could not initialize Bed client: {exc}", level="error")
            return False
    else:
        context = _client_context(args)
        if context is None:
            return False
        client, actor, is_sysop = context
    return run_inbox(client, actor, is_sysop=is_sysop)
