"""The reusable approval predicate is installed as a least-privilege engine API."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from unittest.mock import MagicMock, patch

from bbsengine6.backend import checkfunctions, objects

SQL_DIR = Path(__file__).resolve().parents[1] / "src" / "bbsengine6" / "sql"


def test_member_is_approved_sql_is_a_safe_definer_function():
    packaged_sql = resources.files("bbsengine6").joinpath(
        "sql/member_is_approved.sql"
    )
    assert packaged_sql.is_file()
    sql = (SQL_DIR / "member_is_approved.sql").read_text(encoding="utf-8").lower()
    assert "create or replace function engine.member_is_approved(membermoniker text)" in sql
    assert "security definer" in sql
    assert "set search_path = pg_catalog" in sql
    assert "select engine.checkmemberflag('approved', $1)" in sql
    assert "alter function engine.member_is_approved(text) owner to zoid6" in sql
    assert "grant select (moniker) on engine.member to zoid6" in sql
    assert "grant execute on function engine.checkmemberflag(text, text) to zoid6" in sql
    assert "revoke all on function engine.member_is_approved(text) from public" in sql
    assert "grant execute on function engine.member_is_approved(text)" in sql


def test_member_is_approved_is_in_stage_one_function_install():
    conn = MagicMock()
    imported: list[str] = []
    cursor = MagicMock()
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    def function_exists(_args, name, **_kwargs):
        return name != "engine.member_is_approved"

    with patch.object(checkfunctions.lib, "_ensure_autocommit_off"), patch.object(
        checkfunctions.database, "functionexists", side_effect=function_exists
    ), patch.object(
        checkfunctions.database,
        "importsql",
        side_effect=lambda _args, sql, **_kw: imported.append(sql) or True,
    ), patch.object(
        checkfunctions.database, "cursor", return_value=cursor_context
    ), patch.object(
        checkfunctions.lib, "retry_on_transient", side_effect=lambda call: call()
    ), patch("bbsengine6.backend.checkfunctions.io.echo"):
        assert checkfunctions.main(MagicMock(), conn=conn, stage=1) is True

    assert imported == ["member_is_approved.sql"]
    assert any(
        call.args[0] == "GRANT SELECT (moniker) ON engine.member TO zoid6"
        for call in cursor.execute.call_args_list
    )
    conn.commit.assert_called_once()


def test_memberview_grants_definer_owner_only_moniker():
    sql = (SQL_DIR / "memberview.sql").read_text(encoding="utf-8").lower()
    assert "grant select (moniker) on engine.member to zoid6" in sql


def test_stage_one_regrants_view_moniker_to_definer_owner_when_function_exists():
    conn = MagicMock()
    cursor = MagicMock()
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    with patch.object(checkfunctions.lib, "_ensure_autocommit_off"), patch.object(
        checkfunctions.database, "functionexists", return_value=True
    ), patch.object(
        checkfunctions.database, "importsql"
    ) as importsql, patch.object(
        checkfunctions.database, "cursor", return_value=cursor_context
    ), patch("bbsengine6.backend.checkfunctions.io.echo"):
        assert checkfunctions.main(MagicMock(), conn=conn, stage=1) is True

    importsql.assert_not_called()
    cursor.execute.assert_called_once_with(
        "GRANT SELECT (moniker) ON engine.member TO zoid6"
    )
    conn.commit.assert_called_once()


def test_member_is_approved_is_in_the_object_manifest():
    manifest_path = SQL_DIR / "objects.json"
    manifest = objects.load_manifest(
        json.loads(manifest_path.read_text(encoding="utf-8"))
    )
    assert any(
        obj.kind == "function"
        and obj.name == "engine.member_is_approved"
        and obj.args == "text"
        for obj in manifest.objects
    )
