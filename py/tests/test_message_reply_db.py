"""Database rules for message replies: stored as child rows, recipient-only, one reply per sender under reply_once,
expiry, thread order, expunge (set null), and replies hidden from pending lists.

Runs against the configured test database. Each test uses its own message ids and cleans up what it inserted.
"""

import datetime as dt

import psycopg
import pytest

from bbsengine6.message import reply as R

DB = dict(dbname="zoid6test", host="/var/run/postgresql", user="opencode", connect_timeout=5)


@pytest.fixture
def conn():
    try:
        c = psycopg.connect(**DB)
    except Exception as e:  # no database: skip the integration rules rather than fail
        pytest.skip(f"no test database: {e}")
    yield c
    c.rollback()
    c.close()


def _member(c, moniker):
    c.execute(
        "insert into engine.__member (moniker, email, loginid, tz, datecreated, credits) "
        "values (%s, %s, %s, 'UTC', now(), 0) on conflict (moniker) do nothing",
        (moniker, f"{moniker}@t", f"{moniker}_login"),
    )


def _parent(c, sender, recipient, *, reply_once=True, expires=None):
    _member(c, sender)
    _member(c, recipient)
    row = c.execute(
        "insert into engine.__message (channel, sender_moniker, content, source, reply_required, reply_once, "
        "reply_options, reply_expires) values (%s, %s, %s, 'member', true, %s, %s::jsonb, %s) returning id",
        ("test:reply", sender, "ping", reply_once,
         '[{"key": "yes", "label": "Hold", "aliases": ["y"]}]', expires),
    ).fetchone()[0]
    c.execute(
        "insert into engine.__message_recipient (message_id, recipient_moniker) values (%s, %s)",
        (row, recipient),
    )
    return row


def test_a_reply_is_a_child_row_with_the_parent_id(conn):
    p = _parent(conn, "rp_sender", "rp_target")
    res = R.reply_to(conn, p, "rp_target", "yes")
    assert res["ok"] is True
    child = conn.execute("select parentmessageid, sender_moniker from engine.__message where id = %s",
                         (res["message_id"],)).fetchone()
    assert child[0] == p
    assert child[1] == "rp_target"


def test_a_reply_from_a_non_recipient_is_refused(conn):
    p = _parent(conn, "rp_sender2", "rp_target2")
    _member(conn, "rp_other")
    res = R.reply_to(conn, p, "rp_other", "yes")
    assert res == {"ok": False, "code": "not_recipient"}


def test_a_second_reply_under_reply_once_is_refused(conn):
    p = _parent(conn, "rp_sender3", "rp_target3", reply_once=True)
    assert R.reply_to(conn, p, "rp_target3", "yes")["ok"] is True
    again = R.reply_to(conn, p, "rp_target3", "no")
    assert again["ok"] is False
    assert again["code"] == "already_replied"


def test_an_expired_reply_is_refused(conn):
    past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    p = _parent(conn, "rp_sender4", "rp_target4", expires=past)
    res = R.reply_to(conn, p, "rp_target4", "yes")
    assert res == {"ok": False, "code": "expired"}


def test_a_message_without_reply_required_takes_no_reply(conn):
    _member(conn, "rp_sender5")
    _member(conn, "rp_target5")
    p = conn.execute(
        "insert into engine.__message (channel, sender_moniker, content, source) "
        "values ('test:plain', 'rp_sender5', 'hi', 'member') returning id"
    ).fetchone()[0]
    conn.execute("insert into engine.__message_recipient (message_id, recipient_moniker) values (%s, 'rp_target5')", (p,))
    res = R.reply_to(conn, p, "rp_target5", "yes")
    assert res == {"ok": False, "code": "no_reply_expected"}


def test_free_text_is_stored_when_the_parent_allows_it(conn):
    p = _parent(conn, "rp_sender6", "rp_target6")
    res = R.reply_to(conn, p, "rp_target6", "reschedule, call 555-0100")
    assert res["ok"] is True
    assert res["choice"] is None
    assert res["body"] == "reschedule, call 555-0100"


