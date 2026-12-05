"""message.reply_max_length (bbsengine6 config): the cap on a reply's length. Default 1024, floored at 1."""

import json

from bbsengine6.message import reply as R


def _cfg(tmp_path, body):
    p = tmp_path / "bbsengine6.json"
    p.write_text(json.dumps(body))
    return p


def test_default_is_1024_when_the_config_is_missing(tmp_path):
    assert R.reply_max_length(tmp_path / "missing.json") == 1024


def test_the_configured_value_is_used(tmp_path):
    p = _cfg(tmp_path, {"message": {"reply_max_length": 200}})
    assert R.reply_max_length(p) == 200


def test_a_value_below_one_is_floored_at_one(tmp_path):
    p = _cfg(tmp_path, {"message": {"reply_max_length": 0}})
    assert R.reply_max_length(p) == 1


def test_a_non_numeric_value_falls_back_to_the_default(tmp_path):
    p = _cfg(tmp_path, {"message": {"reply_max_length": "lots"}})
    assert R.reply_max_length(p) == 1024
