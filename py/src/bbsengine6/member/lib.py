from __future__ import annotations

import bcrypt
import copy
import re
import threading
from collections import namedtuple

import psycopg

from bbsengine6 import bank, database, io, password, util
from bbsengine6.redact import redact


_threadlocal = threading.local()

# Time zone a member gets when none is set. The host sets it from its config ("tz" in bed.json or
# zoid6.json) through configure_default_tz(); America/New_York is used when the host sets nothing.
_DEFAULT_TZ = "America/New_York"


def configure_default_tz(tz: str | None) -> None:
    """Set the default time zone for members. ``None`` keeps the current value."""
    global _DEFAULT_TZ
    if tz is None:
        return
    if not isinstance(tz, str) or not tz.strip():
        raise ValueError("tz must be a non-empty string")
    _DEFAULT_TZ = tz.strip()


def default_tz() -> str:
    """The configured default member time zone. Read through this function, not a copied name:
    ``member/__init__`` re-exports with ``import *``, which copies values and would go stale."""
    return _DEFAULT_TZ


# Flat-form monikers reserved for system use.
#
# bbsengine6 only reserves the names it actually depends on: the PostgreSQL
# role names that appear in GRANT statements shipped with the package
# (sql/grants.sql, sql/member.sql, sql/channel.sql, etc.). These collide
# with member monikers because both live in identifier namespaces that
# overlap in GRANT statements and role-membership checks.
#
# The namespacing convention (see ``register_module_member`` below) is the
# PRIMARY defense against human/machine moniker collisions: module-owned
# daemon identities use the "<module>:<purpose>" form, which the SQL
# constraint allows but the standard registration path rejects (so humans
# cannot grab them by accident). This list is a backstop that rejects
# flat-form registrations matching the shipped role names. Downstream
# installs that need additional reservations should fork this constant or
# add their own gating layer in their own code; bbsengine6 does not provide
# a config-driven extension hook.
#
# See also: bbsengine6/EXTENDING_CHANNELS.md for the namespacing convention
# and module onboarding pattern.
RESERVED_MONIKERS = frozenset({"sysop", "term", "web", "bed", "bed_zoid6"})


def is_namespaced_moniker(moniker: str) -> bool:
    """True if ``moniker`` follows the ``<module>:<purpose>`` namespace convention.

    The naming convention lets modules register daemon identities that humans
    cannot claim through the standard registration flow. See
    ``register_module_member`` below.
    """
    return isinstance(moniker, str) and ":" in moniker


def _validate_moniker_shape(moniker: str) -> None:
    """Reject ``moniker`` values that violate the registration policy.

    The standard registration path (``console.member.add`` ->
    ``libmember.insert``) rejects:

    - empty / non-string values
    - namespaced monikers (``x:y``) — these are reserved for the module
      bootstrap path; humans registering via the console cannot use them.
    - flat monikers in ``RESERVED_MONIKERS`` (defense-in-depth against
      humans claiming shipped role names).
    """
    if not isinstance(moniker, str) or not moniker:
        raise ValueError("moniker must be a non-empty string")
    if is_namespaced_moniker(moniker):
        raise ValueError(
            f"moniker {moniker!r} is namespaced; namespaced monikers are "
            f"reserved for module bootstrap (use register_module_member)"
        )
    if moniker in RESERVED_MONIKERS:
        raise ValueError(
            f"moniker {moniker!r} is reserved for system use"
        )


def register_module_member(
    args,
    moniker: str,
    *,
    email: str | None = None,
    approved: bool = True,
    conn=None,
    pool=None,
    **kwargs,
) -> str | None:
    """Insert a namespaced member row, bypassing the flat-form reservation check.

    Use only from module bootstrap code that legitimately needs a daemon
    identity (e.g. ``bbsengine6.channel.api.handler._auto_seed_channels``
    creating ``zoid6:casino`` for channel auto-seed). The bypass is
    STRUCTURAL: the moniker MUST be namespaced (``<module>:<purpose>``),
    lowercase, and well-formed. Calling this function with a flat moniker
    raises ``ValueError`` regardless of whether the name is in
    ``RESERVED_MONIKERS`` — the bypass requires the namespace prefix, not
    just a non-reserved name.

    Args:
        args: Application args (carries DB connection info).
        moniker: Namespaced moniker of the form ``"<module>:<purpose>"``.
            Must contain ``:``, must be lowercase, must match
            ``^[a-zA-Z0-9_]+:[a-zA-Z0-9_]+$``.
        email: Optional email address. Defaults to ``f"{moniker}@localhost"``
            when None (daemon identities typically don't have real email).
        approved: Whether the daemon member is pre-approved. Defaults to
            True (daemon identities don't go through the human approval
            flow).
        conn: Optional open connection to thread through.
        pool: Optional pool to thread through.

    Returns:
        The moniker on success, ``None`` on failure.
    """
    if not isinstance(moniker, str) or ":" not in moniker:
        raise ValueError(
            f"register_module_member requires a namespaced moniker "
            f"(e.g. 'zoid6:casino'), got {moniker!r}"
        )
    if moniker != moniker.lower():
        raise ValueError(
            f"register_module_member moniker must be lowercase, got {moniker!r}"
        )
    # Defensive shape check mirrors the SQL regex (without the colons-group,
    # since namespacing mandates a colon).
    if not re.match(r"^[a-zA-Z0-9_]+:[a-zA-Z0-9_]+$", moniker):
        raise ValueError(
            f"register_module_member moniker {moniker!r} does not match "
            f"the expected shape '<module>:<purpose>'"
        )

    member = {
        "moniker": moniker,
        "email": email if email is not None else f"{moniker}@localhost",
        "loginid": moniker,  # daemon identity uses its moniker as loginid
        "approved": approved,
        "datecreated": "now()",
        "dateapproved": "now()" if approved else None,
        # Self-referential FK target. The FK columns are nullable with
        # ``on delete set null``, so the self-reference is structurally
        # valid even though it creates a chicken-and-egg situation that
        # would normally break. SQL accepts it because the row exists
        # before the constraint is checked against itself.
        "createdbymoniker": moniker,
        "approvedbymoniker": moniker if approved else None,
    }
    # Borrow-or-open a connection. Caller-supplied conn/pool wins; when
    # neither is provided we build a fresh pool for the duration of the
    # insert and close it on exit. This mirrors what
    # ``database.connect`` does for one-shot scripts and avoids the
    # brittleness of ``database.insert`` requiring a pool kwarg at the
    # call site.
    insert_kwargs = dict(kwargs)
    insert_kwargs["_skip_shape_validation"] = True
    # engine.__member has no ``id`` column; the natural PK is moniker.
    # ``database.insert`` defaults to primarykey="id" which fails with
    # "column __member.id does not exist". The console add path passes
    # primarykey="moniker" explicitly; we do the same here.
    insert_kwargs.setdefault("primarykey", "moniker")
    insert_kwargs.setdefault("returnid", False)

    if conn is None:
        if pool is None:
            owned_pool = database.getpool(args)
        else:
            owned_pool = None
        try:
            with database.connect(args, pool=pool or owned_pool) as managed_conn:
                return insert(args, member, conn=managed_conn, **insert_kwargs)
        finally:
            if owned_pool is not None:
                try:
                    owned_pool.closeall()
                except Exception:
                    pass
    return insert(args, member, conn=conn, **insert_kwargs)


_APP_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


def app_identity_moniker(app: str) -> str:
    """The namespaced identity an app sends messages as: ``<app>:message``.

    ``app`` must be a plain lowercase word (letters, digits, underscores). A name with a colon, a space, or an upper-case
    letter is refused, so the result always passes ``register_module_member``'s shape check.
    """
    if not isinstance(app, str) or not _APP_NAME.match(app):
        raise ValueError(f"app name must be a plain lowercase word, got {app!r}")
    return f"{app}:message"


def _identity_exists(moniker: str, **kwargs) -> bool:
    from bbsengine6 import database

    with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
        cur.execute("select 1 from engine.__member where moniker = %s", (moniker,))
        return cur.fetchone() is not None


def ensure_app_identity(args, app: str, **kwargs) -> str:
    """Create the app's message identity if it does not exist yet. Idempotent: a second call changes nothing.

    The identity is a real member row, so the message rate-limit foreign key accepts it, and it is namespaced, so a human
    cannot register the same name. Returns the moniker.
    """
    moniker = app_identity_moniker(app)
    if not _identity_exists(moniker, args=args, **kwargs):
        register_module_member(args, moniker, **kwargs)
    return moniker


def _get_thread_id() -> int:
    return threading.get_ident()


ALLOWED_MEMBER_COLUMNS = frozenset(
    [
        "id",
        "loginid",
        "moniker",
        "name",
        "email",
        "password",
        "credits",
        "attrs",
        "flags",
        "ui",
        "refcode",
        "datecreated",
        "createdbyid",
        "dateupdated",
        "updatedbyid",
        "approvedbyid",
        "dateapproved",
        "lastlogin",
        "lastloginfrom",
    ]
)