def test_a_reply_over_the_cap_is_refused_and_not_stored(conn):
    p = _parent(conn, "rp_sender7", "rp_target7")
    res = R.reply_to(conn, p, "rp_target7", "x" * (R.DEFAULT_REPLY_MAX_LENGTH + 1))
    assert res == {"ok": False, "code": "reply_too_long"}
    n = conn.execute("select count(*) from engine.__message where parentmessageid = %s", (p,)).fetchone()[0]
    assert n == 0


def test_thread_returns_the_parent_then_replies_oldest_first(conn):
    p = _parent(conn, "rp_sender8", "rp_target8", reply_once=False)
    R.reply_to(conn, p, "rp_target8", "yes")
    R.reply_to(conn, p, "rp_target8", "no")
    rows = R.thread(conn, p)
    assert rows[0]["id"] == p
    assert [r["body"] for r in rows[1:]] == ["yes", "no"]


def test_replies_are_hidden_from_pending_lists(conn):
    p = _parent(conn, "rp_sender9", "rp_target9", reply_once=False)
    R.reply_to(conn, p, "rp_target9", "yes")
    pending = R.pending_for(conn, "rp_sender9")
    assert all(row["parentmessageid"] is None for row in pending)


def test_expunging_the_parent_keeps_its_replies(conn):
    p = _parent(conn, "rp_sender10", "rp_target10", reply_once=False)
    res = R.reply_to(conn, p, "rp_target10", "yes")
    conn.execute("delete from engine.__message where id = %s", (p,))
    still = conn.execute("select parentmessageid from engine.__message where id = %s", (res["message_id"],)).fetchone()
    assert still is not None
    assert still[0] is None


def test_send_with_reply_stores_the_flags_on_the_parent(conn):
    _member(conn, "rp_sender11")
    _member(conn, "rp_target11")
    r = R.Reply(expect=True, to_one=True, options=[("yes", "Hold", ["y"]), ("no", "Fight", ["n"])],
                handler="test.send.handler")
    pid = R.send_reply_request(conn, "test:reply", "rp_sender11", ["rp_target11"], "{var:empyre.attackermoniker} attacks", r,
                               template_vars={"empyre.attackermoniker": "rp_sender11"})
    row = conn.execute("select reply_required, reply_once, reply_handler, reply_to_one from engine.__message where id = %s",
                       (pid,)).fetchone()
    assert row == (True, False, "test.send.handler", True)


def test_send_refuses_a_group_when_to_one_is_set_and_stores_nothing(conn):
    _member(conn, "rp_sender12")
    _member(conn, "rp_a12")
    _member(conn, "rp_b12")
    before = conn.execute("select count(*) from engine.__message where sender_moniker = 'rp_sender12'").fetchone()[0]
    r = R.Reply(expect=True, to_one=True, options=[("yes", "Hold", [])])
    with pytest.raises(ValueError):
        R.send_reply_request(conn, "test:reply", "rp_sender12", ["rp_a12", "rp_b12"], "x", r)
    after = conn.execute("select count(*) from engine.__message where sender_moniker = 'rp_sender12'").fetchone()[0]
    assert after == before


def test_the_handler_is_called_with_choice_and_body(conn):
    seen = {}

    def handler(args, message, recipient, choice, body, reason):
        seen.update(recipient=recipient, choice=choice, body=body, reason=reason)

    R.register_reply_handler("test.handler.called", handler)
    p = _parent(conn, "rp_sender13", "rp_target13")
    conn.execute("update engine.__message set reply_handler = 'test.handler.called' where id = %s", (p,))
    R.reply_to(conn, p, "rp_target13", "y")
    assert seen == {"recipient": "rp_target13", "choice": "yes", "body": "y", "reason": "matched"}
