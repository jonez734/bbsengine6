"""Rate-limit windows: a type's bucket is truncated to its own window. The default window is an hour; a minute window
buckets each minute. Zero still means unlimited."""

from datetime import datetime

from bbsengine6.message.dal import ratelimit


def test_the_default_window_is_one_hour():
    assert ratelimit.DEFAULT_WINDOW_SECONDS == 3600


def test_an_hour_window_truncates_to_the_hour():
    now = datetime(2026, 12, 6, 14, 37, 52, 123456)
    assert ratelimit.bucket_start(now, 3600) == datetime(2026, 12, 6, 14, 0, 0)


def test_a_minute_window_truncates_to_the_minute():
    now = datetime(2026, 12, 6, 14, 37, 52, 123456)
    assert ratelimit.bucket_start(now, 60) == datetime(2026, 12, 6, 14, 37, 0)


def test_a_window_is_never_shorter_than_one_second():
    now = datetime(2026, 12, 6, 14, 37, 52, 123456)
    assert ratelimit.bucket_start(now, 0) == datetime(2026, 12, 6, 14, 37, 52)
