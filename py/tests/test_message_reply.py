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


YN = [("yes", "Hold", ["y"]), ("no", "Fight", ["n"])]
CONFIRM = [("confirm", "Confirm", ["c"]), ("cancel", "Cancel", ["ca"])]
RESCHED = [("reschedule", "Reschedule", []), ("reply", "Reply", [])]


def test_an_exact_key_matches():
    assert R.match_choice("yes", YN) == ("yes", "matched")


def test_an_exact_alias_maps_to_the_key():
    assert R.match_choice("y", YN) == ("yes", "matched")
    assert R.match_choice("N", YN) == ("no", "matched")


def test_a_unique_prefix_of_a_key_matches():
    assert R.match_choice("ye", YN) == ("yes", "matched")
    assert R.match_choice("co", CONFIRM) == ("confirm", "matched")


def test_only_the_first_word_is_matched():
    assert R.match_choice("Y, start the battle", YN) == ("yes", "matched")
    assert R.match_choice("No, not today", YN) == ("no", "matched")


def test_an_exact_alias_wins_over_a_prefix_of_another_option():
    # "c" is an alias of confirm and a prefix of cancel: the exact alias wins.
    assert R.match_choice("c", CONFIRM) == ("confirm", "matched")


def test_an_exact_alias_for_the_other_option_also_wins():
    assert R.match_choice("ca", CONFIRM) == ("cancel", "matched")


def test_a_word_that_prefixes_several_options_is_ambiguous():
    assert R.match_choice("re", RESCHED) == (None, "ambiguous")


def test_a_word_that_is_longer_than_the_key_is_no_match():
    # "yesterday" is not a prefix of "yes": it is longer than the key.
    assert R.match_choice("yesterday", YN) == (None, "no_match")


def test_an_unknown_word_is_no_match():
    assert R.match_choice("maybe", YN) == (None, "no_match")


def test_a_key_appearing_later_in_the_text_does_not_match():
    assert R.match_choice("maybe later, yes", YN) == (None, "no_match")


def test_a_key_with_more_text_still_matches_on_the_first_word():
    # The key wins even when the rest of the text sounds like something else (the handler sees the full text).
    assert R.match_choice("Y, but reschedule", YN) == ("yes", "matched")


def test_an_empty_reply_matches_nothing():
    assert R.match_choice("   ", [("yes", "Hold", [])]) == (None, "no_match")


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
