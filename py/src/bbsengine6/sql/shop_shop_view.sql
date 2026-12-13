-- shop.shop: the shop record, with its last update in the viewer's timezone (engine.__member.tz). Dropped and recreated
-- so the view's column list follows the table. The table is in shop_shop.sql.
drop view if exists shop.shop;
create view shop.shop as
    select
        s.*,
        timezone(currentmember.tz, s.dateupdated) as dateupdatedlocal,
        timezone(currentmember.tz, s.datecreated) as datecreatedlocal
    from shop.__shop as s
    left join engine.__member as currentmember on (currentmember.loginid = current_user)
;

grant select on shop.shop to web, term, sysop, member;
