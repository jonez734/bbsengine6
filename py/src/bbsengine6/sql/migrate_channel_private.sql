-- migrate_channel_private.sql
-- Adds the channel privacy flag. Private by default for new channels. Existing channels are set public, so the channels
-- already in use (for example system:announcements and the casino chat channels) keep their current behaviour. Idempotent.
alter table engine.__channel add column if not exists "private" boolean not null default true;
update engine.__channel set "private" = false where "private" = true and datecreated < now();
