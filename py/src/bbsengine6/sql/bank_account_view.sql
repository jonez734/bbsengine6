-- bank.account: the account row plus its creation time as an epoch. Dropped and recreated (not replaced in place) so a
-- column added to bank.__account, such as currency, takes its place in the view without a rename error.
drop view if exists bank.account;
create view bank.account as
  select __account.*,
         extract(epoch from created) as createdepoch
  from bank.__account;

grant select on bank.account to web, term, sysop, member;
