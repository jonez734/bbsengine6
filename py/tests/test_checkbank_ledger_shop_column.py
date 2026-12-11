"""checkbank applies the ledger's shop column (bank_transaction_shop.sql) once the bank classes exist, so a fresh bank
has bank.__transaction.shopmoniker. Without it, a from-scratch empyre --install fails its verify step."""

import inspect

from bbsengine6.backend import checkbank


def test_the_ledger_shop_change_is_applied_after_the_bank_classes():
    src = inspect.getsource(checkbank.main)
    assert "bank_transaction_shop.sql" in src
    assert src.index("for cls, sql in BANK_CLASSES") < src.index("bank_transaction_shop.sql")


def test_the_ledger_shop_change_is_idempotent():
    from pathlib import Path
    text = (Path(checkbank.__file__).resolve().parents[1] / "sql" / "bank_transaction_shop.sql").read_text(encoding="utf-8")
    assert "add column if not exists" in text
    assert "if not exists (select 1 from pg_constraint" in text
