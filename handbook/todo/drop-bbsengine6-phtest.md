# Drop the bbsengine6_phtest database (done)

bbsengine6_phtest is a leftover test database. It is owned by `postgres`, so the `jam` and `opencode` accounts cannot
drop it. Only a superuser can.

- [ ] Confirm nothing uses it (no open connections; it holds only public and engine schemas).
- [ ] As a superuser: `drop database bbsengine6_phtest;`
- [ ] Confirm it is gone: `select datname from pg_database where datname = 'bbsengine6_phtest';`

It was left in place rather than dropped with the other test databases, because dropping it needs the `postgres` role.

## Result

Dropped by a superuser. Verified: no pg_database row for bbsengine6_phtest.
