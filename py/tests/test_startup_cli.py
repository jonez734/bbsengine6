"""The standalone startup CLI is read-only unless bootstrap is explicit."""

from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import patch

import pytest

from bbsengine6.startup import __main__ as startup_cli


def _terminal_patches():
    return (
        patch.object(startup_cli.bottombar, "init"),
        patch.object(startup_cli.locale, "setlocale"),
        patch.object(startup_cli.time, "tzset"),
        patch.object(startup_cli.io, "echo"),
        patch.object(startup_cli.io.terminal, "height", return_value=24),
    )


def test_standalone_startup_defaults_to_read_only():
    with ExitStack() as stack:
        run = stack.enter_context(
            patch.object(startup_cli.module, "run", return_value=True)
        )
        for context in _terminal_patches():
            stack.enter_context(context)
        assert startup_cli.main(["--databasename", "zoid6"]) == 0

    args = run.call_args.args[0]
    assert args.databasename == "zoid6"
    assert run.call_args.args[1:] == ("main",)
    assert run.call_args.kwargs == {
        "package": "bbsengine6.startup",
        "bootstrap": False,
    }


def test_standalone_startup_bootstrap_requires_explicit_flag():
    with ExitStack() as stack:
        run = stack.enter_context(
            patch.object(startup_cli.module, "run", return_value=True)
        )
        for context in _terminal_patches():
            stack.enter_context(context)
        assert startup_cli.main(["--databasename", "zoid6", "--bootstrap"]) == 0

    assert run.call_args.kwargs["bootstrap"] is True


def test_help_exits_before_dispatching_or_opening_a_database():
    with patch.object(startup_cli.module, "run") as run:
        with pytest.raises(SystemExit) as exc:
            startup_cli.main(["--help"])

    assert exc.value.code == 0
    run.assert_not_called()
