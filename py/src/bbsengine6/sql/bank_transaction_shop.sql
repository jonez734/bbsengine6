-- The ledger records which shop produced a transaction. Shop transaction types must carry a shopmoniker; other rows
-- (trade, deposits, casino bets) leave it null. Added after shop.__shop exists.
alter table bank.__transaction add column if not exists "shopmoniker" citext
    constraint fk_transaction_shop references shop.__shop(moniker) on update cascade on delete restrict;

do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'ck_transaction_shop_required') then
        alter table bank.__transaction add constraint ck_transaction_shop_required check (
            transactiontype not in ('shop_purchase', 'shop_sale', 'shop_buyback') or shopmoniker is not null
        );
    end if;
end $$;

create index if not exists idx_transaction_shop on bank.__transaction(shopmoniker);
