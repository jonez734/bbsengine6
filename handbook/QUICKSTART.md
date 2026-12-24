# Quick Start

> Status: canonical. Updated 2026-09-04.
> Audience: operators standing up bbsengine6 for the first time.

## Goal

Stand up bbsengine6 from a clean checkout in roughly five minutes: install
OS and Python deps, build the wheel, bring up the database, run the BBS
door, and confirm the public website renders.

## 1. OS packages (Debian / Ubuntu)

```bash
sudo apt-get install \
 postgresql postgresql-contrib libpq-dev \
    python3 python3-venv python3-dev build-essential \
    php8.1 php8.1-cli php8.1-pgsql libapache2-mod-php \
    apache2 libapache2-mod-rewrite
```

PHP extensions `pdo` and `pgsql` are pulled in by `php8.1-pgsql`.
Smarty and HTML_QuickForm2 come from PEAR:

```bash
sudo pear install html_quickform2 Smarty Log
```

## 2. Python package

Install into Python 3.10 (mediapipe does not support 3.13+):

```bash
cd bbsengine6/py/src
python3.10 -m build
python3.10 -m pip install dist/bbsengine6-*.whl --force-reinstall
```

Editable install for development:

```bash
cd bbsengine6/py
python3 -m pip install -e .
```

## 3. PHP deps (Composer)

```bash
cd bbsengine6
composer install
```

This pulls `erusev/parsedown-extra` (declared in `composer.json`) into
`vendor/`.

## 4. Bring up the database

Bootstrap is an explicit, owner-only operation. It runs the
`backend.check*` routines (role provisioning, schema ownership, schema
import); ordinary service startup never runs these privileged stages.

```bash
bbsengine6 --install --databasename zoid6
```

The legacy `python -m bbsengine6.startup --bootstrap` command remains a
bootstrap alias. Without `--bootstrap`, it performs only the unprivileged
runtime check. The installed read-only check is:

```bash
bbsengine6 --startup --databasename zoid6
```

It is read-only and reports missing objects; it does not repair them.

The startup wizard expects PostgreSQL to be reachable as the current
user (typically via `ident` or `peer` auth on the local socket). The
dedicated `zoid6` role is created by `backend.checkzoid6role` and the
five `SECURITY DEFINER` helpers are reassigned to it by
`backend.checkzoid6owner` — both idempotent.

### Test accounts (optional)

`scripts/make_test_accounts.py` creates login accounts (`alice`, `bob`,
`charles`, ... then `tester<k>`) for manual testing. It only writes to
databases whose name starts with `zoid6test`, unless `--allow-database`
is given, so it cannot seed the live database by accident.

```bash
python scripts/make_test_accounts.py --database zoid6test -n 3
python scripts/make_test_accounts.py --database zoid6test -n 3 --password shared-pw
python scripts/make_test_accounts.py --database zoid6test -n 3 --with-bank --bank-balance 100
```

- By default each account gets a random password. Passwords are written
  only to `~/.config/zoid6/test-accounts.md` (directory `0700`, file
  `0600`), never to stdout or the log.
- `--password PW` sets every account the run creates to `PW`. The value
  can appear in shell history, so prefer a random password for anything
  shared.
- Existing accounts keep their password on a rerun. `--reset-passwords`
  gives them a new one (the shared one, when `--password` is also given).
- `--with-bank` opens a bank account for each test member. Existing bank
  balances are never overwritten.

## 5. Run the BBS door

The `bed` console script is the TUI client:

```bash
bed
```

For browser/CLI clients, run the WebSocket daemon. The router is loaded
from `zoid6.api.handler.MessageRouter`:

```bash
bed --router zoid6.api.handler.MessageRouter   # packaged config; no /etc file
```

`bed` is the thin shim in `py/src/bbsengine6/bed.py`; the daemon
lifecycle (auth, services, signal handling) lives in the bed package
above this repo. The daemon opens a TCP/WS port that the
`net/transport.py` WebSocket clients connect to.

## 6. Serve the public website

The public website (org + com sites, including the handbook tree
under `/handbook/<v>/<path>`) is served by Apache + `mod_php` +
Smarty. No Python app server is needed: handbook chapters are read
from disk at request time by `engine/router.php` and rendered via
the shared `\bbsengine6\markdown\parseDocument` primitive
(matching teos's `teospath` path). Drop the org vhost config into
place and reload:

```bash
sudo cp www/org/htaccess-prod /var/www/.../.htaccess   # per your layout
sudo apache2ctl configtest
sudo systemctl reload apache2
```

Then visit `http://localhost/handbook/` for the docs and
`http://localhost/engine/` for the public site.

## 7. Verify

| Check | Command |
|---|---|
| Package installed | `python -c "import bbsengine6; print(bbsengine6.__file__)"` |
| Database installed | `bbsengine6 --startup --databasename zoid6` (read-only) |
| `bed` on PATH | `which bed` |
| Apache config valid | `sudo apache2ctl configtest` |
| Handbook renders | `curl -fsSL http://localhost/handbook/ \| head` |
| Composer install clean | `composer validate --no-check-publish` |

## Next steps

- **Security model** — [./SECURITY.md](./SECURITY.md) summarises the
  Phase 0-5 hardening and links to `../ROBUSTNESS_REVIEW.md`.
- **Router operation** — [./ROUTER.md](./ROUTER.md) documents the
  `/engine/router.php` entry point and its handler chain.
- **Build / install notes** — the `python -m build` +
  `pip install --force-reinstall` sequence and the Python 3.10
  constraint are captured in the `CHANGELOG.md` build-system entries.
