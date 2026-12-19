"""Release entry-point preflights that do not alter geological semantics."""
from __future__ import annotations

from types import SimpleNamespace
import sys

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


@pytest.mark.parametrize("legacy", [False, True])
def test_polygon_styles_consume_current_build_lite_before_epoch(tmp_path, monkeypatch, legacy):
    import geosciml4china.pipeline as pipeline
    from geosciml4china.convert import build, decisions, epoch, verify
    from geosciml4china.render import stylegen, stylegen_fault

    lite_dir = tmp_path / "lite"
    lite_dir.mkdir()
    lite_unit = lite_dir / "geologic_unit_view.geojson"
    lite_unit.write_text("OLD_EPOCH_UNIT", encoding="utf-8")
    sheet = SimpleNamespace(
        key="testkey", title="Test", root=tmp_path, lite_out=lite_dir,
        fault_styles_generated=str(tmp_path / "fault_styles.json"),
    )
    events = []
    seen = {}
    monkeypatch.setattr(pipeline, "get_sheet", lambda key: sheet)
    monkeypatch.setattr(decisions, "require_store",
                        lambda *args, **kwargs: None if legacy else object())
    monkeypatch.setattr(stylegen, "Lib", lambda: object())
    monkeypatch.setattr(stylegen, "load_overrides", lambda key: {})

    def generate_polygon(key, lib, overrides, *, source):
        events.append(("polygon_style", source, lite_unit.read_text(encoding="utf-8")))
        return {}, {}, []

    monkeypatch.setattr(stylegen, "generate", generate_polygon)
    monkeypatch.setattr(stylegen, "write_outputs", lambda *args: None)

    def build_main():
        events.append(("build",))
        seen["build_legacy"] = "--allow-legacy-missing-decision-store" in sys.argv
        lite_unit.write_text("NEW_EPOCH_UNIT", encoding="utf-8")
        return 0

    monkeypatch.setattr(build, "main", build_main)
    monkeypatch.setattr(stylegen_fault, "load_overrides", lambda key: {})
    monkeypatch.setattr(
        stylegen_fault, "generate",
        lambda key, overrides: events.append(
            ("fault_style", lite_unit.read_text(encoding="utf-8"))) or {},
    )
    def verify_main():
        events.append(("verify",))
        seen["verify_legacy"] = "--allow-legacy-missing-decision-store" in sys.argv
        return 0

    monkeypatch.setattr(verify, "main", verify_main)
    monkeypatch.setattr(epoch, "build_epoch_manifest",
                        lambda key: events.append(("epoch",)) or {})
    monkeypatch.setattr(epoch, "summary", lambda manifest: "ok")

    assert pipeline.convert("testkey", allow_legacy_missing_decision_store=legacy) == 0
    assert events == [
        ("polygon_style", "wp", "OLD_EPOCH_UNIT"),
        ("build",),
        ("polygon_style", "lite", "NEW_EPOCH_UNIT"),
        ("fault_style", "NEW_EPOCH_UNIT"),
        ("verify",),
        ("epoch",),
    ]
    assert seen == {"build_legacy": legacy, "verify_legacy": legacy}
