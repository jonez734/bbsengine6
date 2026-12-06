"""The channel service keeps the login role.

bed runs each authenticated request under the member's database role. Channel records are
engine-owned and gated by the channel access rules, so every connection in the channel service
passes set_role=False and ignores the role set for the request.
"""

from __future__ import annotations

import re
from pathlib import Path

import bbsengine6.services.channel as channel_module


def test_channel_service_connections_keep_the_login_role():
    src = Path(channel_module.__file__).read_text(encoding="utf-8")
    # Read each call to its matching closing parenthesis, so nested calls such as kwargs.get("pool") are kept whole.
    calls = []
    for m in re.finditer(r"database\.connect\(", src):
        depth, i = 1, m.end()
        while depth and i < len(src):
            depth += {"(": 1, ")": -1}.get(src[i], 0)
            i += 1
        calls.append(src[m.end():i - 1])
    assert calls, "expected database.connect calls in the channel service"
    assert all("set_role=False" in c for c in calls), f"connections without set_role=False: {calls}"
