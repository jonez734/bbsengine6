"""New member creation no longer stores legacy engine.__member.credits. The configured bank starting balance is the member's
initial value, and credits=NULL means no legacy migration remains.
"""

from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.console import member as console_member


def _member():
    return {"moniker": "new_user", "loginid": "new_user", "password": None,
            "credits": 100, "flags": {}, "email": "new@example.test", "ui": ["term"],
            "refcode": None, "tz": None, "terminaltype": "xterm", "psqlrole": None}


@pytest.mark.unit
def test_add_form_does_not_offer_legacy_credits_and_sets_it_null():
    args = MagicMock(debug=False)
    member = _member()
    options = []
    with patch.object(console_member, "render_member"), \
         patch.object(console_member.io, "inputchoice", side_effect=lambda prompt, keys, *a, **k: options.append(keys) or "X"), \
         patch.object(console_member.util, "heading"), \
         patch.object(console_member.io, "echo"):
        result = console_member._edit(args, "add", member, conn=MagicMock())
    assert result["credits"] is None
    assert options and all("C" not in keys for keys in options)


@pytest.mark.unit
def test_member_edit_does_not_offer_direct_legacy_credit_changes():
    args = MagicMock(debug=False)
    member = _member()
    options = []
    with patch.object(console_member, "render_member"), \
         patch.object(console_member.io, "inputchoice", side_effect=lambda prompt, keys, *a, **k: options.append(keys) or "X"), \
         patch.object(console_member.util, "heading"), \
         patch.object(console_member.io, "echo"):
        console_member._edit(args, "edit", member, conn=MagicMock())
    assert options and all("C" not in keys for keys in options)


@pytest.mark.unit
def test_add_writer_omits_credits_and_funds_from_configured_bank_amount():
    args = MagicMock(debug=False)
    conn = MagicMock()
    row = _member()
    inserted = {}
    def insert(_args, values, **kwargs):
        inserted.update(values)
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
    assert "credits" not in inserted
    service.return_value.add_funds.assert_called_once()
    assert service.return_value.add_funds.call_args.args[:2] == ("new_user", 1000)
