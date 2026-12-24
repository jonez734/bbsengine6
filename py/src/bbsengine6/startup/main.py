import json
import os
import psycopg

from bbsengine6 import io, database, util
from bbsengine6.backend.lib import issysop

from . import lib
from .message_subscription import subscribe_to_bed_sync


# Database name used by stage_zero for the maintenance pool. Every
# PostgreSQL cluster ships with this database, so it is always reachable
# whenever the server is up and the caller has SUPERUSER / CONNECT on it.
_ADMIN_DATABASE = "postgres"


def init(args, **kwargs) -> bool:
    return True


def _maybe_subscribe_to_bed(args, **kwargs) -> bool:
    """Subscribe the current session to bed's server-push messages.

    Reads the current moniker from bbsengine6.member._threadlocal
    (set elsewhere by the auth flow) and, if present, attempts a
    `message_subscribe` against the local bed daemon. Failure is
    non-fatal: getch.py/bottombar.py will fall back to direct DB
    reads on a cold local cache.
    """
    try:
        from bbsengine6.member import _threadlocal

        moniker = getattr(_threadlocal, "moniker", None)
        if not moniker:
            return False
    except Exception:
        io.echo_traceback("bbsengine6.startup.main._maybe_subscribe_to_bed.moniker:")
        return False

    try:
        ok = subscribe_to_bed_sync(args, moniker)
        if ok:
            io.echo(
                f"bbsengine6 startup: subscribed to bed message pushes for {moniker!r}",
                level="info",
            )
        else:
            io.echo(
                "bbsengine6 startup: bed unreachable; using DB-polling "
                "fallback for messages",
                level="debug",
            )
        return ok
    except Exception:
        io.echo_traceback("bbsengine6.startup.main._maybe_subscribe_to_bed:")
        return False


def access(args, op, **kwargs) -> bool:
    # Normal startup is read-only and available to the service role. Only
    # explicit bootstrap/install callers may reach stage_zero/stage_one;
    # their stage-level access checks enforce the required owner privileges.
    if not kwargs.get("bootstrap"):
        return True
    if "conn" not in kwargs and "pool" not in kwargs:
        # The bootstrap main opens the postgres maintenance pool itself;
        # stage_zero performs the privileged check once that pool exists.
        return True
    return issysop(args, **kwargs)


def buildargs(args, **kwargs):
    return lib.buildargs(args, **kwargs)


def _select_stage_one_pool(
    args,
    caller_pool,
    target_pool_factory,
):
    """Choose the pool to use for stage_one.

    The pre-flight always builds an admin pool against 'postgres' and runs
    stage_zero (which creates the target database if missing). For
    stage_one we need a pool that points at the now-present target
    database.

    Selection rules:

    1. If the caller supplied ``pool=`` via kwargs, sanity-check it:
       try ``pool.getconn()`` to acquire a connection; if it succeeds
       and the connection's ``info.dbname`` matches ``args.databasename``
       the caller's pool is good - return the conn to it and reuse the
       pool for stage_one. If ``info.dbname`` does not match (the
       caller's pool points at e.g. the old 'postgres' admin database
       that no longer exists, or a different application database)
       or if ``getconn()`` raises ``OperationalError`` /
       ``psycopg_pool.PoolTimeout``, fall through and build a fresh
       target pool.

    2. Otherwise, build a fresh target pool via ``target_pool_factory``
       and use that.

    Args:
        args: Application args.
        caller_pool: Pool supplied by the caller via kwargs, or None.
        target_pool_factory: Zero-arg callable that returns a fresh
            pool against ``args.databasename``. Must raise
            ``psycopg.OperationalError`` (or a subclass) if the target
            database is unreachable.

    Returns:
        The pool to use for stage_one.

    Raises:
        psycopg.OperationalError: If the target database cannot be
            reached even after the pre-flight bootstrap. Caller should
            catch this and surface a clear error.
    """
    if caller_pool is not None:
        try:
            check_conn = caller_pool.getconn()
        except (psycopg.OperationalError, OSError) as e:
            io.echo(
                f"bbsengine6.startup.117: caller pool getconn() failed "
                f"({e}); falling back to fresh target pool",
                level="debug",
            )
        else:
            try:
                pool_dbname = getattr(getattr(check_conn, "info", None), "dbname", None)
            except Exception:
                pool_dbname = None
            try:
                caller_pool.putconn(check_conn)
            except Exception:
                io.echo_traceback(
                    "bbsengine6.startup.main._select_stage_one_pool.putconn:"
                )
            if pool_dbname == args.databasename:
                io.echo(
                    f"bbsengine6.startup.118: reusing caller-supplied pool "
                    f"(dbname={pool_dbname!r})",
                    level="debug",
                )
                return caller_pool
            io.echo(
                f"bbsengine6.startup.117: caller-supplied pool points at "
                f"{pool_dbname!r}, expected {args.databasename!r}; "
                f"using fresh target pool",
                level="debug",
            )

    return target_pool_factory()


