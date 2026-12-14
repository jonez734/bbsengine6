((.venv) ) jam@minotaur:/home/opencode/data/work$ find . -name 'migrate_shop_datecreated.sql'
./bbsengine6/py/src/bbsengine6/sql/migrate_shop_datecreated.sql
((.venv) ) jam@minotaur:/home/opencode/data/work$ psql -f bbsengine6/py/src/bbsengine6/sql/migrate_shop_datecreated.sql -d zoid6test
DROP VIEW
psql:bbsengine6/py/src/bbsengine6/sql/migrate_shop_datecreated.sql:14: NOTICE:  column "datecreated" of relation "__shop" already exists, skipping
ALTER TABLE
UPDATE 0
UPDATE 0
ALTER TABLE
CREATE VIEW
GRANT
((.venv) ) jam@minotaur:/home/opencode/data/work$ psql -f bbsengine6/py/src/bbsengine6/sql/migrate_shop_datecreated.sql -d zoid6
DROP VIEW
ALTER TABLE
UPDATE 2
UPDATE 0
ALTER TABLE
CREATE VIEW
GRANT

## Status

- [x] zoid6test: applied; column already present on re-run (NOTICE, skipped)
- [x] zoid6: applied; 2 shop rows backfilled from dateupdated
- [x] verified: shop.__shop has datecreated on both databases

Going forward `checkbank` adds the column itself on install (cd9b9a6), so a database that predates it needs no manual run.
