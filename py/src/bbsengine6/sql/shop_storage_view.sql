-- shop.shop_storage: the stock table with the update time in the viewer's timezone (engine.__member.tz).
drop view if exists shop.shop_storage;
create view shop.shop_storage as
    select
        s.*,
        timezone(currentmember.tz, s.dateupdated) as dateupdatedlocal
    from shop.__shop_storage as s
    left outer join engine.__member as currentmember on (currentmember.loginid = current_user)
;

grant select on shop.shop_storage to web, term, sysop;