# Bed-owned project modules that may expose a database/startup hook. Keep this
# explicit: Bed's ``message_service`` and ``channel`` config sections are
# runtime services and are already loaded by bed.main, not BBS project startups.
_OPTIONAL_PROJECT_STARTUPS = {
    "postoffice": "postoffice",
}


def _run_enabled_project_startups(args, bed_config, pool=None, conn=None) -> bool:
    """Run only project startup hooks explicitly enabled by Bed config.

    Missing config sections and ``enabled: false`` mean opt-out. An enabled
    optional module may fail without aborting Bed install; ``required: true``
    turns a disabled section or startup failure into a hard failure.
    """
    if bed_config is None:
        bed_config = {}
    if not isinstance(bed_config, dict):
        io.echo("bbsengine6 startup: bed_config must be an object", level="error")
        return False

    for config_key, package in _OPTIONAL_PROJECT_STARTUPS.items():
        section = bed_config.get(config_key)
        if section is None:
            continue
        if not isinstance(section, dict):
            io.echo(
                f"bbsengine6 startup: {config_key} config must be an object",
                level="error",
            )
            return False
        enabled = section.get("enabled", False)
        required = section.get("required", False)
        if not isinstance(enabled, bool) or not isinstance(required, bool):
            io.echo(
                f"bbsengine6 startup: {config_key}.enabled and .required must be booleans",
                level="error",
            )
            return False
        if not enabled:
            if required:
                io.echo(
                    f"bbsengine6 startup: {config_key} is required but disabled",
                    level="error",
                )
                return False
            io.echo(
                f"bbsengine6 startup: {config_key} disabled; skipping",
                level="debug",
            )
            continue

        try:
            result = lib.runmodule(
                args, "startup", package=package, pool=pool, conn=conn
            )
        except Exception as exc:
            if required:
                io.echo_traceback(f"bbsengine6.startup.main.{package}_chain:")
                return False
            io.echo(
                f"bbsengine6 startup: optional {config_key} startup failed: {exc}",
                level="warning",
            )
            continue
        if result is False:
            if required:
                io.echo(
                    f"bbsengine6 startup: required {config_key} startup failed",
                    level="error",
                )
                return False
            io.echo(
                f"bbsengine6 startup: optional {config_key} startup failed; continuing",
                level="warning",
            )
    return True


def _report_objects_status(args, pool) -> None:
    """Report bbsengine6's object status from its shipped manifest. Read-only.

    Informational after the explicit bootstrap: a partial or not-installed
    status is printed, not fatal. The default runtime path uses
    :func:`verify_installed_objects` and refuses when objects are missing.
    """
    from importlib import resources

    from bbsengine6.backend import objects

    try:
        text = resources.files("bbsengine6").joinpath("sql/objects.json").read_text(encoding="utf-8")
        manifest = objects.load_manifest(json.loads(text))
        with database.connect(args, pool=pool) as conn:
            report = objects.check_objects(args, manifest, conn=conn)
    except Exception as exc:  # noqa: BLE001 - reporting must never stop startup
        io.echo(f"bbsengine6 object status unavailable: {exc}", level="error")
        return
    level = "ok" if report.status == objects.STATUS_INSTALLED else "error"
    io.echo(f"bbsengine6 objects: {report.status} ({len(report.present)}/{len(manifest.objects)})", level=level)
    for obj in report.missing:
        io.echo(f"  missing: {obj.label()}", level="error")


