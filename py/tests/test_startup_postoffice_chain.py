"""Optional project startup hooks obey Bed's module enablement config."""

from __future__ import annotations

import importlib
from unittest.mock import MagicMock, patch

import pytest


def _args(dbname="zoid6_test_optional_startup"):
    args = MagicMock(name="args")
    args.databasename = dbname
    args.verbose = False
    args.debug = False
    args.pool = None
    args.conn = None
    args.bed_config = None
    return args


def _harness(runmodule_returns=True, runmodule_by_package=None):
    args = _args()
    calls = []
    runmodule_by_package = runmodule_by_package or {}

    def runmodule(args, submodule, **kwargs):
        calls.append((submodule, dict(kwargs)))
        package = kwargs.get("package")
        if package in runmodule_by_package:
            value = runmodule_by_package[package]
            if isinstance(value, Exception):
                raise value
            return value
        return runmodule_returns

    patches = [
        patch("bbsengine6.startup.lib.runmodule", side_effect=runmodule),
        patch("bbsengine6.database.getpool", return_value=MagicMock(name="pool")),
    ]
    conn = MagicMock(name="conn")
    connect_cm = MagicMock(name="connect_cm")
    connect_cm.__enter__ = MagicMock(return_value=conn)
    connect_cm.__exit__ = MagicMock(return_value=False)
    patches.append(patch("bbsengine6.database.connect", return_value=connect_cm))
    for item in patches:
        item.start()
    return args, calls, patches


def _run(args, bed_config=None):
    return importlib.import_module("bbsengine6.startup.main").main(
        args, conn=None, pool=None, bed_config=bed_config, bootstrap=True
    )


def _stop(patches):
    for item in reversed(patches):
        item.stop()


@pytest.mark.unit
def test_missing_or_disabled_postoffice_is_skipped():
    for bed_config in (
        None,
        {},
        {"postoffice": {"enabled": False, "required": False}},
    ):
        args, calls, patches = _harness()
        try:
            assert _run(args, bed_config) is True
            assert not [call for call in calls if call[1].get("package") == "postoffice"]
        finally:
            _stop(patches)


@pytest.mark.unit
def test_enabled_postoffice_runs_after_stage_one():
    args, calls, patches = _harness()
    try:
        assert _run(args, {"postoffice": {"enabled": True, "required": True}}) is True
    finally:
        _stop(patches)

    names = [name for name, _ in calls]
    postoffice_calls = [kw for name, kw in calls if kw.get("package") == "postoffice"]
    assert len(postoffice_calls) == 1
    assert names.index("startup") > names.index("stage_one")


@pytest.mark.unit
def test_optional_postoffice_failure_warns_but_does_not_abort():
    args, calls, patches = _harness(runmodule_by_package={"postoffice": False})
    try:
        assert _run(args, {"postoffice": {"enabled": True, "required": False}}) is True
    finally:
        _stop(patches)
    assert any(kwargs.get("package") == "postoffice" for _, kwargs in calls)


@pytest.mark.unit
def test_required_postoffice_failure_aborts_startup():
    args, calls, patches = _harness(runmodule_by_package={"postoffice": False})
    try:
        assert _run(args, {"postoffice": {"enabled": True, "required": True}}) is False
    finally:
        _stop(patches)
    assert any(kwargs.get("package") == "postoffice" for _, kwargs in calls)


@pytest.mark.unit
def test_required_but_disabled_postoffice_is_a_configuration_error():
    args, calls, patches = _harness()
    try:
        assert _run(args, {"postoffice": {"enabled": False, "required": True}}) is False
    finally:
        _stop(patches)
    assert not [call for call in calls if call[1].get("package") == "postoffice"]


@pytest.mark.unit
def test_enabled_optional_missing_module_is_tolerated():
    args, calls, patches = _harness(
        runmodule_by_package={"postoffice": ImportError("postoffice is not installed")}
    )
    try:
        assert _run(args, {"postoffice": {"enabled": True, "required": False}}) is True
    finally:
        _stop(patches)
    assert any(kwargs.get("package") == "postoffice" for _, kwargs in calls)