def _validate_fields(fields: str, allowed: frozenset = ALLOWED_MEMBER_COLUMNS) -> str:
    if fields == "*":
        return fields
    cols = [c.strip() for c in fields.split(",")]
    for col in cols:
        if col not in allowed:
            raise ValueError(f"Invalid column: {col}")
    return fields


def _qualified(rel: str, args) -> str:
    """Return a '$<schema>.<rel>' identifier string for use with database.query().

    Resolves the schema from args.databaseschema when the caller passes the
    default 'engine' schema, so callers can keep using 'engine.<rel>' as the
    default table kwarg without hardcoding the active schema.

    Falls back to the 'engine' schema when args is None or has no
    databaseschema attribute (e.g. partial Namespace from the router).
    """
    default_schema = "engine"
    if "." in rel:
        schema, name = rel.split(".", 1)
        if schema == "engine":
            schema = getattr(args, "databaseschema", None) or default_schema
        return f"${schema}.{name}"
    schema = getattr(args, "databaseschema", None) or default_schema
    return f"${schema}.{rel}"


# @since 20221113
def buildrec(member):
    """Transform member dict for database operations.

    Removes excluded fields and handles special types (lists, dicts).
    Dict values are kept as dicts (not JSON strings) - JSON serialization
    is handled by database.py via convert_for_jsonb() and psycopg3.

    This is a structural transformation only. The database module handles
    all conversions to psycopg3 types (Jsonb, etc.) when executing queries.
    """
    #  rec = {}
    #  for k in ("credits", "attributes", "id", "name", "email", "password", "datecreated", "createdbyid", "dateupdated", "updatedbyid", "approvedbyid", "dateapproved", "lastlogin", "lastloginfrom"): # , "datecreatedepoch", "lastloginepoch", "dateapprovedepoch", "dateupdatedepoch"): # attributes, datecreated, createdbyid
    #    if k == "attributes":
    #      rec[k] = json.dumps(row[k])
    #    else:
    #      rec[k] = row[k]
    #  return rec

    m = {}
    for k, v in member.items():
        if k in (
            "datecreatedepoch",
            "dateapprovedepoch",
            "dateupdatedepoch",
            "lastloginepoch",
            "attrs",
        ):
            continue
        elif type(v) is dict:
            # Keep dicts as-is. database.update() will call convert_for_jsonb()
            # to wrap them in psycopg3.Jsonb for database storage.
            # Do NOT call json.dumps() here - that was the bug.
            m[k] = v
            continue
        elif k == "ui" and type(v) is list:
            m[k] = ", ".join(v)
            continue
        else:
            m[k] = v
    return m


def build(args, row={}, **kwargs):
    pool = kwargs.get("pool", None)
    conn = kwargs.get("conn", None)
    io.echo(f"bbsengine.member.build.140: keys={sorted(kwargs)} pool={pool is not None} conn={conn is not None}", level="debug")
    if pool is None and conn is None:
        return None

    moniker = row.get("moniker", None)
    #    io.echo(f"bbsengine.member.build.400: {row=}", level="debug")
    default_values = {
        "refcode": None,
        "flags": getflags(args, moniker, **kwargs),
        #        "id": None,
        "loginid": None,
        "moniker": None,
        "credits": 100,
        "attrs": {},
        #        "emailverified": False,
        #        "dateemailverified": None,
        #        "emailverifiedbymoniker": None,
        "email": None,
        "password": None,
        "datecreated": "now()",
        "ui": [
            "term",
        ],
        # A member with no zone stored gets the configured default when edited.
        "tz": default_tz(),
    }

    member = {}
    for k in default_values.keys():
        #        io.echo(f"bbsengine.member.build.200: {k=}", level="debug")
        if k in row:
            if k == "ui":
                if row["ui"] is not None:
                    import re

                    member["ui"] = sorted(
                        [item.strip() for item in re.split(r"[ ,]+", row["ui"]) if item]
                    )
                else:
                    member["ui"] = None
            else:
                member[k] = row[k]
        else:
            member[k] = default_values[k]

    io.echo(f"bbsengine6.member.build.100: member={redact(member)}", level="debug")
    return member


def getcurrentloginid(args, **kwargs):
    """Return the current OS login name, as queried from the operating system.

    This is the login of the user running the process (``os.getlogin()``, falling back to the
    login environment variables). It is not a database value.
    """
    return util.getcurrentloginid(args, **kwargs)


def getcurrentmoniker(args, **kwargs):
    cached = getattr(_threadlocal, "moniker", None)
    if cached is not None:
        return cached

    def _work(conn):
        loginid = util.getcurrentloginid(args, **kwargs)
        if loginid is None:
            return None
        try:
            with database.cursor(conn) as cur:
                cur.execute(
                    database.query(
                        "select moniker from $engine.member where loginid=$1",
                        loginid,
                    )
                )
                if cur.rowcount == 0:
                    return None
                row = cur.fetchone()
                moniker = row["moniker"]
                _threadlocal.moniker = moniker
                return moniker
        except psycopg.DatabaseError:
            io.echo_traceback(f"bbsengine6.member.getcurrentmoniker.100:")
            return None

    conn = kwargs.get("conn", None)
    if conn is None:
        pool = kwargs.get("pool", None)
        if pool is None:
            io.echo(f"bbsengine.member.getcurrentmoniker.120: pool=None", level="error")
            return None
        with database.connect(args, pool=pool) as conn:
            return _work(conn)
    return _work(conn)


def set_current_moniker(moniker: str) -> None:
    """Set the member for this run, as authenticated through bed.

    An application that signs the member in through bed (not through the OS login) calls this once after
    authentication. getcurrentmoniker() then returns ``moniker`` for the rest of the run, without a database query.
    Undo it with clear_current_moniker_cache().
    """
    if not moniker:
        raise ValueError("set_current_moniker: moniker is required")
    _threadlocal.moniker = moniker


def clear_current_moniker_cache() -> None:
    """Clear the thread-local moniker cache.

    Call this after a member updates their own moniker to ensure
    subsequent calls to getcurrentmoniker() fetch fresh data.
    """
    if hasattr(_threadlocal, "moniker"):
        del _threadlocal.moniker


def notifycount(args, **kwargs) -> int | None:
    """Get total unread message count for current user.

    Returns:
        Number of unread messages, or 0 if not logged in.
        Returns None if no database connection available.
    """
    from bbsengine6 import message as message_module

    moniker = getcurrentmoniker(args, **kwargs)
    if not moniker:
        return 0

    return message_module.get_unread_count(moniker, args=args, **kwargs)


def getcurrentid(args, **kwargs):
    """Removed. The member table has no id column; members are keyed by moniker.

    Use getcurrentmoniker(args) instead.
    """
    raise RuntimeError(
        "member.getcurrentid() is removed: members are keyed by moniker. "
        "Use member.getcurrentmoniker() instead."
    )

def clear_current_id_cache() -> None:
    """Clear the thread-local member ID cache.

    Call this after a member updates their own ID to ensure
    subsequent calls to getcurrentid() fetch fresh data.
    """
    if hasattr(_threadlocal, "id"):
        del _threadlocal.id


# @since 20170303
# def getcurrentlogin(args):
#  # membermap = {"jam" : 1}
#  loginid = pwd.getpwuid(os.geteuid())[0]
#
#  dbh = database.connect(args)
#  cur = dbh.cursor()
#  sql = "select 1 from engine.member where loginid=%s"
#  dat = (loginid,)
#  cur.execute(sql, dat)
#  if cur.rowcount == 0:
#    return None
#  return loginid


def setcredits(args, amount: int, moniker: str | None = None, **kwargs):
    if amount is None or int(amount) < 0:
        return None

    if moniker is None:
        moniker = getcurrentmoniker(args, **kwargs)
        if moniker is None:
            io.echo(
                "bbsengine.member.setcredits.120: You do not exist! Go Away!",
                level="error",
            )
            return None

    try:
        bank_service = bank.BankService(args)
        current_balance = bank_service.get_balance(moniker)
        delta = int(amount) - current_balance

        if delta > 0:
            bank_service.add_funds(moniker, delta, transaction_type="set", description="Credit adjustment")
        elif delta < 0:
            bank_service.remove_funds(moniker, abs(delta), transaction_type="set", description="Credit adjustment")

        return True
    except Exception:
        io.echo_traceback("bbsengine6.member.setcredits.200:")
        return None


def getcredits(args, membermoniker: str | None = None, **kwargs) -> int:
    if membermoniker is None:
        membermoniker = getcurrentmoniker(args, **kwargs)
        if membermoniker is None:
            io.echo(
                "bbsengine.member.getcredits.100: You do not exist! Go Away!",
                level="error",
            )
            return 0

    try:
        bank_service = bank.BankService(args)
        return bank_service.get_balance(membermoniker)
    except Exception:
        io.echo_traceback("bbsengine6.member.getcredits.200:")
        return 0


# def getcurrentmembercredits(args:argparse.Namespace) -> int:
#  memberid = getcurrentmemberid(args)
#  return getmembercredits(args, memberid)

