"""Release entry-point preflights that do not alter geological semantics."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from geosciml4china.pipeline import _require_final_entity_table
from geosciml4china.sheets import Sheet


def test_final_entity_table_is_required_only_when_profile_declares_it(tmp_path):
    sheet = Sheet(key="public", code="PUBLIC", title="PUBLIC", root=tmp_path)
    assert _require_final_entity_table(sheet, SimpleNamespace(entities_csv=None)) is None
    profile = SimpleNamespace(entities_csv="fault_entities_public.csv")
    with pytest.raises(FileNotFoundError, match="终态标定物化需要实体表"):
        _require_final_entity_table(sheet, profile)
    path = tmp_path / profile.entities_csv
    path.write_text("fault_id\n", encoding="utf-8")
    assert _require_final_entity_table(sheet, profile) == path
