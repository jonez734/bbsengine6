-- migrate_rate_limit_window.sql
-- Per-type rate-limit window. The count (rate_limit_per_hour) applies to a window of rate_limit_window_seconds; the
-- default 3600 keeps the original hourly behaviour. Idempotent.
-- Applied to zoid6 and zoid6test.
alter table engine.__message_type add column if not exists "rate_limit_window_seconds" integer not null default 3600;
