"""New member creation uses the configured bank starting balance and never stores a legacy credits value.

The legacy credits column is reserved for migration of old rows. In add mode it is not editable or inserted.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.console import member as console_member


def _member():
    return {"moniker": "new_user", "loginid": "new_user", "password": None,
            "credits": 100, "flags": {}, "email": "new@example.test", "ui": ["term"]}


@pytest.mark.unit
def test_add_edit_menu_does_not_offer_the_legacy_credits_field():
    args = MagicMock(debug=False)
    opts = []
    with patch.object(console_member, "render_member"), \
         patch.object(console_member.io, "inputchoice", side_effect=lambda prompt, options, *a, **k: opts.append(options) or "X"), \
         patch.object(console_member.util, "heading"):
        console_member._edit(args, "add", _member(), conn=MagicMock())
    assert opts and "C" not in opts[0]


@pytest.mark.unit
def test_add_writer_omits_legacy_credits_and_uses_configured_bank_amount():
    args = MagicMock(debug=False)
    conn = MagicMock()
    row = _member()
    captured = {}

    def insert(_args, values, **kwargs):
        captured.update(values)
        return values["moniker"]

    with patch.object(console_member.libmember, "insert", side_effect=insert), \
         patch.object(console_member.bank, "get_starting_balance", return_value=1000), \
         patch.object(console_member.bank, "BankService") as service, \
         patch.object(console_member, "configurerole", return_value=True), \
         patch.object(console_member.pgrole, "ensure_login_role", return_value="m_new_user"), \
         patch.object(console_member.pgrole, "sync_groups", return_value=True), \
         patch.object(console_member.io, "echo"), \
         patch.object(console_member.io, "echo_traceback"):
        assert console_member._add_write(args, row, conn=conn) is True
    assert "credits" not in captured
    service.return_value.add_funds.assert_called_once()
    assert service.return_value.add_funds.call_args.args[:2] == ("new_user", 1000)


@pytest.mark.unit
def test_member_edit_does_not_offer_direct_legacy_credit_changes():
    args = MagicMock(debug=False)
    opts = []
    with patch.object(console_member, "render_member"), \
         patch.object(console_member.io, "inputchoice", side_effect=lambda prompt, options, *a, **k: opts.append(options) or "X"), \
         patch.object(console_member.util, "heading"):
        console_member._edit(args, "edit", _member(), conn=MagicMock())
    assert opts and "C" not in opts[0]
