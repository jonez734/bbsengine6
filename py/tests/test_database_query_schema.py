from argparse import Namespace

import pytest

from bbsengine6 import database


@pytest.mark.unit
def test_query_uses_the_configured_engine_schema_and_named_values():
    query = database.query(
        "select moniker from $engine.__member where moniker = :moniker",
        args=Namespace(bbsengineschema="empyre_test"),
        moniker="alice",
    )
    assert query.as_string(None) == 'select moniker from "empyre_test"."__member" where moniker = \'alice\''
