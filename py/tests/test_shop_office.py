"""bbsengine6.shop.office: the shop office, generic over any shop. R restock (sysop), L ledger, I inventory, O owner
(sysop), X back. Access is a sysop or the shop's owner, decided before any figure is read. Names no shop, and names no
empyre table: the owner completer's table is passed in by the game."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.shop import office

SRC = Path(office.__file__).read_text(encoding="utf-8")


def _no_db():
    from contextlib import contextmanager

    @contextmanager
    def fake(*a, **k):
        yield MagicMock()
    return patch.object(office.database, "connect", side_effect=fake)


@pytest.mark.unit
def test_the_module_names_no_shop_and_no_empyre_table():
    assert "ironworks" not in SRC
    assert "barbarians" not in SRC
    assert "empyre" not in SRC


@pytest.mark.unit
def test_the_letters_by_role():
    assert set(office.choice_letters(sysop=True)) == set("RLIOX")
    assert set(office.choice_letters(sysop=False)) == set("LIX")


@pytest.mark.unit
def test_a_stranger_is_refused_before_any_figure_is_read():
    player = SimpleNamespace(moniker="zz_rando")
    with _no_db(), patch.object(office.member, "checkflag", return_value=False), \
         patch.object(office.record, "owner", return_value="zz_owner"), \
         patch.object(office, "_detailed_inventory") as inventory, patch.object(office.io, "echo"):
        assert office.office_main(MagicMock(), player=player, shop="market", pool=None) is False
    inventory.assert_not_called()


@pytest.mark.unit
def test_the_owner_of_the_named_shop_is_admitted():
    player = SimpleNamespace(moniker="zz_owner")
    answers = iter(["X"])
    with _no_db(), patch.object(office.member, "checkflag", return_value=False), \
         patch.object(office.record, "owner", return_value="zz_owner"), \
         patch.object(office.io, "inputchoice", side_effect=lambda *a, **k: next(answers)), \
         patch.object(office.io, "echo"):
        assert office.office_main(MagicMock(), player=player, shop="market", pool=None) is True


@pytest.mark.unit
def test_the_owner_prompt_completes_over_the_table_the_game_passes_in():
    from bbsengine6.io.completemoniker import completemoniker
    player = SimpleNamespace(moniker="zz_sysop")
    answers = iter(["O", "X"])
    with _no_db(), patch.object(office.member, "checkflag", return_value=True), \
         patch.object(office.io, "inputchoice", side_effect=lambda *a, **k: next(answers)), \
         patch.object(office.io, "inputstring", return_value="") as ask, \
         patch.object(office.shop_owner, "clear", return_value={"success": True, "message": "ok"}), \
         patch.object(office.io, "echo"):
        office.office_main(MagicMock(), player=player, shop="market", pool=None,
                           member_table="engine.__member")
    completer = ask.call_args.kwargs["completer"]
    assert isinstance(completer, completemoniker)
    assert completer.table == "engine.__member"
    assert completer.columns == ["moniker"]


@pytest.mark.unit
def test_a_blank_owner_answer_clears_and_a_name_assigns_as_a_sysop():
    player = SimpleNamespace(moniker="zz_sysop")
    for answer, which in (("", "clear"), ("zz_new", "assign")):
        answers = iter(["O", "X"])
        with _no_db(), patch.object(office.member, "checkflag", return_value=True), \
             patch.object(office.io, "inputchoice", side_effect=lambda *a, **k: next(answers)), \
             patch.object(office.io, "inputstring", return_value=answer), \
             patch.object(office.shop_owner, "clear", return_value={"success": True, "message": "c"}) as clear, \
             patch.object(office.shop_owner, "assign", return_value={"success": True, "message": "a"}) as assign, \
             patch.object(office.io, "echo"):
            office.office_main(MagicMock(), player=player, shop="market", pool=None, member_table="engine.__member")
        if which == "clear":
            clear.assert_called_once()
            assign.assert_not_called()
        else:
            assign.assert_called_once()
            assert assign.call_args.args[2] == "zz_new"
            clear.assert_not_called()
