"""Threaded, flagged message replies (bbsengine6.message.reply).

These tests cover the rules that do not need a database: the handler registry, the option matcher, the length cap,
and the to-one guard. Database rules (recipient-only, duplicates, expiry, thread order, expunge) run in the
integration tests that need the message tables.
"""

import pytest

from bbsengine6.message import reply as R


def test_register_and_look_up_a_handler():
    seen = []

    def fn(args, message, recipient, choice, body):
        seen.append(choice)

    R.register_reply_handler("test.handler.one", fn)
    assert R.get_reply_handler("test.handler.one") is fn


def test_re_registering_a_name_replaces_the_handler():
    def first(*a, **k):
        return 1

    def second(*a, **k):
        return 2

    R.register_reply_handler("test.handler.two", first)
    R.register_reply_handler("test.handler.two", second)
    assert R.get_reply_handler("test.handler.two") is second


def test_an_unknown_handler_name_is_none():
    assert R.get_reply_handler("no.such.handler") is None


def test_option_matches_by_key():
    opts = [("yes", "Hold", ["y"]), ("no", "Fight", ["n"])]
    assert R.match_choice("yes", opts) == "yes"


def test_option_matches_by_alias_and_maps_to_the_key():
    opts = [("yes", "Hold", ["y"]), ("no", "Fight", ["n"])]
    assert R.match_choice("y", opts) == "yes"
    assert R.match_choice("N", opts) == "no"


def test_matching_is_case_and_whitespace_insensitive():
    opts = [("yes", "Hold", ["y"])]
    assert R.match_choice("  Yes  ", opts) == "yes"
    assert R.match_choice(" Y ", opts) == "yes"


def test_no_match_is_none_so_the_text_is_free_text():
    opts = [("yes", "Hold", ["y"]), ("no", "Fight", ["n"])]
    assert R.match_choice("reschedule, call 555-0100", opts) is None


def test_an_empty_reply_matches_nothing():
    assert R.match_choice("   ", [("yes", "Hold", [])]) is None


def test_a_reply_at_the_cap_is_allowed():
    assert R.check_length("x" * R.DEFAULT_REPLY_MAX_LENGTH) is None


def test_a_reply_over_the_cap_is_refused():
    assert R.check_length("x" * (R.DEFAULT_REPLY_MAX_LENGTH + 1)) == "reply_too_long"


def test_default_reply_length_cap_is_1024():
    assert R.DEFAULT_REPLY_MAX_LENGTH == 1024


def test_to_one_refuses_a_group_send_before_anything_is_stored():
    with pytest.raises(ValueError):
        R.check_to_one(["a", "b"], R.Reply(expect=True, to_one=True, options=[("yes", "y", [])]))


def test_to_one_allows_a_single_recipient():
    R.check_to_one(["a"], R.Reply(expect=True, to_one=True, options=[("yes", "y", [])]))


def test_a_group_send_without_to_one_is_allowed():
    R.check_to_one(["a", "b"], R.Reply(expect=True, to_one=False, options=[("yes", "y", [])]))


def test_reply_options_are_caller_defined_keys():
    r = R.Reply(expect=True, options=[("yes", "Hold", ["y"]), ("no", "Fight", ["n"])])
    assert [o[0] for o in r.options] == ["yes", "no"]
