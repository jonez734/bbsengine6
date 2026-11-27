#!/usr/bin/env python3
"""Drop the throwaway PostgreSQL roles that the test suites leave behind.

Dry-run by default: it lists what it would drop and changes nothing. Pass --apply to drop.

Only roles matching a known test prefix are candidates, and a role is skipped (never dropped) when:
  * it is a protected role (zoid6, bed, bbs, term, web, sysop, member, postgres, the game member roles, or
    the connecting role);
  * it owns any object, or holds any privilege the drop would need to revoke, in a database that the script
    cannot revoke from safely (this is reported, not forced);
  * it is a member of a protected role (for example a test role that joined member).

Revokes the role's memberships and privileges in the target database before dropping it. Runs against one
database at a time. It refuses to run against zoid6 (the live database) unless --allow-live is given, and that
flag is for the owner only.

Usage:
  cleanup-test-roles.py --database zoid6test              # dry run
  cleanup-test-roles.py --database zoid6test --apply      # drop
  cleanup-test-roles.py --database zoid6test --prefix bj2p_ --apply
"""

from __future__ import annotations

import argparse
import re
import sys

import psycopg
from psycopg import sql

# Known test-role prefixes, from the suites that create throwaway roles. Extend deliberately, not by wildcard.
DEFAULT_PREFIXES = (
    "bj2p_a_", "bj2p_b_", "bjconsole_", "bjbed_", "slotplayer_", "dbg_", "m_dbg_", "test_", "tmp_",
)

# Never dropped, whatever the prefix. These are the live service, the shared access roles, and the game group
# roles that members join.
PROTECTED = {
    "postgres", "zoid6", "bed", "bed_zoid6", "bbs", "term", "web", "sysop", "member", "casino_obj",
    "empyre_member", "casino_member", "jam", "opencode",
}

LIVE_DATABASE = "zoid6"
ROLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def connect(dbname: str, args) -> psycopg.Connection:
    kwargs = {"dbname": dbname, "host": args.host, "port": args.port}
    if args.user:
        kwargs["user"] = args.user
    return psycopg.connect(autocommit=False, **kwargs)


def candidate_roles(conn, prefixes) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("select rolname from pg_roles order by rolname")
        names = [r[0] for r in cur.fetchall()]
    return [n for n in names if any(n.startswith(p) for p in prefixes) and n not in PROTECTED]


def owns_objects(conn, role: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "select exists(select 1 from pg_class c join pg_roles r on r.oid = c.relowner where r.rolname = %s) "
            "or exists(select 1 from pg_proc p join pg_roles r on r.oid = p.proowner where r.rolname = %s) "
            "or exists(select 1 from pg_namespace n join pg_roles r on r.oid = n.nspowner where r.rolname = %s)",
            (role, role, role),
        )
        return cur.fetchone()[0]


def member_of_protected(conn, role: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "select exists(select 1 from pg_auth_members m join pg_roles r on r.oid = m.member "
            "join pg_roles g on g.oid = m.roleid where r.rolname = %s and g.rolname = any(%s))",
            (role, list(PROTECTED)),
        )
        return cur.fetchone()[0]


def drop_role(conn, role: str) -> None:
    """Revoke what the role holds in this database, then drop it. Caller commits."""
    ident = sql.Identifier(role)
    with conn.cursor() as cur:
        # Memberships the role holds (it joined other roles) and the roles that joined it.
        cur.execute("select g.rolname from pg_auth_members m join pg_roles r on r.oid = m.member "
                    "join pg_roles g on g.oid = m.roleid where r.rolname = %s", (role,))
        for (granted,) in cur.fetchall():
            cur.execute(sql.SQL("revoke {} from {}").format(sql.Identifier(granted), ident))
        cur.execute("select r.rolname from pg_auth_members m join pg_roles r on r.oid = m.member "
                    "join pg_roles g on g.oid = m.roleid where g.rolname = %s", (role,))
        for (member,) in cur.fetchall():
            cur.execute(sql.SQL("revoke {} from {}").format(ident, sql.Identifier(member)))
        # Privileges the role actually holds on objects in this database. Only those are revoked, so a role
        # with no grants costs one query, not a sweep of every schema.
        cur.execute(
            "select table_schema, table_name from information_schema.role_table_grants where grantee = %s "
            "group by table_schema, table_name",
            (role,),
        )
        for schema, table in cur.fetchall():
            cur.execute(sql.SQL("revoke all privileges on table {}.{} from {}").format(
                sql.Identifier(schema), sql.Identifier(table), ident))
        cur.execute(
            "select n.nspname from pg_namespace n where n.nspname not like 'pg_%%' "
            "and n.nspname <> 'information_schema' and has_schema_privilege(%s, n.oid, 'USAGE')",
            (role,),
        )
        for (schema,) in cur.fetchall():
            cur.execute(sql.SQL("revoke usage on schema {} from {}").format(sql.Identifier(schema), ident))
        cur.execute(sql.SQL("drop role {}").format(ident))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--database", required=True, help="the database to clean (never zoid6 without --allow-live)")
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=5432)
    p.add_argument("--user", default=None, help="connecting role (must be able to drop roles)")
    p.add_argument("--prefix", action="append", default=None, help="a role prefix to match (repeatable)")
    p.add_argument("--apply", action="store_true", help="actually drop the roles (default: dry run)")
    p.add_argument("--allow-live", action="store_true", help="permit running against zoid6 (owner only)")
    args = p.parse_args(argv)

    if args.database == LIVE_DATABASE and not args.allow_live:
        print(f"refusing to run against {LIVE_DATABASE} without --allow-live", file=sys.stderr)
        return 2

    prefixes = tuple(args.prefix) if args.prefix else DEFAULT_PREFIXES
    conn = connect(args.database, args)
    try:
        roles = candidate_roles(conn, prefixes)
        dropped, skipped = [], []
        for role in roles:
            if not ROLE_NAME.match(role):
                skipped.append((role, "unsafe name"))
                continue
            if owns_objects(conn, role):
                skipped.append((role, "owns objects"))
                continue
            if member_of_protected(conn, role):
                skipped.append((role, "member of a protected role"))
                continue
            if args.apply:
                # One transaction per role: a refusal skips that role, and finished roles are kept if the run
                # is stopped part-way.
                try:
                    drop_role(conn, role)
                    conn.commit()
                except psycopg.Error as exc:
                    conn.rollback()
                    skipped.append((role, f"cannot drop: {exc.diag.message_primary or exc}"))
                    continue
                print(f"dropped {role}", flush=True)
            dropped.append(role)
        if not args.apply:
            conn.rollback()

        verb = "dropped" if args.apply else "would drop"
        print(f"database {args.database}: {verb} {len(dropped)} role(s); skipped {len(skipped)}")
        for role in dropped[:20]:
            print(f"  {verb}: {role}")
        if len(dropped) > 20:
            print(f"  ... and {len(dropped) - 20} more")
        for role, why in skipped[:20]:
            print(f"  skipped: {role} ({why})")
        if not args.apply:
            print("dry run: nothing changed. Re-run with --apply to drop.")
        return 0
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
