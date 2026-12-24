"""Standalone read-only BBS Engine startup check and explicit bootstrap CLI."""

from __future__ import annotations

import locale
import sys
import time
from collections.abc import Sequence

from bbsengine6 import bottombar, io, module
from . import lib


def buildargs():
    """Build the startup CLI parser.

    Runtime startup is read-only. ``--bootstrap`` is the explicit legacy
    installer mode; new installs should prefer ``bbsengine6 --install``.
    """
    parser = lib.buildargs()
    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="Run privileged database bootstrap stages (installer/owner only)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run read-only startup unless the operator explicitly opts into bootstrap."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = buildargs().parse_args(raw_argv)

    try:
        bottombar.init()
        locale.setlocale(locale.LC_ALL, "")
        time.tzset()
        result = module.run(
            args,
            "main",
            package="bbsengine6.startup",
            bootstrap=bool(args.bootstrap),
        )
        return 0 if result is True else 1
    except KeyboardInterrupt:
        io.echo("{/all}{bold}INTR{/bold}")
        return 130
    except EOFError:
        io.echo("{/all}{bold}EOF{/bold}")
        return 0
    except Exception as exc:
        io.echo_traceback(f"bbsengine6.startup: {exc}")
        return 1
    finally:
        io.echo(
            f"{{decsc}}{{curpos:{io.terminal.height()},0}}{{el}}{{reset}}{{decrc}}{{/all}}"
        )


if __name__ == "__main__":
    raise SystemExit(main())
