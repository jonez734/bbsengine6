"""Package command for BBS Engine installation and service readiness checks.

``bbsengine6 --install`` runs the existing superuser-gated bootstrap. The
service-side ``bbsengine6 --startup`` command is deliberately read-only and
checks the shipped object manifest without requiring a superuser role.
"""

from __future__ import annotations

import argparse
import json
import sys
from importlib import resources
from typing import Sequence

from bbsengine6 import database, io, module
from bbsengine6.backend import objects


def buildargs() -> argparse.ArgumentParser:
    """Build the package command parser."""
    parser = argparse.ArgumentParser(
        prog="bbsengine6",
        description="Install BBS Engine database objects or check service readiness.",
        epilog="Use 'bbsengine6 console ...' to pass arguments to the interactive console CLI.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--install",
        action="store_true",
        help="Bootstrap the BBS Engine database (requires a superuser connection).",
    )
    mode.add_argument(
        "--startup",
        action="store_true",
        help="Check installed BBS Engine objects (read-only; service role is sufficient).",
    )
    parser.add_argument("--verbose", action="store_true", dest="verbose")
    parser.add_argument("--debug", action="store_true", dest="debug")
    database.buildargs(parser)
    return parser


def run_install(args: argparse.Namespace) -> int:
    """Run the existing staged bootstrap; its stage-zero gate requires sysop."""
    result = module.run(args, "bbsengine6.startup", bootstrap=True)
    if result is True:
        io.echo("bbsengine6 --install complete", level="ok")
        return 0
    io.echo("bbsengine6 --install failed", level="error")
    return 1


def _load_object_manifest():
    text = (
        resources.files("bbsengine6")
        .joinpath("sql/objects.json")
        .read_text(encoding="utf-8")
    )
    return objects.load_manifest(json.loads(text))


def run_startup_check(args: argparse.Namespace) -> int:
    """Read-only service check; return zero only when every manifest object exists."""
    try:
        manifest = _load_object_manifest()
        with database.context_pool(args, dbname=args.databasename) as pool:
            with database.connect(args, pool=pool) as conn:
                report = objects.check_objects(args, manifest, conn=conn)
    except Exception as exc:  # noqa: BLE001 - command boundary must return a status
        # Do not print a connection exception verbatim: driver exceptions can
        # contain connection details. The exception type gives operators a
        # useful starting point while keeping credentials out of the log.
        io.echo(
            "bbsengine6 --startup: readiness check could not complete "
            f"({type(exc).__name__})",
            level="error",
        )
        return 1

    if report.status == objects.STATUS_INSTALLED:
        io.echo(
            f"bbsengine6 --startup: installed ({len(report.present)}/{len(manifest.objects)})",
            level="ok",
        )
        return 0

    io.echo(
        f"bbsengine6 --startup: {report.status} "
        f"({len(report.present)}/{len(manifest.objects)})",
        level="error",
    )
    for missing in report.missing:
        io.echo(f"  missing: {missing.label()}", level="error")
    return 1


def run_console(argv: Sequence[str]) -> int:
    """Run the existing console CLI with its arguments passed through unchanged."""
    from bbsengine6.console.tui import cli as console_cli

    return console_cli(list(argv))


def main(argv: Sequence[str] | None = None) -> int:
    """Command entry point used by both the installed script and ``python -m``."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "console":
        return run_console(raw_argv[1:])

    args = buildargs().parse_args(raw_argv)
    if args.install:
        return run_install(args)
    return run_startup_check(args)


if __name__ == "__main__":
    raise SystemExit(main())
