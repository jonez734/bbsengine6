-- \echo message

-- Core message storage for unified pub/sub system
create table engine.__message (
    "id" bigserial unique not null primary key,
    "channel" text not null,
    "sender_moniker" citext constraint fk_message_sender_moniker 
        references engine.__member(moniker) on update cascade on delete set null,
    "content" text not null,
    "data" jsonb,
    "urgency" engine.notify_urgency_enum default 'ROUTINE'::engine.notify_urgency_enum,
    "template" text,
    "template_vars" jsonb,
    "datestamp" timestamptz default now(),
    -- Where the message came from. 'member' (sender_moniker is set),
    -- 'operator' (CLI / no identity), or a registered named source such
    -- as 'casino.dealer:<table>' or 'postoffice'. A named source may only
    -- address the groups it is registered for (engine.__message_source).
    "source" text not null default 'member',
    -- Threaded replies. A reply's parentmessageid is the message it answers (null for an original message).
    "parentmessageid" bigint constraint fk_message_parent references engine.__message(id) on delete set null,
    -- A message that asks for a reply carries its options, handler, limits and expiry.
    "reply_required" boolean not null default false,
    "reply_once" boolean not null default false,
    "reply_options" jsonb,
    "reply_handler" text,
    "reply_to_one" boolean not null default false,
    "reply_free_text" boolean not null default true,
    "reply_expires" timestamptz,
    -- Set on a reply whose parent has reply_once: '<parentmessageid>:<sender_moniker>'. Unique where set.
    "reply_once_key" text
);
create index if not exists idx_engine_message_parent on engine.__message("parentmessageid");
create unique index if not exists uq_engine_message_reply_once_key
  on engine.__message("reply_once_key") where "reply_once_key" is not null;

-- Indexes for __message
create index idx_engine_message_channel on engine.__message(channel);
create index idx_engine_message_sender on engine.__message(sender_moniker);
create index idx_engine_message_source on engine.__message(source);
create index idx_engine_message_datestamp on engine.__message(datestamp desc);
create index idx_engine_message_data on engine.__message using gin(data);

-- Per-recipient delivery tracking
create table engine.__message_recipient (
    "id" bigserial unique not null primary key,
    "message_id" bigint not null constraint fk_message_recipient_message 
        references engine.__message(id) on delete cascade,
    "recipient_moniker" citext not null constraint fk_message_recipient_recipient 
        references engine.__member(moniker) on update cascade on delete cascade,
    "status" text not null default 'pending'::text,  -- pending, delivered, read
    "datedelivered" timestamptz,
    "dateread" timestamptz,
    unique(message_id, recipient_moniker)
);

-- Indexes for __message_recipient
create index idx_engine_message_recipient_msg on engine.__message_recipient(message_id);
create index idx_engine_message_recipient_recipient on engine.__message_recipient(recipient_moniker);
create index idx_engine_message_recipient_status on engine.__message_recipient(status);

-- Grants
grant all on engine.__message to web, sysop, term;
grant all on engine.__message_id_seq to web, sysop, term;
grant all on engine.__message_recipient to web, sysop, term;
grant all on engine.__message_recipient_id_seq to web, sysop, term;

-- Phase: server-push notifications via PG LISTEN/NOTIFY
-- Triggers fire pg_notify('engine_message_recipient', json payload) on
-- INSERT and UPDATE of __message_recipient, allowing bed (and any other
-- listener) to fan out to connected WebSocket clients by recipient_moniker.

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

create trigger trg_message_recipient_insert
    after insert on engine.__message_recipient
    for each row
    execute function engine.__message_recipient_notify();

create trigger trg_message_recipient_update
    after update of status, datedelivered, dateread
        on engine.__message_recipient
    for each row
    when (OLD.status is distinct from NEW.status
          or OLD.datedelivered is distinct from NEW.datedelivered
          or OLD.dateread is distinct from NEW.dateread)
    execute function engine.__message_recipient_notify();

grant execute on function engine.__message_recipient_notify() to web, sysop, term;
