-- shop.shop_item: the item table with the update time in the viewer's timezone (engine.__member.tz).
drop view if exists shop.shop_item;
create view shop.shop_item as
    select
        i.*,
        timezone(currentmember.tz, i.dateupdated) as dateupdatedlocal
    from shop.__shop_item as i
    left outer join engine.__member as currentmember on (currentmember.loginid = current_user)
;

grant select on shop.shop_item to web, term, sysop;