# def getname(args, memberid:int=None) -> str:
#  if memberid is None:
#    memberid = getcurrentid(args)
#
#  dbh = database.connect(args)
#  sql = "select name from engine.member where id=%s"
#  dat = (memberid,)
#  cur = dbh.cursor()
#  cur.execute(sql, dat)
#  res = cur.fetchone()
#  if res is not None and "name" in res:
#    return res["name"]
#  return None

# def getcurrentmembername(args:argparse.Namespace) -> str:
#  currentmemberid = getcurrentmemberid(args)
##  ttyio.echo(f"getcurrentmembername.100: currentmemberid={currentmemberid!r}", level="debug")
#  return getmembername(args, currentmemberid)


def update(args, member, moniker: str | None = None, **kwargs):
    """
    Update a member record in a single atomic transaction.

    Handles moniker changes as a special case with correct ordering:
    - If moniker is changing AND flags are being updated:
      1. Update flags FIRST using OLD moniker (guaranteed to exist)
      2. Update member record (PK changes, CASCADE auto-migrates existing flags)
    - If moniker is NOT changing but flags are updated:
      1. Update member record
      2. Update flags with same moniker
    - All database operations kept in single transaction (commit=False)
    - Caller is responsible for final conn.commit() or conn.rollback()

    Why this order matters:
    - Updating flags first with old moniker avoids FK constraint violations
    - Existing flags are guaranteed to exist when we update them
    - After member PK change, CASCADE automatically migrates flag references
    - Flag value changes applied AFTER migration is complete
    - Single transaction ensures atomicity - all succeed or all rollback

    Args:
        args: Application args
        member: Member dict with fields to update (may include 'flags' key)
        moniker: Old moniker (primary key to match). If None, gets current user.
        **kwargs: Optional - conn (required), commit (default False)

    Returns:
        None on success, None on error (exceptions logged)
    """
    conn = kwargs.get("conn", None)
    if conn is None:
        io.echo(f"bbsengine.member.update.140: conn=None", level="error")
        return None

    if moniker is None:
        moniker = getcurrentmoniker(args, **kwargs)
        if moniker is None:
            io.echo("bbsengine.member.update.150: moniker is None", level="error")
            return None

    member_copy = copy.copy(member)
    if "password" in member_copy:
        del member_copy["password"]

    rec = buildrec(member_copy)
    flags_dict = rec.pop("flags", None)
    # The data role lives in engine.pgrole, not engine.__member; the edit form carries it so
    # configurerole can apply it. It must not reach the engine.__member UPDATE.
    rec.pop("psqlrole", None)

    # Detect if moniker is changing
    new_moniker = rec.get("moniker", None)
    moniker_is_changing = moniker != new_moniker and new_moniker is not None

    try:
        # STEP 1: If moniker is changing AND flags exist, update flags FIRST with OLD moniker
        # This is critical: existing flags are guaranteed to exist with old moniker
        # No FK constraint violations possible
        if moniker_is_changing and flags_dict:
            if not _update_member_flags(
                args, moniker, flags_dict, conn=conn, commit=False
            ):
                io.echo(
                    f"bbsengine6.member.update.160: Failed to update flags for {moniker}",
                    level="error",
                )
                conn.rollback()
                return False

        # STEP 2: Update member record (may include PK change from moniker to new_moniker)
        # If moniker is changing:
        #   - PostgreSQL CASCADE will automatically UPDATE map_member_flag.moniker
        #   - All existing flags migrate from old moniker to new moniker
        # If moniker is NOT changing:
        #   - Regular member update, no flag migration needed
        database.update(
            args,
            "engine.__member",
            moniker,
            rec,
            primarykey="moniker",
            mogrify=True,
            updatepk=True,  # Allow primary key to be updated
            commit=False,  # Keep in transaction; caller manages final commit
            conn=conn,
        )

        # STEP 3: If moniker is NOT changing but flags need updating, do it now
        # (If moniker WAS changing, we already updated flags in Step 1)
        if not moniker_is_changing and flags_dict:
            if not _update_member_flags(
                args, moniker, flags_dict, conn=conn, commit=False
            ):
                io.echo(
                    f"bbsengine6.member.update.170: Failed to update flags for {moniker}",
                    level="error",
                )
                conn.rollback()
                return False

        # Note: Caller (not this function) is responsible for final conn.commit()
        # This keeps the entire member update operation atomic

        # Clear thread-local caches if updating current user
        if moniker == getcurrentmoniker(args, conn=conn):
            clear_current_moniker_cache()
            clear_current_id_cache()

        return None

    except Exception:
        io.echo_traceback("bbsengine6.member.update.120:")
        # Roll back the open transaction so a failed update leaves nothing half-written.
        # The caller also rolls back; this keeps the failure explicit and the return False.
        conn.rollback()
        return False


def getcurrent(args, fields="*", **kwargs) -> dict | None:
    """The current member's record, looked up by moniker."""
    moniker = getcurrentmoniker(args, **kwargs)
    io.echo(f"bbsengine.member.getcurrent.100: {moniker=}", level="debug")
    if moniker is None:
        return None
    return getbymoniker(args, moniker, fields, **kwargs)

def getbymoniker(
    args, moniker: str | None = None, fields: str = "*", **kwargs
) -> dict | None:
    def _work(cur):
        if moniker is None:
            return None
        validated_fields = _validate_fields(fields)
        cur.execute(
            database.query(
                f"select {validated_fields}, timezone(tz, lastlogin) from $engine.member where moniker=$1",
                moniker,
            )
        )
        if cur.rowcount == 0:
            return None
        rec = cur.fetchone()
        io.echo(f"bbsengine.member.getbymoniker.120: rec={redact(rec)}", level="debug")
        return build(args, rec, **kwargs)

    if moniker is None:
        moniker = getcurrentmoniker(args, **kwargs)

    try:
        conn = kwargs.get("conn", None)
        if conn is not None:
            with database.cursor(conn) as cur:
                return _work(cur)
        pool = kwargs.get("pool", None)
        if pool is None:
            io.echo(f"bbsengine.member.getbymoniker.100: pool=None", level="error")
            return None
        with database.connect(args, pool=pool) as conn:
            with database.cursor(conn) as cur:
                return _work(cur)
    except Exception:
        io.echo_traceback("bbsengine6.member.getbymoniker.100:")
        return None


def getbyid(args, memberid, fields: str = "*", **kwargs):
    """Removed. The member table has no id column; use getbymoniker(args, moniker)."""
    raise RuntimeError(
        "member.getbyid() is removed: members are keyed by moniker. "
        "Use member.getbymoniker() instead."
    )

def checkflag(
    args, flag: str, moniker: str | None = None, mogrify: bool = False, **kwargs
):
    def _work(conn):
        if moniker is None:
            return None
        with database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    "select * from $engine.checkmemberflag($1, $2)", flag, moniker
                )
            )
            if cur.rowcount == 0:
                return None
            return cur.fetchone()["checkmemberflag"]

    if moniker is None:
        moniker = getcurrentmoniker(args, **kwargs)
        if moniker is None:
            io.echo(
                "bbsengine.member.checkflag.100: You do not exist! Go away!",
                level="error",
            )
            return None

    if flag is None:
        return None

    try:
        conn = kwargs.get("conn", None)
        if conn is None:
            pool = kwargs.get("pool", None)
            if pool is None:
                io.echo(f"bbsengine.member.checkflag.200: pool=None", level="critical")
                return None
            with database.connect(args, pool=pool, set_role=False) as conn:
                return _work(conn)
        return _work(conn)
    except Exception:
        io.echo_traceback("bbsengine6.member.checkflag.100:")
        return None


def _has_sysop_role(args, moniker: str, **kwargs) -> bool:
    """True when the member's login or data role is a member of the Postgres 'sysop' role.

    Checks both the member's data role (m_<moniker>) and the bare moniker role, since
    either can be granted sysop. Returns False when no such role exists.
    """
    def _work(conn):
        with database.cursor(conn) as cur:
            cur.execute(
                "SELECT 1 FROM pg_auth_members a "
                "JOIN pg_roles r ON r.oid = a.roleid "
                "JOIN pg_roles m ON m.oid = a.member "
                "WHERE r.rolname = 'sysop' AND m.rolname = ANY(%s)",
                ([f"m_{moniker}", moniker],),
            )
            return cur.fetchone() is not None

    try:
        conn = kwargs.get("conn", None)
        if conn is None:
            pool = kwargs.get("pool", None)
            if pool is None:
                return False
            with database.connect(args, pool=pool, set_role=False) as conn:
                return _work(conn)
        return _work(conn)
    except Exception:
        io.echo_traceback("bbsengine6.member._has_sysop_role.100:")
        return False


def is_sysop(args, moniker: str, **kwargs) -> bool:
    """True when the member is a sysop: the SYSOP flag is set, or the member's role is in sysop.

    The flag is the member's record. The role is the database grant the sysop console and
    the bank access functions check. Either source makes the member a sysop.
    """
    if issysop(args, moniker=moniker, **kwargs) is True:
        return True
    return _has_sysop_role(args, moniker, **kwargs) is True


