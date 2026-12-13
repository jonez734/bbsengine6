"""shop.__shop carries datecreated and dateupdated; shop.shop adds the viewer's local time for both.

Static checks on the SQL files and the insert, so they run without a database. The migration is rehearsed separately.
"""

from pathlib import Path

import pytest

from bbsengine6.shop import lib

SQL = Path(lib.__file__).resolve().parents[1] / "sql"


def _sql(name: str) -> str:
    text = (SQL / name).read_text(encoding="utf-8")
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))


@pytest.mark.unit
def test_the_shop_table_has_a_creation_and_an_update_time():
    sql = _sql("shop_shop.sql")
    assert '"datecreated" timestamptz' in sql
    assert '"dateupdated" timestamptz' in sql


@pytest.mark.unit
def test_the_shop_view_adds_both_local_times():
    sql = _sql("shop_shop_view.sql")
    assert "timezone(currentmember.tz, s.datecreated) as datecreatedlocal" in sql
    assert "timezone(currentmember.tz, s.dateupdated) as dateupdatedlocal" in sql


@pytest.mark.unit
def test_a_new_shop_is_stamped_with_its_creation_time():
    """ensure_shop writes datecreated on insert, so a shop has a creation time from the moment it exists."""
    import inspect
    src = inspect.getsource(lib.ensure_shop)
    assert "datecreated" in src


@pytest.mark.unit
def test_the_migration_adds_the_column_and_rebuilds_the_view():
    sql = _sql("migrate_shop_datecreated.sql")
    assert "add column if not exists datecreated" in sql
    assert "drop view if exists shop.shop" in sql
    assert "datecreatedlocal" in sql
    assert "dateupdatedlocal" in sql
