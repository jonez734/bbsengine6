-- Dropped and recreated (not replaced in place): a column added to bank.__transaction, such as shopmoniker, shifts this
-- view's list, and create or replace cannot rename a view column.
drop view if exists bank.transaction;
create view bank.transaction as
  select __transaction.*,
         extract(epoch from dateposted) as datepostedepoch
  from bank.__transaction;

grant select on bank.transaction to web, term, sysop, member;