def issysop(args, moniker: str | None = None, **kwargs) -> bool | None:
    """Check if the sysop flag is set on an account.

    Args:
        args: Application args
        moniker: Member moniker. If None, gets current user.
        **kwargs: Optional - conn, pool

    Returns:
        True if sysop flag is set, False if not, None on error/not logged in.
    """
    return checkflag(args, "sysop", moniker=moniker, **kwargs)


def getflags(args, moniker=None, **kwargs):
    io.echo(f"bbsengine.member.getflags.240: {moniker=}", level="debug")

    def _work(conn):
        with database.cursor(conn) as cur:
            cur.execute(
                database.query("select * from $engine.getflags($1)", moniker)
            )
            flags = {
                flag["name"]: {
                    "description": flag["description"],
                    "value": flag["value"],
                }
                for flag in cur.fetchall()
            }
            io.echo(f"bbsengine.member.getflags.200: {flags=}", level="debug")
            return flags

    io.echo(f"bbsengine.member.getflags.140: {kwargs=}", level="debug")
    try:
        pool = kwargs.get("pool", None)
        if pool is None:
            io.echo(f"bbsengine.member.getflags.220: pool is None", level="error")
            return None
        with database.connect(args, pool=pool) as conn:
            return _work(conn)
    except Exception as e:
        io.echo_traceback("bbsengine6.member.getflags.100: {e}")
        return None


def _update_member_flags(args, moniker, flags_dict, conn, commit=False) -> bool:
    """
    Helper to manage member flags in map_member_flag table.

    Updates or inserts flag values for a member using atomic UPSERT operations.
    For each flag in flags_dict, atomically updates if it exists or inserts if not.

    Args:
        args: Application args (for debug logging)
        moniker: Member moniker (target moniker)
        flags_dict: Dict of {flag_name: {value: bool, ...}, ...}
        conn: Database connection (must be open)
        commit: If True, commits transaction. If False, keeps it open.

    Returns:
        True on success, False if any flag operation fails (e.g., member doesn't exist)

    Note:
        - Each flag update is atomic (UPSERT operation)
        - If any flag fails, returns False immediately (transaction left intact for rollback)
        - FK constraint violations (member doesn't exist) return False
    """
    if not flags_dict:
        return True

    try:
        for name, data in flags_dict.items():
            io.echo(
                f"bbsengine6.member._update_member_flags: {name=} {data=}",
                level="debug",
            )
            # setflag now returns bool: True on success, False on FK violation
            success = setflag(args, name, data["value"], moniker=moniker, conn=conn)
            if not success:
                io.echo(
                    f"bbsengine6.member._update_member_flags.100: setflag failed for {name}",
                    level="error",
                )
                return False

        if commit is True:
            conn.commit()

        return True

    except Exception as e:
        io.echo_traceback(f"bbsengine6.member._update_member_flags.100: {e}")
        return False


def setflag(args, name, value, **kwargs) -> bool:
    """Set a flag value for a member using atomic UPSERT operation.

    Uses INSERT ... ON CONFLICT to atomically update or insert flag values.
    This ensures a single database operation without DELETE+INSERT fragility.

    Args:
        args: Application args (for debug logging)
        name: Flag name
        value: Flag value (boolean)
        **kwargs: Optional - moniker, mogrify, conn

    Returns:
        True on success
        False if member doesn't exist (FK constraint violation)
        May raise Exception on unexpected database errors
    """
    moniker = kwargs.get("moniker", None)
    mogrify = kwargs.get("mogrify", False)
    conn = kwargs.get("conn", None)

    if moniker is None:
        moniker = getcurrentmoniker(args, conn=conn)
        if moniker is None:
            return False

    util.logentry(f"setflag({name=}, {value=}, {moniker=})")

    try:
        # Use generic database.upsert() for atomic operation
        # This uses INSERT ... ON CONFLICT for atomicity
        result = database.upsert(
            args,
            "engine.map_member_flag",
            {"moniker": moniker, "name": name, "value": value},
            conflict_columns=["moniker", "name"],
            update_columns=["value"],
            mogrify=mogrify,
            commit=False,  # Keep in transaction; caller manages final commit
            conn=conn,
        )

        return result

    except Exception as e:
        # Check if this is a FK constraint violation (member doesn't exist)
        error_msg = str(e)
        if "fk_mmf_membermoniker" in error_msg.lower():
            # Member doesn't exist - this is expected in some cases
            # Return False so caller can handle gracefully
            io.echo(
                f"bbsengine6.member.setflag: FK constraint violated for moniker={moniker}",
                level="warn",
            )
            return False

        # Unexpected error - log and propagate
        io.echo_traceback("bbsengine6.member.setflag.100:")
        raise


# def getflag(args, name, moniker=None, **kwargs):
#  if moniker is None:
#    moniker = getcurrentmoniker(args)
#    if moniker is None:
#      io.echo("You do not exist! Go away!", level="error")
#      return None
#
#  sql = "select flag.name as name, coalesce(mmf.value, flag.defaultvalue) as value from engine.flag left outer join engine.map_member_flag as mmf on flag.name = mmf.name where flag.name=%s"
#  dat = (name,)
#  sql +="  and mmf.moniker=%s"
#  dat.append(moniker)
#
#  try:
#    with database.connect(args, pool=pool) as conn:
#      with database.cursor(conn) as cur:
#        cur.execute(sql, dat)
#        if cur.rowcount == 0:
#          return None
#        rec = cur.fetchone()
#        return rec["value"]
#  except psycopg.DatabaseError as e:
#    io.echo(f"bbsengine6.member.getflag.100: database error: {e}", level="error")
#    raise

# def updateflag(args, flag, **kwargs):
##  mogrify = kwargs.get("mogrify", False)
##  conn = kwargs.get("conn", database.connect(args))
#
#  sql = "update flag set defaultvalue=%s, description=%s where name=%s"
#  dat = (flag["defaultvalue"], flag["description"], flag["name"])
#  try:
#    with database.connect(args, readonly=False) as conn:
#      with database.cursor(conn) as cur:
#        cur.execute(sql, dat)
#        return
#  except psycopg.DatabaseError as e:
#    io.echo(f"bbsengine6.member.updateflag.100: database error: {e}", level="error")
#    raise

# def getflags(args, membermoniker=None):
#    """Retrieves a dictionary of flags for a member.
#
#    Args:
#        args: A dictionary containing database connection parameters.
#        membermoniker (optional): The unique identifier of the member.
#            If None, returns the flags with default values.
#
#    Returns:
#        A dictionary of flags, where the key is the flag name and the value is
#        a dictionary containing the description and the value (either the member-specific value or the default value from the database, converted to True or False as appropriate).
#    """
#
#    sql = """
#        SELECT flag.name, flag.description,
#               coalesce(engine.map_member_flag.value, flag.defaultvalue) AS value
#        FROM engine.flag
#        LEFT OUTER JOIN engine.map_member_flag ON flag.name = engine.map_member_flag.name
#        AND engine.map_member_flag.moniker = %s
#    """
#
#    try:
#        with database.connect(args) as conn:
#          with database.transaction(conn, readonly=True):
#            with database.cursor(conn) as cur:
#                if membermoniker is None:
#                    # Use None as the parameter when membermoniker is None
#                    cur.execute(sql, (None,))
#                else:
#                    cur.execute(sql, (membermoniker,))
#                flags = {}
#                for row in cur.fetchall():
##                    name, description, value = row
#                    if row["value"].lower() in ('t', 'true', '1'):
#                        value = True
#                    else:
#                        value = False
#                    flags[row["name"]] = {"description": row["description"], "value": row["value"]}
#    except psycopg.DatabaseError as e:
#        io.echo(f"bbsengine6.member.getflags.120: Database error: {e}", level="error")
#        raise
#
#    if args.debug is True:
#      io.echo(f"bbsengine6.member.getflags.100: {flags=}", level="debug")
#    return flags


def setpassword(args, plaintextpassword: str, moniker: str, **kwargs):
    """Set ``engine.__member.password`` for ``moniker`` to a fresh bcrypt hash.

    Mirrors the PHP-side ``bbsengine6\\member\\lib\\setpassword``
    (libmember.php). The hash is produced locally by
    ``bbsengine6.util.encryptpassword`` (which delegates to
    ``password.hash_password`` — single source of truth
    for new password hashes) so the SQL UPDATE does not need a
    ``crypt(..., gen_salt('bf'))`` round-trip.

    Returns ``True`` on a successful UPDATE (one row matched),
    ``False`` if the UPDATE matched zero rows (moniker does not
    exist), ``None`` if no connection could be resolved.

    CONN_POOL_PATTERN: resolves cursor from kwargs in priority order:
    1. cur= - use caller's existing cursor
    2. conn= - use caller's existing connection
    3. pool= - borrow connection from caller's pool
    4. args= - build/cache pool via database.getpool(args)
    """
    encrypted = util.encryptpassword(plaintextpassword)

    def _write(cur):
        cur.execute(
            database.query(
                "update $engine.__member set password=$1 where moniker=$2",
                encrypted,
                moniker,
            )
        )
        return cur.rowcount == 1

    try:
        cur = kwargs.get("cur")
        if cur is not None:
            return _write(cur)
        conn = kwargs.get("conn")
        if conn is not None:
            with database.cursor(conn) as cur:
                return _write(cur)
        pool = kwargs.get("pool")
        if pool is None:
            if args is not None:
                pool = database.getpool(args)
            else:
                io.echo("bbsengine6.member.setpassword.100: pool=None", level="error")
                return None
        with database.connect(args, pool=pool) as conn:
            with database.cursor(conn) as cur:
                return _write(cur)
    except Exception:
        io.echo_traceback("bbsengine6.member.setpassword.200:")
        return None


