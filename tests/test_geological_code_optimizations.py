"""Regression tests for the first role-aware geological-code optimization batch."""
from geosciml4china import temporal
from geosciml4china.render import pdf_writer, stylegen


def _generate_one(unit, monkeypatch, tmp_path):
    cfg = {"skeleton": tmp_path / "missing_skeleton.json",
           "overrides": tmp_path / "overrides.json", "sheet_title": "测试"}
    monkeypatch.setattr(stylegen, "SHEETS", {"audit": cfg})
    monkeypatch.setattr(stylegen, "read_lite_units", lambda _sheet: [unit])
    return stylegen.generate("audit", lib=stylegen.Lib())


def test_q_lambda_p1_style_uses_same_terminal_age_as_temporal_resolver(monkeypatch, tmp_path):
    unit = stylegen.UnitInput(
        raw_code="→QλP↓1", norm="QλP1", name="二叠纪潜流纹岩",
        role="侵入岩", src_file="LDZOFBB003.WP")
    resolved = temporal.resolve_unit_age({
        "code": unit.raw_code, "name": unit.name, "layer_role": unit.role})
    assert resolved.rank == 701 and resolved.selected_code == "P1"
    _mapping, report, _pending = _generate_one(unit, monkeypatch, tmp_path)
    expected_rgb, _ = stylegen._intr_era_color("t6", "P1", stylegen.Lib())
    assert report[0]["cls"] == "intrusive"
    assert report[0]["rgb"] == expected_rgb
    assert report[0]["rgb"] != [255, 255, 115]
    assert report[0]["pattern_ref"] is None
    assert "P1" in report[0]["src"]


def test_unresolved_q_intrusive_does_not_default_to_quaternary(monkeypatch, tmp_path):
    unit = stylegen.UnitInput(
        raw_code="→QλP↓1", norm="QλP1", name="", role="侵入岩",
        src_file="LDZOFBB003.WP")
    assert temporal.resolve_unit_age({
        "code": unit.raw_code, "name": unit.name, "layer_role": unit.role}).conflict
    _mapping, report, _pending = _generate_one(unit, monkeypatch, tmp_path)
    assert report[0]["cls"] != "quat"
    assert report[0]["rgb"] != [255, 255, 115]


def test_official_volcanic_role_is_magmatic_not_loose_quaternary():
    unit = {"code": "Qh", "name": "全新世火山岩", "layer_role": "火山岩性岩相"}
    assert temporal.is_magmatic_unit(unit) is True
    assert temporal.is_quaternary_loose_unit(unit) is False


def test_stage_zero_fails_closed_without_changing_other_stage_domains():
    assert temporal.age_prefix_span("C0") is None
    assert temporal.unit_age_rank("C0") is None
    assert temporal.unit_age_ranks("C0") == ()
    assert temporal.compare_interval_sets(
        [temporal.age_prefix_span("C0")], [temporal.age_prefix_span("C2")]
    ) == temporal.IntervalOrder.UNKNOWN
    # Approved non-goal: no broader stage-domain rejection in this batch.
    assert temporal.age_prefix_span("K3") == (1003.0, 1003.0)
    assert temporal.age_prefix_span("Qp9") == (1390.0, 1390.0)
    assert temporal.age_prefix_span("C99") == (699.0, 699.0)


def test_ordinary_quaternary_style_is_unchanged(monkeypatch, tmp_path):
    unit = stylegen.UnitInput(
        raw_code="→Qp↓3→X", norm="Qp3X", name="新疆群",
        role="沉积岩建造", src_file="LDZOFBB001.WP")
    _mapping, report, _pending = _generate_one(unit, monkeypatch, tmp_path)
    expected = stylegen._quat_spec("Qp3X", stylegen.Lib())
    assert report[0]["cls"] == expected.cls
    assert report[0]["rgb"] == expected.rgb
    assert report[0]["src"] == expected.src


def test_hash_controls_preserve_main_group_and_script_parts():
    assert pdf_writer._parse_code_fragment("C#-2#=P#-1") == ("C2", "P1", "")
    assert pdf_writer._parse_code_fragment("C#-2#=P#+1") == ("C2", "P", "1")
    assert pdf_writer._merge_fragment_codes(["C#-2#=P#-1"]) == "C2P1"
    rendered = pdf_writer._code_to_mathtext("C#-2#=P#-1")
    assert "C" in rendered and "P" in rendered
    assert "_{2}" in rendered and "P_{1}" in rendered
    assert pdf_writer._code_to_mathtext("C#-2#=P#+1").find("^{1}") >= 0


def test_arrow_and_greek_presentation_is_unchanged():
    assert pdf_writer._code_to_mathtext("→J↓2→x") == "$\\mathrm{J_{2}x}$"
    assert pdf_writer._code_to_mathtext("γ") == "γ"
    assert pdf_writer._code_to_mathtext("→C↓1→h↑↑4")
