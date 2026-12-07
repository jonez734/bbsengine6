-- migrate_message_reply.sql
-- Threaded, flagged message replies. Idempotent: safe to run more than once.
-- Applied to zoid6 and zoid6test.
--
-- A reply is a row in engine.__message whose parentmessageid is the message it answers. A message that asks for a
-- reply carries reply_required (and its options, handler and limits). reply_once makes a sender reply at most once,
-- enforced by reply_once_key (set on the reply when its parent has reply_once; unique where set).

alter table engine.__message add column if not exists "parentmessageid" bigint;
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'fk_message_parent') then
    alter table engine.__message
      add constraint fk_message_parent
      foreign key ("parentmessageid") references engine.__message(id) on delete set null;
  end if;
end$$;

alter table engine.__message add column if not exists "reply_required" boolean not null default false;
alter table engine.__message add column if not exists "reply_once" boolean not null default false;
alter table engine.__message add column if not exists "reply_options" jsonb;
alter table engine.__message add column if not exists "reply_handler" text;
alter table engine.__message add column if not exists "reply_to_one" boolean not null default false;
alter table engine.__message add column if not exists "reply_free_text" boolean not null default true;
alter table engine.__message add column if not exists "reply_expires" timestamptz;
alter table engine.__message add column if not exists "reply_once_key" text;

create index if not exists idx_engine_message_parent on engine.__message("parentmessageid");
create unique index if not exists uq_engine_message_reply_once_key
  on engine.__message("reply_once_key") where "reply_once_key" is not null;

-- The recipient NOTIFY payload carries the reply flags, so a terminal can show the choices without a second read.
create or replace function engine.__message_recipient_notify()
returns trigger
language plpgsql
as $$
declare
    payload jsonb;
    msg_urgency engine.notify_urgency_enum;
    msg_reply_required boolean;
    msg_reply_options jsonb;
begin
    select urgency, reply_required, reply_options
      into msg_urgency, msg_reply_required, msg_reply_options
    from engine.__message
    where id = NEW.message_id;

    payload := jsonb_build_object(
        'message_id', NEW.message_id,
        'recipient_id', NEW.id,
        'recipient_moniker', NEW.recipient_moniker,
        'status', NEW.status,
        'urgency', msg_urgency,
        'datestamp', coalesce(NEW.datedelivered, now()),
        'reply_required', coalesce(msg_reply_required, false),
        'reply_options', msg_reply_options,
        'channel', (select channel from engine.__message where id = NEW.message_id)
    );

    perform pg_notify('engine_message_recipient', payload::text);
    return NEW;
end;
$$;
