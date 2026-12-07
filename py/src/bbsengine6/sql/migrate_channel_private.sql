-- migrate_channel_private.sql
-- Adds the channel privacy flag. Private by default for new channels. Existing channels are set public, so the channels
-- already in use (for example system:announcements and the casino chat channels) keep their current behaviour.
--
-- Applied to zoid6 and zoid6test. Do NOT re-run on zoid6: the UPDATE below sets private = false on every private channel
-- created before now, so a re-run would make channels private again public. The ALTER alone is idempotent.
alter table engine.__channel add column if not exists "private" boolean not null default true;
update engine.__channel set "private" = false where "private" = true and datecreated < now();