def _bootstrap_main(args, **kwargs) -> bool:
    def _runstage(args, name, **kwargs):
        pkg = lib.BACKEND_STAGES.get(name)
        if pkg is not None:
            kwargs.setdefault("package", pkg)
        # Dispatch via lib.runmodule (NOT lib.runstage / module.run
        # directly) so that tests patching ``bbsengine6.startup.lib.runmodule``
        # continue to intercept stage calls. Treat only literal True
        # as success; the previous ``is not False`` check silently
        # treated None as success, swallowing SystemExit / parse errors.
        result = lib.runmodule(args, name, **kwargs)
        return result is True

    # Drop conn/pool from kwargs so we don't double-pass them to
    # _runstage; the pool-selection logic below picks the right pool
    # for stage_one explicitly.
    caller_conn = kwargs.pop("conn", None)
    caller_pool = kwargs.pop("pool", None)
    bed_config = kwargs.pop("bed_config", None)
    if bed_config is None:
        candidate = getattr(args, "bed_config", None)
        bed_config = candidate if isinstance(candidate, dict) else None
    stage_kwargs = {k: v for k, v in kwargs.items() if k not in ("conn", "pool")}

    io.echo(f"bbsengine6.startup.120: trace", level="debug")
    # Do NOT log the connection repr here; psycopg.Connection.__repr__
    # includes the DSN, which carries the password. Log only the
    # connection's identity.
    io.echo(
        f"bbsengine6.startup.125: caller conn id="
        f"{id(caller_conn) if caller_conn is not None else None}",
        level="debug",
    )
    io.echo(
        f"bbsengine6.startup.126: caller pool id="
        f"{id(caller_pool) if caller_pool is not None else None}",
        level="debug",
    )

    util.heading("bbsengine6 startup")

    # --- Pre-flight: admin pool against 'postgres' ---
    #
    # Always run this. The 'postgres' database is present in every
    # PostgreSQL cluster; building a pool against it gives us a working
    # connection that stage_zero can use to create args.databasename
    # if it does not yet exist. This is what makes bbsengine6.startup
    # self-heal on a fresh host where `python -m zoid6.main` (or any
    # other entry point) has never been bootstrapped before.
    io.echo(
        f"bbsengine6.startup.115: pre-flight: building admin pool "
        f"against {_ADMIN_DATABASE!r} to bootstrap target db "
        f"{args.databasename!r} (args id={id(args)}, "
        f"BBSENGINE6_DBNAME={os.environ.get('BBSENGINE6_DBNAME')!r})",
        level="debug",
    )
    try:
        admin_pool = database.getpool(args, dbname=_ADMIN_DATABASE)
    except (ConnectionError, TimeoutError, OSError, psycopg.OperationalError) as e:
        # The admin pool is unavailable. This is the legitimate
        # "caller cannot connect to PostgreSQL at all" case; we
        # cannot bootstrap. Surface the legacy 'pool is None' error
        # so existing tooling (bed.startup.ensure_startup, casino,
        # etc.) keeps recognizing it.
        io.echo(
            f"bbsengine6.startup.100: pool is None ({e})",
            level="error",
        )
        return False

    # --- stage_zero: bootstrap (create DB, roles, schema) ---
    #
    # Forward the pre-flight admin_pool so stage_zero.access() can call
    # lib.issysop(pool=...) and verify the connecting role is a sysop
    # or superuser before stage_zero.main() runs DDL. Without this
    # kwarg, stage_zero.access() falls into the "no conn or pool"
    # branch of lib.issysop() and the whole startup aborts with
    # "check of modulename='stage_zero' failed".
    #
    # stage_zero.main() rebuilds the same pool from the
    # bbsengine6.database pool cache (database.getpool(args,
    # dbname="postgres") returns the cached admin_pool), so no extra
    # pool is opened.
    if _runstage(args, "stage_zero", pool=admin_pool, **stage_kwargs) is not True:
        io.echo(
            "bbsengine6 startup failed at stage_zero",
            level="error",
        )
        return False

    # --- stage_one: schema / data load against the target DB ---
    #
    # After stage_zero the target DB exists (or already existed).
    # Pick the right pool for stage_one:
    #   - caller_pool sanity-checked -> reuse it
    #   - else build a fresh target pool
    try:
        target_pool = _select_stage_one_pool(
            args,
            caller_pool,
            lambda: database.getpool(args, dbname=args.databasename),
        )
    except (ConnectionError, TimeoutError, OSError, psycopg.OperationalError) as e:
        io.echo(
            f"bbsengine6.startup.107: cannot build target pool ({e})",
            level="error",
        )
        return False

    try:
        with database.connect(args, pool=target_pool) as conn:
            if _runstage(args, "stage_one", conn=conn, **stage_kwargs) is not True:
                io.echo(
                    "bbsengine6 startup failed at stage_one",
                    level="error",
                )
                conn.rollback()
                return False
            conn.commit()
    except Exception:
        # database.connect or stage_one raised something we didn't
        # catch above (e.g. an unexpected SQL error inside stage_one
        # after the runmodule returned True). Surface it; the rollback
        # is implicit because the with-block exits.
        io.echo_traceback("bbsengine6.startup.main: stage_one raised:")
        return False

    io.echo("bbsengine6 startup complete", level="ok")
    _report_objects_status(args, target_pool)

    # Optional project startup hooks are controlled by Bed's loaded config.
    # With no Bed config (e.g. a direct bbsengine6 startup), optional modules
    # default to disabled.
    if not _run_enabled_project_startups(args, bed_config, target_pool):
        return False

    _maybe_subscribe_to_bed(args)
    return True