_BCRYPT_PREFIX_RE = re.compile(r"^\$2[abxy]\$")
_MD5CRYPT_PREFIX_RE = re.compile(r"^\$1\$")
_BCRYPT_LENGTH = 60


PasswordHashAudit = namedtuple(
    "PasswordHashAudit",
    ["present", "non_empty", "prefix", "is_bcrypt", "is_md5crypt", "length_ok"],
)


def audit_password_hash(args, moniker: str, **kwargs):
    """Read engine.__member.password for ``moniker`` and report its format.

    Returns a ``PasswordHashAudit`` namedtuple with structural flags so the
    caller (and tests) can assert against each one independently. Emits a
    ``level="warning"`` log on any ``False`` health flag or any ``True``
    ``is_md5crypt`` flag; emits ``level="ok"`` on the fully-healthy path.

    The 2026-08-22 ``bed auth login`` incident took four ``psql`` probes to
    diagnose because ``checkpassword`` silently returned ``False`` on a
    ``$1$`` MD5-crypt hash. Wiring this into ``checkpassword`` produces one
    diagnostic line per auth attempt so the operator sees the failure mode
    directly.

    CONN_POOL_PATTERN: resolves cursor from kwargs in priority order:
    1. cur= - use caller's existing cursor
    2. conn= - use caller's existing connection
    3. pool= - borrow connection from caller's pool
    4. args= - build/cache pool via database.getpool(args)
    """
    def _audit(cur):
        qualified_member = _qualified("member", args)
        cur.execute(
            database.query(
                f"select password from {qualified_member} where moniker=%s",
            ),
            (moniker,),
        )
        row = cur.fetchone()
        if row is None:
            audit = PasswordHashAudit(
                present=False,
                non_empty=False,
                prefix="",
                is_bcrypt=False,
                is_md5crypt=False,
                length_ok=False,
            )
            io.echo(
                f"bbsengine6.audit_password_hash: {moniker} not found in "
                f"{qualified_member}",
                level="warning",
            )
            return audit

        stored = row["password"]
        present = stored is not None
        non_empty = present and stored != ""
        prefix = stored[:4] if non_empty else ""
        is_bcrypt = bool(non_empty and _BCRYPT_PREFIX_RE.match(prefix))
        is_md5crypt = bool(non_empty and _MD5CRYPT_PREFIX_RE.match(prefix))
        length_ok = bool(is_bcrypt and len(stored) == _BCRYPT_LENGTH)

        audit = PasswordHashAudit(
            present=present,
            non_empty=non_empty,
            prefix=prefix,
            is_bcrypt=is_bcrypt,
            is_md5crypt=is_md5crypt,
            length_ok=length_ok,
        )

        if is_md5crypt:
            io.echo(
                f"bbsengine6.audit_password_hash: {moniker} password is "
                f"MD5-crypt ({stored[:20]}...), migrate to bcrypt",
                level="warning",
            )
            return audit

        if not (present and non_empty and is_bcrypt and length_ok):
            reasons = []
            if not present:
                reasons.append("NULL")
            elif not non_empty:
                reasons.append("empty")
            if non_empty and not is_bcrypt:
                reasons.append(f"prefix={prefix!r} (not bcrypt)")
            if non_empty and is_bcrypt and not length_ok:
                reasons.append(f"length={len(stored)} (expected {_BCRYPT_LENGTH})")
            io.echo(
                f"bbsengine6.audit_password_hash: {moniker} password "
                f"unhealthy: {', '.join(reasons)}",
                level="warning",
            )
            return audit

        io.echo(
            f"bbsengine6.audit_password_hash: {moniker} password healthy "
            f"(bcrypt, length={len(stored)})",
            level="ok",
        )
        return audit

    cur = kwargs.get("cur", None)
    if cur is not None:
        return _audit(cur)
    conn = kwargs.get("conn", None)
    if conn is not None:
        with database.cursor(conn) as cur:
            return _audit(cur)
    pool = kwargs.get("pool", None)
    if pool is None:
        if args is not None:
            pool = database.getpool(args)
        else:
            io.echo("bbsengine6.audit_password_hash.100: pool=None", level="error")
            return None
    with database.connect(args, pool=pool) as conn:
        with database.cursor(conn) as cur:
            return _audit(cur)


def audit_password_column(args, **kwargs):
    """Return the list of monikers holding a legacy MD5-crypt hash.

    Used by ``test_member_legacy_hash_audit.py`` to assert no production
    row holds a ``$1$`` hash, and by the operator CLI for one-shot
    migration audits. The query matches the discovery query in
    ``zoid6/TODO.md`` "Password column hardening":

        SELECT moniker
          FROM engine.__member
         WHERE password IS NOT NULL
           AND password ~ '^\\$1\\$';

    CONN_POOL_PATTERN: resolves cursor from kwargs in priority order:
    1. cur= - use caller's existing cursor
    2. conn= - use caller's existing connection
    3. pool= - borrow connection from caller's pool
    4. args= - build/cache pool via database.getpool(args)
    """
    def _scan(cur):
        qualified_member = _qualified("member", args)
        cur.execute(
            database.query(
                f"select moniker from {qualified_member} "
                f"where password is not null and password ~ '^\\$1\\$'",
            )
        )
        return [row["moniker"] for row in cur.fetchall()]

    cur = kwargs.get("cur", None)
    if cur is not None:
        return _scan(cur)
    conn = kwargs.get("conn", None)
    if conn is not None:
        with database.cursor(conn) as cur:
            return _scan(cur)
    pool = kwargs.get("pool", None)
    if pool is None:
        if args is not None:
            pool = database.getpool(args)
        else:
            io.echo("bbsengine6.audit_password_column.100: pool=None", level="error")
            return None
    with database.connect(args, pool=pool) as conn:
        with database.cursor(conn) as cur:
            return _scan(cur)


def checkpassword(
    args, plaintextpassword: str, membermoniker: str | None = None, **kwargs
):
    """Check if plaintextpassword matches member's stored password.

    Mirrors the PHP-side ``bbsengine6\\member\\lib\\checkpassword``
    (libmember.php). No PostgreSQL ``crypt(plaintext, password)``
    round-trip: the stored hash is fetched with one SELECT and
    verified locally via :func:`password.verify_password`
    (with a stdlib ``crypt()`` fallback for legacy ``$1$`` MD5-crypt
    hashes).

    Successful verify of a legacy hash triggers the
    opportunistic-rehash path: :func:`password.needs_rehash`
    classifies the stored hash; on a True classification, this
    function calls :func:`rehashpassword` to rewrite the column to a
    fresh ``$2b$06$...`` hash. The column is healed over time
    without operator intervention.

    Algorithm coverage (in priority order)
      1. Python stdlib ``crypt(plaintext, stored)`` — handles every
         ``crypt(3)`` variant glibc supports: ``$1$`` MD5-crypt,
         ``$5$`` SHA-256-crypt, ``$6$`` SHA-512-crypt, and the
         ``$2[abxy]$`` bcrypt family. Constant-time via the
         underlying libc implementation.
      2. ``bcrypt.checkpw`` (pyca) — bcrypt-specific fallback for
         platforms where stdlib ``crypt`` lacks bcrypt support.

    Returns:
        True iff plaintext verifies against the stored hash
        (any algorithm). On a successful verify of a legacy hash,
        the column is rewritten in place.

    CONN_POOL_PATTERN: resolves cursor from kwargs in priority order:
    1. cur= - use caller's existing cursor
    2. conn= - use caller's existing connection
    3. pool= - borrow connection from caller's pool
    4. args= - build/cache pool via database.getpool(args)
    """
    if membermoniker is None:
        membermoniker = getcurrentmoniker(args)
        if membermoniker is None:
            io.echo("You do not exist! Go away!", level="error")
            return None

    if getattr(args, "debug", False) is True:
        io.echo(f"checkpassword: {membermoniker=} (password value not logged)", level="debug")

    def _work(cur):
        qualified_member = _qualified("member", args)
        # Single SELECT to fetch the stored hash. Replaces the prior
        # ``select 1 ... where password=crypt(%s, password)`` PG
        # round-trip so the verify runs locally.
        cur.execute(
            database.query(
                f"select password from {qualified_member} where moniker=%s",
            ),
            (membermoniker,),
        )
        row = cur.fetchone()
        if row is None:
            return False
        stored = row["password"]
        if stored is None or stored == "":
            return plaintextpassword == ""

        # Per-auth audit on the same cursor (one diagnostic line per
        # login attempt; the 2026-08-22 incident took four psql
        # probes to diagnose because this hook was missing).
        audit_password_hash(args, membermoniker, cur=cur)

        # Local verify. _verify_any handles $1$ MD5-crypt via stdlib
        # crypt() and bcrypt via bcrypt.checkpw.
        ok = _verify_any(plaintextpassword, stored)
        if not ok:
            io.echo(
                f"bbsengine6.member.checkpassword.200: verify failed "
                f"for {membermoniker} "
                f"(stored={password.classify_hash(stored)})",
                level="debug",
            )
            return False

        # Opportunistic rehash: successful verify of a legacy hash
        # transparently rewrites the column to a fresh bcrypt hash.
        if password.needs_rehash(stored):
            io.echo(
                f"bbsengine6.member.checkpassword.210: opportunistic "
                f"rehash for {membermoniker} "
                f"(was={password.classify_hash(stored)})",
                level="debug",
            )
            rehashpassword(
                args, membermoniker, plaintextpassword,
                conn=kwargs.get("conn"), pool=kwargs.get("pool"),
            )
        return True

    try:
        cur = kwargs.get("cur")
        if cur is not None:
            return _work(cur)
        conn = kwargs.get("conn")
        if conn is not None:
            with database.cursor(conn) as cur:
                return _work(cur)
        pool = kwargs.get("pool")
        if pool is None:
            if args is not None:
                pool = database.getpool(args)
            else:
                io.echo("bbsengine6.member.checkpassword.100: pool=None", level="error")
                return None
        with database.connect(args, pool=pool) as conn:
            with database.cursor(conn) as cur:
                return _work(cur)
    except Exception:
        io.echo_traceback("bbsengine6.member.checkpassword.300:")
        return None


