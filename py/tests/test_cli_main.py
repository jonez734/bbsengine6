"""Tests for the installed ``bbsengine6 --install`` and ``--startup`` CLI."""

from __future__ import annotations

import argparse
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bbsengine6 import __main__ as cli
from bbsengine6.backend import objects


def _args(*argv: str) -> argparse.Namespace:
    return cli.buildargs().parse_args(list(argv))


def test_install_and_startup_flags_parse_database_options():
    install = _args("--install", "--databasename=zoid6test", "--databaseuser=postgres")
    startup = _args("--startup", "--databasename", "zoid6test")

    assert install.install is True
    assert install.startup is False
    assert install.databasename == "zoid6test"
    assert install.databaseuser == "postgres"
    assert startup.install is False
    assert startup.startup is True
    assert startup.databasename == "zoid6test"


@pytest.mark.parametrize("argv", [[], ["--install", "--startup"]])
def test_exactly_one_mode_is_required(argv):
    with pytest.raises(SystemExit):
        cli.buildargs().parse_args(argv)


@pytest.mark.parametrize(("result", "expected"), [(True, 0), (False, 1), (None, 1)])
def test_install_dispatches_to_the_superuser_gated_bootstrap(result, expected):
    args = _args("--install", "--databasename=zoid6test")
    with patch.object(cli.module, "run", return_value=result) as run:
        assert cli.run_install(args) == expected
    run.assert_called_once_with(args, "bbsengine6.startup", bootstrap=True)


def test_startup_check_returns_zero_only_when_manifest_is_installed():
    args = _args("--startup", "--databasename=zoid6test")
    manifest = SimpleNamespace(objects=[object(), object()])
    report = SimpleNamespace(status=objects.STATUS_INSTALLED, present=manifest.objects, missing=[])
    conn = object()

    with (
        patch.object(cli.database, "context_pool", return_value=nullcontext("pool")),
        patch.object(cli.database, "connect", return_value=nullcontext(conn)),
        patch.object(cli.objects, "check_objects", return_value=report) as check,
        patch.object(cli, "_load_object_manifest", return_value=manifest),
    ):
        assert cli.run_startup_check(args) == 0

    check.assert_called_once()
    assert check.call_args.kwargs == {"conn": conn}


def test_startup_check_reports_missing_objects_and_returns_nonzero():
    args = _args("--startup", "--databasename=zoid6test")
    manifest = SimpleNamespace(objects=[object()])
    missing = SimpleNamespace(label=lambda: "table engine.__member")
    report = SimpleNamespace(status=objects.STATUS_PARTIAL, present=[], missing=[missing])
    output = StringIO()

    with (
        patch.object(cli.database, "context_pool", return_value=nullcontext("pool")),
        patch.object(cli.database, "connect", return_value=nullcontext(object())),
        patch.object(cli.objects, "check_objects", return_value=report),
        patch.object(cli, "_load_object_manifest", return_value=manifest),
        redirect_stdout(output),
    ):
        assert cli.run_startup_check(args) == 1

    assert "partial (0/1)" in output.getvalue()
    assert "table engine.__member" in output.getvalue()


def test_startup_connection_failure_is_nonzero_and_does_not_expose_exception_text():
    args = _args("--startup", "--databasename=zoid6test")
    output = StringIO()

    with (
        patch.object(cli.database, "context_pool", side_effect=RuntimeError("password=secret")),
        redirect_stdout(output),
    ):
        assert cli.run_startup_check(args) == 1

    assert "RuntimeError" in output.getvalue()
    assert "secret" not in output.getvalue()


def test_main_routes_each_mode_to_the_correct_operation():
    with patch.object(cli, "run_install", return_value=7) as install:
        assert cli.main(["--install"]) == 7
    install.assert_called_once()

    with patch.object(cli, "run_startup_check", return_value=8) as startup:
        assert cli.main(["--startup"]) == 8
    startup.assert_called_once()


def test_console_subcommand_passes_every_remaining_argument_through_in_order():
    argv = [
        "console",
        "--databasename",
        "zoid6test",
        "--databaseuser",
        "alice",
        "channel",
        "--moniker",
        "alice",
        "list",
    ]
    with patch("bbsengine6.console.tui.cli", return_value=7) as console_cli:
        assert cli.main(argv) == 7

    console_cli.assert_called_once_with(argv[1:])


def test_pyproject_declares_standard_console_script():
    pyproject = Path(__file__).parents[1].joinpath("pyproject.toml").read_text(encoding="utf-8")

    assert '[project.scripts]\nbbsengine6 = "bbsengine6.__main__:main"' in pyproject
    assert "package-script" not in pyproject