def _load_object_manifest():
    """Load the installed-object contract used by read-only startup checks."""
    from importlib import resources

    from bbsengine6.backend import objects

    text = resources.files("bbsengine6").joinpath("sql/objects.json").read_text(
        encoding="utf-8"
    )
    return objects.load_manifest(json.loads(text))


def verify_installed_objects(args, *, conn=None, pool=None):
    """Return the engine manifest report without running DDL or migrations."""
    from bbsengine6.backend import objects

    manifest = _load_object_manifest()
    if conn is not None:
        return objects.check_objects(args, manifest, conn=conn)
    if pool is not None:
        return objects.check_objects(args, manifest, pool=pool)
    raise ValueError("verify_installed_objects needs conn= or pool=")


def _read_only_main(args, **kwargs) -> bool:
    """Check readiness and run runtime hooks without privileged bootstrap."""
    caller_conn = kwargs.pop("conn", None)
    caller_pool = kwargs.pop("pool", None)
    bed_config = kwargs.pop("bed_config", None)
    if bed_config is None:
        candidate = getattr(args, "bed_config", None)
        bed_config = candidate if isinstance(candidate, dict) else None

    def _check_and_start(pool=None, conn=None) -> bool:
        try:
            report = verify_installed_objects(args, conn=conn, pool=pool)
        except Exception as exc:  # noqa: BLE001 - module boundary must fail closed
            io.echo(
                "bbsengine6 startup: readiness check failed "
                f"({type(exc).__name__})",
                level="error",
            )
            return False

        if report.status != "installed":
            io.echo(
                f"bbsengine6 startup: {report.status} "
                f"({len(report.present)}/{len(report.present) + len(report.missing)})",
                level="error",
            )
            for missing in report.missing:
                io.echo(f"  missing: {missing.label()}", level="error")
            io.echo(
                "Run 'bbsengine6 --install' as the database owner to bootstrap "
                "or update engine objects.",
                level="error",
            )
            return False

        total = len(report.present) + len(report.missing)
        io.echo(
            f"bbsengine6 startup: ready ({len(report.present)}/{total})",
            level="ok",
        )
        if not _run_enabled_project_startups(
            args, bed_config, pool=pool, conn=conn
        ):
            return False
        _maybe_subscribe_to_bed(args)
        return True

    try:
        if caller_conn is not None:
            return _check_and_start(pool=caller_pool, conn=caller_conn)
        if caller_pool is not None:
            return _check_and_start(pool=caller_pool)
        with database.context_pool(args, dbname=args.databasename) as pool:
            return _check_and_start(pool=pool)
    except Exception as exc:  # noqa: BLE001 - do not leak DSN details
        io.echo(
            "bbsengine6 startup: database connection failed "
            f"({type(exc).__name__})",
            level="error",
        )
        return False


def main(args, **kwargs) -> bool:
    """Read-only runtime startup; bootstrap only when explicitly requested."""
    bootstrap = bool(kwargs.pop("bootstrap", False))
    if bootstrap:
        return _bootstrap_main(args, **kwargs)
    return _read_only_main(args, **kwargs)
