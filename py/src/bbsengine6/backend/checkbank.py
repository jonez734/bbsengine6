from bbsengine6 import io, database

from bbsengine6.backend import lib


TARGET_ROLE = "zoid6"

#: Bank and shop objects checkbank creates, in dependency order. Each view follows its table. The shop view comes last:
#: it reads shop.__shop, and bank.transaction (with the ledger's shopmoniker) must exist first.
#: test_drop_views_for_recreate reads this list, so the drop file and the recreate list cannot drift.
BANK_CLASSES = (
    ("bank.__account", "bank_account.sql"),
    ("bank.account", "bank_account_view.sql"),
    ("bank.__transaction", "bank_transaction.sql"),
    ("bank.transaction", "bank_transaction_view.sql"),
    ("bank.__transfer", "bank_transfer.sql"),
    ("bank.transfer", "bank_transfer_view.sql"),
    ("shop.__shop", "shop_shop.sql"),
    ("shop.shop", "shop_shop_view.sql"),
    ("shop.__shop_item", "shop_item.sql"),
    ("shop.shop_item", "shop_item_view.sql"),
    ("shop.__shop_storage", "shop_storage.sql"),
    ("shop.shop_storage", "shop_storage_view.sql"),
)

#: The plain-view entries checkbank recreates from a file (no double-underscore table names).
RECREATED_VIEWS = tuple((cls, sql) for cls, sql in BANK_CLASSES if "__" not in cls)


def init(args, **kwargs) -> bool:
    return True


def access(args, op, **kwargs) -> bool:
    return lib.issysop(args, **kwargs)


def buildargs(args, **kwargs):
    return lib.buildargs(args, **kwargs)


def _ensure_zoid6_owner(args, conn):
    """Reassign the ``bank`` schema to ``zoid6`` if it currently has a
    different owner (typically the bootstrap principal).

    Mirrors the engine schema block in ``checkengine`` and the casino
    schema block in ``casino.startup.checkcasino``. The bank schema is
    BBS-owned and should have ``zoid6`` as its canonical owner so the
    SECURITY DEFINER helpers in ``public`` (also owned by ``zoid6``)
    can ``GRANT`` on it under NOSUPERUSER if a future feature routes
    bank grants through ``manage_schema_priv`` instead of issuing
    them directly from the bootstrap superuser.

    Idempotent. ``TARGET_ROLE`` is a module constant.
    """
    io.echo(
        f"{{var:labelcolor}}  bank schema ownership → "
        f"{{var:valuecolor}}{TARGET_ROLE}{{var:labelcolor}}: ",
        end="",
    )
    try:
        with database.cursor(conn=conn) as cur:
            cur.execute(
                "SELECT pg_catalog.pg_get_userbyid(nspowner) AS owner "
                "FROM pg_namespace WHERE nspname = 'bank'"
            )
            row = cur.fetchone()
            if row is None:
                io.echo("skip (bank schema not present)")
                return
            current_owner = row["owner"] if isinstance(row, dict) else row[0]
            if current_owner == TARGET_ROLE:
                io.echo(f"{{level.ok}}already {TARGET_ROLE} {{/all}}")
                return
            cur.execute(
                f"ALTER SCHEMA bank OWNER TO {TARGET_ROLE}"
            )
        io.echo(
            f"{{level.ok}}reassigned{{/all}} "
            f"(was '{current_owner}', now '{TARGET_ROLE}')"
        )
    except Exception as e:
        io.echo(
            f"{{var:level.error}}fail {{/all}}", level="error"
        )
        io.echo(f"  {e}", level="error")
        raise



def _upgrade_shop_datecreated(args, conn) -> bool:
    """Add shop.__shop.datecreated to a table created before the column existed. Installs skip a class that already exists,
    so a new column never reaches a live table without this step. Idempotent: nothing runs when the column is present."""
    with conn.cursor() as cur:
        cur.execute(
            "select column_name from information_schema.columns "
            "where table_schema = 'shop' and table_name = '__shop' and column_name = 'datecreated'"
        )
        present = cur.fetchone() is not None
    if present:
        return True
    return database.importsql(args, "migrate_shop_datecreated.sql", conn=conn) is not False

def main(args, **kwargs):
    conn = kwargs.get("conn", None)
    pool = kwargs.get("pool", None)

    failcount = 0
    io.echo("schema bank: ", end="")
    if database.schemaexists(args, "bank", conn=conn, pool=pool) is False:
        io.echo("import ", end="")
        if database.importsql(args, "bank_schema.sql", conn=conn, pool=pool) is False:
            failcount += 1
            lib.fail()
        else:
            lib.ok()
    else:
        lib.ok()

    if failcount == 0:
        _ensure_zoid6_owner(args, conn)

    if _upgrade_shop_datecreated(args, conn) is False:
        lib.hr(1)
        return False

    lib.hr(failcount)
    if failcount > 0:
        return False

    failcount = 0
    for cls, sql in BANK_CLASSES:
        io.echo(
            f"{{var:labelcolor}}class {{var:valuecolor}}{cls}{{var:labelcolor}}: ",
            end="",
        )
        if database.classexists(args, cls, conn=conn) is False:
            io.echo("import ", end="")
            if (
                database.importsql(args, sql, conn=conn, pool=pool)
                is False
            ):
                failcount += 1
                break
            else:
                lib.ok()
        else:
            lib.ok()

    lib.hr(failcount)
    if failcount > 0:
        return False

    # The ledger's shop column and its check (bank_transaction_shop.sql). It needs bank.__transaction, so it runs after the
    # classes. Idempotent: a fresh bank gets the column, and a bank that has it is left alone.
    io.echo("{var:labelcolor}ledger shop column: ", end="")
    if database.importsql(args, "bank_transaction_shop.sql", conn=conn, pool=pool) is False:
        lib.fail()
        return False
    lib.ok()

    # Bank read functions (bank_read_functions.sql): members see only their own rows.
    # Installed here, not in checkfunctions, because they reference bank.* objects
    # that exist only after the classes above are created.
    io.echo("{var:labelcolor}function {var:valuecolor}bank.get_balance, bank.get_transactions: ", end="")
    if database.importsql(args, "bank_read_functions.sql", conn=conn, pool=pool) is False:
        lib.fail()
        return False
    lib.ok()

    return True if failcount == 0 else False