def _verify_any(plaintext: str, stored: str) -> bool:
    """Verify plaintext against a stored hash of any supported variant.

    Tries Python stdlib ``crypt(plaintext, stored)`` first — handles
    ``$1$`` MD5-crypt, ``$5$`` SHA-256-crypt, ``$6$`` SHA-512-crypt,
    and the ``$2[abxy]$`` bcrypt family all in one path, with the
    constant-time guarantees of the underlying libc implementation.

    Falls through to ``bcrypt.checkpw`` (pyca) as a bcrypt-specific
    fallback for edge cases where stdlib ``crypt`` is configured
    without bcrypt support on unusual platforms.

    Returns ``False`` (never raises) on empty / None input or any
    malformed stored hash so callers can use a single truthiness
    check.
    """
    if not plaintext or not isinstance(plaintext, str):
        return False
    if not stored or not isinstance(stored, str):
        return False
    import crypt as _crypt
    try:
        if _crypt.crypt(plaintext, stored) == stored:
            return True
    except (ValueError, TypeError, OSError):
        pass
    try:
        return bcrypt.checkpw(
            plaintext.encode("utf-8"), stored.encode("ascii")
        )
    except (ValueError, TypeError):
        return False


def rehashpassword(args, moniker: str, plaintext: str, **kwargs):
    """Rewrite ``engine.__member.password`` for ``moniker`` with a fresh bcrypt hash.

    Mirrors the PHP-side ``bbsengine6\\member\\lib\\rehashpassword``
    (libmember.php). Single UPDATE statement, no
    ``crypt()/gen_salt()`` round-trip. The hash is produced locally
    by ``bbsengine6.util.encryptpassword`` (which delegates to
    ``password.hash_password``).

    Called by :func:`checkpassword` after a successful verify of a
    non-healthy hash (:func:`password.needs_rehash`
    returned True) to heal the column to a fresh ``$2b$06$...``
    value on the next successful login — no operator action
    required.

    CONN_POOL_PATTERN: resolves cursor from kwargs in priority order:
    1. cur= - use caller's existing cursor
    2. conn= - use caller's existing connection
    3. pool= - borrow connection from caller's pool
    4. args= - build/cache pool via database.getpool(args)

    Returns:
        True on successful UPDATE (one row matched), False if no
        row matched, None on connection failure.
    """
    encrypted = util.encryptpassword(plaintext)

    def _write(cur):
        cur.execute(
            database.query(
                "update $engine.__member set password=$1 where moniker=$2",
                encrypted,
                moniker,
            )
        )
        return cur.rowcount == 1

    try:
        cur = kwargs.get("cur")
        if cur is not None:
            return _write(cur)
        conn = kwargs.get("conn")
        if conn is not None:
            with database.cursor(conn) as cur:
                return _write(cur)
        pool = kwargs.get("pool")
        if pool is None:
            if args is not None:
                pool = database.getpool(args)
            else:
                io.echo("bbsengine6.member.rehashpassword.100: pool=None", level="error")
                return None
        with database.connect(args, pool=pool) as conn:
            with database.cursor(conn) as cur:
                return _write(cur)
    except Exception:
        io.echo_traceback("bbsengine6.member.rehashpassword.200:")
        return None


def setattrs(args, attrs: dict, moniker=None, **kwargs):
    reset = kwargs.get("reset", False)

    if moniker is None:
        moniker = getcurrentmoniker(args)
        if moniker is None:
            io.echo("You do not exist! Go Away!", level="error")
            return None

    cur = kwargs.get("cur", None)
    if cur is None:
        io.echo("bbsengine.member.setattrs.100: cur=None", level="error")
        return None

    if reset is False:
        q = database.query(
            "update $engine.__member set attrs=attrs||$1 where moniker=$2",
            database.Jsonb(attrs),
            moniker,
        )
    else:
        q = database.query(
            "update $engine.__member set attrs=$1 where moniker=$2",
            database.Jsonb(attrs),
            moniker,
        )

    try:
        return cur.execute(q)
    except Exception:
        io.echo_traceback("bbsengine6.member.setattrs.100:")
        return None


_VERIFY_MEMBER_COLUMNS = frozenset({"loginid", "moniker", "email", "name"})


def _verify_member(
    fn_name: str,
    args,
    name,
    column: str,
    pool,
    *,
    expect_found: bool,
):
    """Shared implementation for verifyMemberFound / verifyMemberNotFound."""
    if pool is None:
        io.echo(f"bbsengine6.member._verify_member.100: pool is required ", level="error")
        return None

    if column not in _VERIFY_MEMBER_COLUMNS:
        io.echo(
            f"bbsengine6.member._verify_member.110: column {column!r} not whitelisted",
            level="error",
        )
        return None

    # column is whitelisted, safe to interpolate into the identifier slot.
    qualified_member = _qualified("member", args)
    sql = f"select 1 from {qualified_member} where {column} = %s"

    try:
        with database.connect(args, pool=pool) as conn:
            with database.cursor(conn) as cur:
                cur.execute(database.query(sql), (name,))
                return (cur.rowcount > 0) is expect_found
    except Exception as e:
        io.echo_traceback(f"bbsengine6.member._verifymember.200 ({fn_name}): {e}")
        return None

def verifyMemberNotFound(args, name, *, column="loginid", conn=None, pool=None):
    """Check that a member does NOT exist in the database.

    The function borrows a connection from ``pool`` (or from a pool
    resolved via ``database.getpool(args)`` if ``pool`` is not given).
    If no pool can be obtained, the function logs an error and
    returns None.

    Returns True if the member is absent, False if present, None on error.
    """
    return _verify_member(
        "verifyMemberNotFound",
        args,
        name,
        column,
        pool,
        expect_found=False,
    )


def verifyMemberFound(args, name, *, column="loginid", conn=None, pool=None):
    """Check if a member exists in the database.

    The function borrows a connection from ``pool`` (or from a pool
    resolved via ``database.getpool(args)`` if ``pool`` is not given).
    If no pool can be obtained, the function logs an error and
    returns None.

    Returns True if the member is present, False if absent, None on error.
    """
    return _verify_member(
        "verifyMemberFound",
        args,
        name,
        column=column,
        pool=pool,
        expect_found=True,
    )




def moniker_exists(args, moniker: str, **kwargs) -> bool | None:
    """Check if a member moniker exists in the database.

    Validates moniker format and checks existence in engine.member table.

    Args:
        args: Application args
        moniker: Member moniker to validate (case-insensitive via citext)
        **kwargs: Required - pool=

    Returns:
        bool: True if moniker exists, False if not, None on error
        (including when pool= is missing from kwargs)

    Raises:
        ValueError: If moniker format is invalid
            - Empty or None
            - Exceeds 50 characters
            - Contains non-ASCII characters
            - Contains non-printable characters

    Examples:
        >>> moniker_exists(args, "alice", pool=pool)
        True
        >>> moniker_exists(args, "baduser", pool=pool)
        False
        >>> moniker_exists(args, "café", pool=pool)  # raises ValueError
        ValueError: Invalid moniker: contains non-ASCII characters
        >>> moniker_exists(args, "alice")  # no pool= -> None
    """
    # Validate moniker format and content
    if not moniker or not isinstance(moniker, str):
        raise ValueError("Invalid moniker: must be non-empty string")

    if moniker.startswith("@"):
        raise ValueError("Invalid moniker: cannot start with '@'")

    if " " in moniker:
        raise ValueError("Invalid moniker: cannot contain spaces")

    if len(moniker) > 50:
        raise ValueError(f"Invalid moniker: exceeds 50 characters ({len(moniker)})")

    # Validate printable ASCII only (0x20 to 0x7E)
    for i, char in enumerate(moniker):
        code = ord(char)
        # Printable ASCII range: 0x20 (space) to 0x7E (tilde)
        if code < 0x20 or code > 0x7E:
            raise ValueError(
                f"Invalid moniker: contains non-printable character at position {i}: "
                f"{repr(char)} (0x{code:02x}). Only ASCII (0x20-0x7E) allowed."
            )

    # Check existence using existing verifyMemberFound with moniker column
    return verifyMemberFound(args, moniker, column="moniker", **kwargs)


