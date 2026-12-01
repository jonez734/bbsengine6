"""convert_for_jsonb accepts an optional label, so callers that do not pass one keep working."""

import importlib

database = importlib.import_module("bbsengine6.database")


def test_called_without_a_label():
    assert database.convert_for_jsonb({"a": 1}) is not None


def test_called_with_a_label_on_a_nested_list():
    out = database.convert_for_jsonb({"items": [1, 2]}, label="items")
    assert out is not None


def test_nested_lists_do_not_need_a_label():
    assert database.convert_for_jsonb([[1, 2], {"k": [3]}]) is not None


def test_a_plain_value_needs_no_label():
    assert database.convert_for_jsonb("x") == "x"
    assert database.convert_for_jsonb(42) == 42
