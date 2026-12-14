"""checkbank brings an existing shop.__shop up to date: a table created before datecreated existed gains the column.

Installs skip a class that already exists, so a column added to shop_shop.sql never reached a live table. The upgrade is
a column-level step the install runs every time: idempotent, and it changes nothing when the column is already there.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.backend import checkbank

SQL = Path(checkbank.__file__).resolve().parents[1] / "sql"


@pytest.mark.unit
def test_the_upgrade_adds_datecreated_when_missing():
    text = (SQL / "migrate_shop_datecreated.sql").read_text(encoding="utf-8")
    assert "add column if not exists datecreated" in text


@pytest.mark.unit
def test_checkbank_runs_the_shop_upgrade_on_every_install():
    src = Path(checkbank.__file__).read_text(encoding="utf-8")
    assert "_upgrade_shop_datecreated" in src


@pytest.mark.unit
def test_the_upgrade_is_skipped_when_the_column_is_already_there():
    conn = MagicMock()
    cur = MagicMock()
    cur.fetchone.return_value = ("datecreated",)
    conn.cursor.return_value.__enter__.return_value = cur
    with patch.object(checkbank.database, "importsql") as imp:
        checkbank._upgrade_shop_datecreated(MagicMock(), conn)
    imp.assert_not_called()


@pytest.mark.unit
def test_the_upgrade_applies_the_migration_when_the_column_is_missing():
    conn = MagicMock()
    cur = MagicMock()
    cur.fetchone.return_value = None
    conn.cursor.return_value.__enter__.return_value = cur
    with patch.object(checkbank.database, "importsql", return_value=True) as imp:
        assert checkbank._upgrade_shop_datecreated(MagicMock(), conn) is True
    imp.assert_called_once()
    assert imp.call_args.args[1] == "migrate_shop_datecreated.sql"


@pytest.mark.unit
def test_main_reaches_the_upgrade_and_stops_when_it_fails():
    """A failed shop upgrade stops checkbank before the class loop, so the install never runs on a stale shop table."""
    conn = MagicMock()
    with patch.object(checkbank.database, "schemaexists", return_value=True), \
         patch.object(checkbank, "_ensure_zoid6_owner"), \
         patch.object(checkbank, "_upgrade_shop_datecreated", return_value=False) as up, \
         patch.object(checkbank.database, "classexists", return_value=True) as cls:
        assert checkbank.main(MagicMock(debug=False), conn=conn, pool=MagicMock()) is False
    up.assert_called_once()
    cls.assert_not_called()


@pytest.mark.unit
def test_main_runs_the_upgrade_before_the_class_loop():
    order = []
    conn = MagicMock()
    with patch.object(checkbank.database, "schemaexists", return_value=True), \
         patch.object(checkbank, "_ensure_zoid6_owner"), \
         patch.object(checkbank, "_upgrade_shop_datecreated", side_effect=lambda *a: order.append("upgrade") or True), \
         patch.object(checkbank.database, "classexists", side_effect=lambda *a, **k: order.append("class") or True):
        checkbank.main(MagicMock(debug=False), conn=conn, pool=MagicMock())
    assert order[0] == "upgrade"