def has_password(args, moniker: str, **kwargs) -> bool:
    """Check if a member has a password set (non-empty).

    Args:
        args: Application args
        moniker: Member moniker to check
        **kwargs: Optional - pool, conn, cur

    Returns:
        bool: True if member has a password, False if password is empty/missing
    """
    conn = kwargs.get("conn", None)
    pool = kwargs.get("pool", None)

    def _work(conn):
        try:
            with database.cursor(conn) as cur:
                qualified_member = _qualified("member", args)
                cur.execute(
                    database.query(
                        f"SELECT password FROM {qualified_member} WHERE moniker = %s",
                    ),
                    (moniker,),
                )
                row = cur.fetchone()
                if row is None:
                    return False
                return row["password"] is not None and row["password"] != ""
        except Exception:
            io.echo_traceback("bbsengine6.member.has_password.100:")
            return False

    if conn is not None:
        return _work(conn)
    elif pool is not None:
        try:
            with database.connect(args, pool=pool) as conn:
                return _work(conn)
        except Exception:
            io.echo_traceback("bbsengine6.member.has_password.200:")
            return False
    else:
        try:
            pool = database.getpool(args)
            with database.connect(args, pool=pool) as conn:
                return _work(conn)
        except Exception:
            io.echo_traceback("bbsengine6.member.has_password.300:")
            return False


def insert(args, member, **kwargs):
    """
    Insert a new member record.

    Inserts the member into __member table, then inserts any flags via helper function.
    All operations kept in a single transaction (commit=False by default).
    Caller is responsible for final conn.commit() or conn.rollback().

    Transaction semantics:
    1. INSERT into __member (member becomes visible in current transaction)
    2. For each flag in flags_dict: DELETE + INSERT in map_member_flag
    3. FK constraints are satisfied because member exists in same transaction
    4. Caller commits entire operation atomically

    Args:
        args: Application args
        member: Member dict with optional 'flags' key
        **kwargs: Optional - table (default "engine.__member"), conn, commit (default False)

    Returns:
        New moniker on success, False/None on error
    """
    if member is None:
        io.echo(f"bbsengine6.member.insert.120: no member present", level="warn")
        return None

    table = kwargs.get("table", "engine.__member")
    conn = kwargs.get("conn", None)

    # Bypass the shape validation when called from register_module_member.
    # The bypass path already validates namespaced-lowercase-shape upstream,
    # and the standard validator rejects namespaced monikers entirely.
    if not kwargs.pop("_skip_shape_validation", False):
        _validate_moniker_shape(member.get("moniker"))

    cols = copy.copy(member)
    flags_dict = cols.pop("flags", None)

    if "attrs" in cols:
        del cols["attrs"]
        io.echo(f"bbsengine6.insert.140: removed 'attrs' from member")
    if "id" in cols:
        del cols["id"]
        io.echo(f"bbsengine6.insert.200: removed 'id' from member")
    # The plaintext never reaches engine.__member. The add flow hashes it with setpassword
    # after the insert; chk_member_password_bcrypt rejects anything else.
    if "password" in cols:
        del cols["password"]
        io.echo(f"bbsengine6.insert.300: removed 'password' from member (set via setpassword)")

    io.echo(f"bbsengine6.member.insert.100: member={redact(member)}", level="debug")

    try:
        # Insert member record (commit=False to keep in same transaction)
        moniker = database.insert(
            args,
            table,
            cols,
            commit=False,  # Keep in transaction; caller manages final commit
            **kwargs,
        )

        if not moniker:
            io.echo_traceback("bbsengine6.member.insert.110: database.insert failed")
            return False

        # Handle flags using helper function (same transaction)
        if flags_dict and conn is not None:
            if not _update_member_flags(
                args, moniker, flags_dict, conn=conn, commit=False
            ):
                io.echo_traceback(
                    "bbsengine6.member.insert.130: _update_member_flags failed"
                )
                return False

        return moniker

    except Exception:
        io.echo_traceback("bbsengine6.member.insert.150:")
        return False


def count(args, **kwargs):
    def _work(cur):
        cur.execute(database.query("select count(moniker) from $engine.member"))
        if cur.rowcount == 0:
            return None
        res = cur.fetchone()
        count = res["count"]
        return count

    conn = kwargs.get("conn", None)
    if conn is None:
        io.echo("bbsengine6.member.count.100: conn=None", level="error")
        return None
    try:
        with database.cursor(conn) as cur:
            return _work(cur)
    except Exception:
        io.echo_traceback("bbsengine6.member.count.100:")
        return None


def group_exists(args, group_name: str, **kwargs) -> bool | None:
    """Check if a group exists in the database.

    Validates group name format and checks existence in engine.__message_group.

    Args:
        args: Application args
        group_name: Group name to validate (case-sensitive)
        **kwargs: Optional - pool, conn

    Returns:
        bool: True if group exists, False if not, None on error

    Raises:
        ValueError: If group_name format is invalid
            - Empty or None
            - Exceeds 100 characters
            - Contains non-ASCII characters
            - Contains non-printable characters

    Examples:
        >>> group_exists(args, "ops", pool=pool)
        True
        >>> group_exists(args, "nonexistent", pool=pool)
        False
    """
    # Validate group name format
    if not group_name or not isinstance(group_name, str):
        raise ValueError("Invalid group name: must be non-empty string")

    if len(group_name) > 100:
        raise ValueError(
            f"Invalid group name: exceeds 100 characters ({len(group_name)})"
        )

    # Validate printable ASCII only (0x20 to 0x7E)
    for i, char in enumerate(group_name):
        code = ord(char)
        # Printable ASCII range: 0x20 (space) to 0x7E (tilde)
        if code < 0x20 or code > 0x7E:
            raise ValueError(
                f"Invalid group name: contains non-printable character at position {i}: "
                f"{repr(char)} (0x{code:02x}). Only ASCII (0x20-0x7E) allowed."
            )

    # Check existence
    conn = kwargs.get("conn", None)
    if conn is None:
        pool = kwargs.get("pool", None)
        if pool is None:
            io.echo("bbsengine6.member.group_exists.100: pool=None", level="error")
            return None
        conn = database.connect(args, pool=pool)

    try:
        with database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    "SELECT 1 FROM $engine.__message_group WHERE name=$1 LIMIT 1",
                    group_name,
                )
            )
            return cur.rowcount > 0
    except Exception:
        io.echo_traceback("bbsengine6.member.group_exists.100:")
        return None


def get_group_members(args, group_name: str, **kwargs) -> list[str] | None:
    """Get all member monikers in a group, recursively expanding nested groups.

    Retrieves all members of a message group from engine.__message_group_member,
    recursively expanding any nested groups. Includes cycle detection to prevent
    infinite loops from circular group references.

    Args:
        args: Application args
        group_name: Name of the group
        **kwargs: Optional - pool, conn, _visited (internal: set of visited groups for cycle detection)

    Returns:
        list[str]: List of member monikers in the group (empty list if no members)
        None: On error

    Raises:
        ValueError: If group_name format is invalid or circular reference detected

    Examples:
        >>> get_group_members(args, "ops", pool=pool)
        ["alice", "bob", "charlie"]  # Includes members from nested groups
        >>> get_group_members(args, "ops", pool=pool)
        []  # Empty group
        >>> get_group_members(args, "circular", pool=pool)
        ValueError: Circular group reference detected: circular -> ... -> circular
    """
    # Validate group name (reuse validation from group_exists)
    if not group_name or not isinstance(group_name, str):
        raise ValueError("Invalid group name: must be non-empty string")

    if len(group_name) > 100:
        raise ValueError(
            f"Invalid group name: exceeds 100 characters ({len(group_name)})"
        )

    # Validate printable ASCII only
    for i, char in enumerate(group_name):
        code = ord(char)
        if code < 0x20 or code > 0x7E:
            raise ValueError(
                f"Invalid group name: contains non-printable character at position {i}: "
                f"{repr(char)} (0x{code:02x}). Only ASCII (0x20-0x7E) allowed."
            )

    # Initialize visited set for cycle detection
    visited = kwargs.get("_visited", None)
    if visited is None:
        visited = set()
    else:
        # Make a copy so we don't modify the caller's set
        visited = set(visited)

    # Detect circular references
    if group_name in visited:
        raise ValueError(
            f"Circular group reference detected: {group_name} is already being expanded"
        )

    visited.add(group_name)

    # Open the connection (or use the caller-supplied one) inside a `with`
    # so it is always closed on return — previously this assigned the
    # context-manager object without entering it, leaking the connection and
    # crashing on .cursor().
    conn = kwargs.get("conn", None)
    own_conn = False
    if conn is None:
        pool = kwargs.get("pool", None)
        if pool is None:
            io.echo("bbsengine6.member.get_group_members.100: pool=None", level="error")
            return None
        conn_cm = database.connect(args, pool=pool)
        conn = conn_cm.__enter__()
        own_conn = True

    try:
        try:
            with database.cursor(conn) as cur:
                cur.execute(
                    database.query(
                        "SELECT gm.member_moniker FROM $engine.__message_group_member gm "
                        "JOIN $engine.__message_group g ON g.id = gm.group_id "
                        "WHERE g.name=$1 ORDER BY gm.member_moniker",
                        group_name,
                    )
                )

                if cur.rowcount == 0:
                    return []

                members = []
                for row in cur.fetchall():
                    if isinstance(row, dict):
                        member_moniker = row.get("member_moniker")
                    else:
                        member_moniker = row[0]

                    if not member_moniker:
                        continue

                    # Check if this member is itself a group
                    is_nested_group = group_exists(args, member_moniker, conn=conn)

                    if is_nested_group:
                        # Recursively expand nested group with cycle detection
                        nested_members = get_group_members(
                            args,
                            member_moniker,
                            conn=conn,
                            _visited=visited,
                        )
                        if nested_members is not None:
                            members.extend(nested_members)
                    else:
                        # Regular member (moniker)
                        members.append(member_moniker)

                # Remove duplicates while preserving order
                seen = set()
                unique_members = []
                for member in members:
                    if member not in seen:
                        seen.add(member)
                        unique_members.append(member)

                return unique_members
        except ValueError:
            # Re-raise validation errors (like circular reference detection)
            raise
        except Exception:
            io.echo_traceback("bbsengine6.member.get_group_members.100:")
            return None
    finally:
        if own_conn:
            try:
                conn_cm.__exit__(None, None, None)
            except Exception:
                pass


# --- bank balance -----------------------------------------------------------
#
# getbalance returns a member's balance. Order: bed's bank (short-lived socket),
# then the local bank account, then member.credits. A real zero balance is 0;
# a missing bank account is not, and falls back to credits.


def _db_account(args, moniker: str, **kwargs) -> dict | None:
    """The local bank account row for ``moniker``, or None if there is none."""
    from bbsengine6.bank import BankService

    return BankService(args).account.get(moniker)


def _balance_reason_echo(reason: str, moniker: str, bed_name: str = "") -> None:
    """Debug-level line that says why bed's balance was or was not used.

    ``bed_name`` is appended as ``bed=<name>`` when bed answered (only then).
    """
    bed_part = f" bed={bed_name}" if bed_name else ""
    io.echo(
        f"bbsengine6.member.getbalance.reason: moniker={moniker} reason: {reason}{bed_part}",
        level="debug",
    )


def getbalance_info(
    args, moniker: str | None = None, *, bed_fetch=None, **kwargs
) -> dict | None:
    """The member's balance, where it came from, and why bed was or was not used.

    Order: bed's bank ("<bed name> bank", or "bed bank" without a name), then the local bank
    account ("bank"), then the member's credits ("credits"). A NULL credits value counts as 0.
    ``bed_fetch(args, moniker)`` supplies bed's bank reply (``{"balance", "account", "bed_name"}``)
    and may raise. With no ``bed_fetch`` bed is not consulted. ``reason`` is one of: ok,
    bed_refused: <code>, bed_down: <exception>, no_bank_account, no_bed_source. It is also echoed
    at debug level. Returns None when there is no member.
    """
    if moniker is None:
        moniker = getcurrentmoniker(args, **kwargs)
        if moniker is None:
            return None

    if bed_fetch is None:
        reason = "no_bed_source"
    else:
        try:
            reply = bed_fetch(args, moniker)
        except Exception as exc:
            code = getattr(exc, "code", None)
            reason = f"bed_refused: {code}" if code else f"bed_down: {exc.__class__.__name__}"
            # The reason stays short for callers; the cause is printed at debug level so a
            # 'bed_down' can be traced to the database or auth error behind it.
            io.echo(f"bbsengine6.member.getbalance.cause: moniker={moniker} {exc}", level="debug")
        else:
            if reply.get("account"):
                name = (reply.get("bed_name") or "").strip()
                _balance_reason_echo("ok", moniker, bed_name=name)
                return {
                    "balance": int(reply["balance"]),
                    "source": f"{name} bank" if name else "bed bank",
                    "reason": "ok",
                }
            reason = "no_bank_account"

    _balance_reason_echo(reason, moniker)

    account = _db_account(args, moniker, **kwargs)
    if account is not None:
        return {"balance": int(account["balance"]), "source": "bank", "reason": reason}

    current = getcurrent(args, fields="credits", **kwargs)
    if current is None:
        return None
    return {"balance": int(current["credits"] or 0), "source": "credits", "reason": reason}


def getbalance(args, moniker: str | None = None, **kwargs) -> int | None:
    """The member's balance as a number (see getbalance_info for the source)."""
    info = getbalance_info(args, moniker, **kwargs)
    return None if info is None else info["balance"]


def migrate_legacy_credits(
    args,
    moniker: str,
    *,
    pool_account: str,
    initial_amount: int,
    conn=None,
) -> dict:
    """Move legacy ``engine.__member.credits`` into the member's bank account once, on the caller's connection.

    Generic: the caller supplies the pool account and configured initial amount; this module names no game or pool.
    The member row is locked, and bank changes plus ``credits = NULL`` share the caller's transaction. The NULL is the
    migration marker, so a rerun moves nothing. This function never commits or opens another session.

    Positive legacy credits are added to the account. Zero legacy credits receive the configured initial amount from the
    supplied pool. NULL means already migrated; a missing account is created empty. Currency mismatches, invalid legacy
    values and refused bank operations leave credits unchanged so the caller can log and retry later.
    """
    from bbsengine6.bank import BankService
    from bbsengine6.bank.account import Account

    if conn is None:
        raise ValueError("migrate_legacy_credits needs conn= (the caller's session)")
    if not isinstance(moniker, str) or not moniker.strip():
        raise ValueError("migrate_legacy_credits needs a member moniker")
    if not isinstance(pool_account, str) or not pool_account.strip():
        raise ValueError("migrate_legacy_credits needs a pool account name")
    if isinstance(initial_amount, bool) or not isinstance(initial_amount, int) or initial_amount < 0:
        raise ValueError("initial_amount must be a non-negative integer")

    # Lock the source row. It prevents two concurrent authenticated sessions from both migrating the same legacy value.
    with database.cursor(conn) as cur:
        cur.execute(
            "select credits from engine.__member where moniker = %s for update",
            (moniker,),
        )
        member_row = cur.fetchone()
    if member_row is None:
        return {"success": False, "migrated": False, "message": f"no member named {moniker!r}"}

    legacy = member_row["credits"]
    if legacy is not None:
        if isinstance(legacy, bool):
            return {"success": False, "migrated": False, "message": "legacy credits must be a whole number"}
        try:
            amount = int(legacy)
        except (TypeError, ValueError, OverflowError):
            return {"success": False, "migrated": False, "message": "legacy credits must be a whole number"}
        if amount < 0 or legacy != amount:
            return {"success": False, "migrated": False,
                    "message": "legacy credits must be a non-negative whole number"}
    else:
        amount = 0

    account = Account(args).get(moniker, conn=conn)
    if account is not None and account.get("currency", Account.DEFAULT_CURRENCY) != Account.DEFAULT_CURRENCY:
        return {
            "success": False,
            "migrated": False,
            "message": f"member bank account {moniker!r} is not in {Account.DEFAULT_CURRENCY}",
        }
    if account is None:
        Account(args).ensure(moniker, currency=Account.DEFAULT_CURRENCY, balance=0, conn=conn)

    if legacy is None:
        return {"success": True, "migrated": False, "reason": "already_migrated", "account": moniker}

    service = BankService(args)
    if amount > 0:
        result = service.add_funds(
            moniker,
            amount,
            transaction_type="legacy_credits_migration",
            description="migrate legacy member credits",
            member_moniker=moniker,
            conn=conn,
        )
    elif initial_amount > 0:
        result = service.allocate(
            pool_account,
            moniker,
            initial_amount,
            "initial member bank credit",
            conn=conn,
        )
    else:
        # A configured zero starting amount is valid. Mark the legacy zero migrated without a zero-value ledger write.
        result = {"success": True}

    if result.get("success") is not True:
        return {
            "success": False,
            "migrated": False,
            "message": result.get("message", "bank operation refused"),
        }

    database.update(
        args,
        "engine.__member",
        None,
        {"credits": None},
        conn=conn,
        commit=False,
        where={"moniker": moniker, "credits": legacy},
        raise_on_error=True,
    )
    return {
        "success": True,
        "migrated": True,
        "legacy_credits": amount,
        "credited": amount if amount > 0 else initial_amount,
        "account": moniker,
    }
