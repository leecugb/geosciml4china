# -*- coding: utf-8 -*-
"""F03 regression: per-feature GML controlled-slot vs Lite verification.

Covers Contact.contactType, SDS.faultType, Foliation.foliationType and
Fold.profileType joined by stable feature identifier (never by row order or
label Counter). Nil/unknown and codebook fallback stay legal; unrecognized
legal controlled terms are compared verbatim without vocabulary KeyError.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest
from lxml import etree

from geosciml4china.convert import config
from geosciml4china.convert.emit import features
from geosciml4china.convert.lite.views import (
    contact_view,
    fold_view,
    sds_view,
    site_observation_view,
)
from geosciml4china.convert.model import AttitudeRec, ContactRec, FaultRec, FoldRec
from geosciml4china.convert import verify
from geosciml4china.convert.verify import contact_semantic_issues

GSMLB = "{http://www.opengis.net/gsml/4.1/GeoSciML-Basic}"
GML = "{http://www.opengis.net/gml/3.2}"
XLINK = "{http://www.w3.org/1999/xlink}"
CGI = "http://resource.geosciml.org/classifier/cgi"
FOLD_URI = "http://inspire.ec.europa.eu/codelist/FoldProfileTypeValue"
NIL = config.NIL_URI


def _contact_rec(ord_: int = 1, code: str = "04", term: str | None = "angular_unconformable_contact",
                 sem: str = "角度不整合") -> ContactRec:
    return ContactRec(
        src_id=ord_ - 1, code=code, sem_label=sem, verdict="标定通过",
        younger_side="left", decided=term is not None, contacttype_term=term,
        calibration_sem_label="整合接触",
        geometry={"type": "LineString", "coordinates": [[0, 0], [1, 0]]},
        ord=ord_,
    )


def _sds_rec(feature_id: str = "F085.1", term: str = "reverse_fault") -> FaultRec:
    return FaultRec(
        feature_id=feature_id, fault_id=feature_id.rsplit(".", 1)[0],
        fault_name="测试断层", gzeeb_eff="01", structural_type="逆断层",
        evidence_class="实测", faulttype_term=term,
        geometry={"type": "LineString", "coordinates": [[0, 0], [1, 0]]},
    )


def _fol_rec(ord_: int = 1, term: str | None = "bedding_fabric", host: str = "ηγO3") -> AttitudeRec:
    return AttitudeRec(
        src_id=ord_ - 1, gzbbga="202001", sem_type="地层产状",
        azimuth=30.0, dip=40.0, foliation_term=term, host_norm=host, ord=ord_,
        geometry={"type": "Point", "coordinates": [0, 0]},
    )


def _fold_rec(feature_id: str = "1", term: str = "anticline") -> FoldRec:
    return FoldRec(
        feature_id=feature_id, name="测试褶皱", gzce="02", profile_term=term,
        profile_uri=f"{FOLD_URI}/{term}" if term else "",
        geometry={"type": "LineString", "coordinates": [[0, 0], [1, 0]]},
    )


def _write_lite(tmp_path: Path, filename: str, records: list[tuple[str, dict]]) -> None:
    coll = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "id": fid, "properties": props,
             "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 0]]}}
            for fid, props in records
        ],
    }
    (tmp_path / filename).write_text(
        json.dumps(coll, ensure_ascii=False), encoding="utf-8")


def _doc(*elements) -> etree._Element:
    root = etree.Element("root")
    for el in elements:
        root.append(el)
    return root


def _set_href(el, slot: str, href: str) -> None:
    node = el.find(f"{GSMLB}{slot}")
    assert node is not None
    node.set(f"{XLINK}href", href)


# --- Contact: exact F03 reproduction -----------------------------------------


def test_contact_semantic_issues_catches_gml_contacttype_mutation(tmp_path):
    rec = _contact_rec()
    _write_lite(tmp_path, "contact_view.geojson", [(rec.uri, contact_view(rec))])
    contact = features.emit_contact(rec)
    # Prior defect: angular_unconformable_contact -> conformable_contact with
    # gml:description untouched passed contact_semantic_issues.
    _set_href(contact, "contactType", f"{CGI}/contacttype/conformable_contact")
    issues = contact_semantic_issues(_doc(contact), tmp_path)
    assert issues["gml_lite"], f"mutated GML contactType not caught: {issues}"
    assert any("c.04.1" in str(item) for item in issues["gml_lite"])


def test_controlled_slot_issues_reports_contact_mismatch_with_stable_id(tmp_path):
    rec = _contact_rec()
    _write_lite(tmp_path, "contact_view.geojson", [(rec.uri, contact_view(rec))])
    contact = features.emit_contact(rec)
    _set_href(contact, "contactType", f"{CGI}/contacttype/conformable_contact")
    report = verify.controlled_slot_issues(_doc(contact), tmp_path, domains=("Contact",))
    entry = report["Contact"]
    assert entry["checked"] == 1
    assert entry["mismatch"] == [{
        "id": "c.04.1",
        "identifier": rec.uri,
        "slot": "contactType",
        "gml": f"{CGI}/contacttype/conformable_contact",
        "lite": f"{CGI}/contacttype/angular_unconformable_contact",
    }]


def test_swapped_controlled_terms_between_features_are_caught_per_id(tmp_path):
    r1 = _sds_rec("F001.1", "reverse_fault")
    r2 = _sds_rec("F002.1", "normal_fault")
    _write_lite(tmp_path, "shear_displacement_structure_view.geojson", [
        (r1.uri, sds_view(r1)), (r2.uri, sds_view(r2)),
    ])
    s1, s2 = features.emit_sds(r1), features.emit_sds(r2)
    # Swap terms: aggregate Counter is unchanged, both features are wrong.
    _set_href(s1, "faultType", f"{CGI}/faulttype/normal_fault")
    _set_href(s2, "faultType", f"{CGI}/faulttype/reverse_fault")
    entry = verify.controlled_slot_issues(
        _doc(s1, s2), tmp_path, domains=("ShearDisplacementStructure",))["ShearDisplacementStructure"]
    assert entry["checked"] == 2
    assert {m["id"] for m in entry["mismatch"]} == {"sds.F001.1", "sds.F002.1"}


# --- Nil/unknown, codebook fallback, and unknown legal terms ------------------


def test_nil_unknown_and_codebook_fallback_remain_legal(tmp_path):
    c_nil = _contact_rec(1, term=None, sem="")
    s_nil = _sds_rec("F003.1", term="")
    f_nil = _fol_rec(1, term=None)
    fold_nil = _fold_rec("1", term="")
    fold_nil.profile_term = "pending"

    c_props = contact_view(c_nil)
    c_props.update(product_basis="codebook_fallback", evidence_status="review",
                   inheritance_conflict=True,
                   inheritance_conflict_reason="合成继承冲突保留")
    _write_lite(tmp_path, "contact_view.geojson", [(c_nil.uri, c_props)])
    _write_lite(tmp_path, "shear_displacement_structure_view.geojson", [(s_nil.uri, sds_view(s_nil))])
    _write_lite(tmp_path, "site_observation_view.geojson", [
        (f_nil.uri, site_observation_view(f_nil, None, None))])
    _write_lite(tmp_path, "fold_view.geojson", [(fold_nil.uri, fold_view(fold_nil))])

    doc = _doc(features.emit_contact(c_nil), features.emit_sds(s_nil),
               features.emit_foliation(f_nil), features.emit_fold(fold_nil, ""))
    report = verify.controlled_slot_issues(doc, tmp_path)
    assert verify.controlled_issue_count(report) == 0, report
    assert contact_semantic_issues(doc, tmp_path) == {
        "name_symbolizer": [], "structural_type": [], "gml_lite": []}


def test_unknown_legal_controlled_terms_never_crash_and_compare_exactly(tmp_path):
    custom_uri = f"{CGI}/contacttype/future_legal_contact_type"
    rec = _contact_rec(term=None, sem="未来合法接触")
    rec.decided = True
    props = contact_view(rec)
    props["contactType_uri"] = custom_uri
    props["contactType"] = "future legal contact type"
    _write_lite(tmp_path, "contact_view.geojson", [(rec.uri, props)])
    contact = features.emit_contact(rec)
    _set_href(contact, "contactType", custom_uri)

    ok = verify.controlled_slot_issues(_doc(contact), tmp_path, domains=("Contact",))["Contact"]
    assert verify.controlled_issue_count({"Contact": ok}) == 0

    _set_href(contact, "contactType", f"{CGI}/contacttype/another_unlisted_term")
    bad = verify.controlled_slot_issues(_doc(contact), tmp_path, domains=("Contact",))["Contact"]
    assert len(bad["mismatch"]) == 1
    assert bad["mismatch"][0]["gml"].endswith("/another_unlisted_term")
    assert bad["mismatch"][0]["lite"].endswith("/future_legal_contact_type")


def test_identifier_percent_encoding_is_normalized_for_join(tmp_path):
    rec = _fol_rec(host="ηγO3")
    view = site_observation_view(rec, None, None)
    # Lite identifier left unencoded while GML gml:identifier is percent-encoded.
    unencoded_uri = unquote(rec.uri)
    _write_lite(tmp_path, "site_observation_view.geojson", [(unencoded_uri, view)])
    entry = verify.controlled_slot_issues(
        _doc(features.emit_foliation(rec)), tmp_path, domains=("Foliation",))["Foliation"]
    assert entry["checked"] == 1
    assert verify.controlled_issue_count({"Foliation": entry}) == 0


# --- Foliation (incl. Lineation separation) and Fold --------------------------


def test_foliation_and_fold_mutations_are_caught_and_lineation_ignored(tmp_path):
    fol = _fol_rec(1, "bedding_fabric")
    fold = _fold_rec("1", "anticline")
    lin = AttitudeRec(
        src_id=9, gzbbga="", sem_type="褶皱枢纽产状", azimuth=120.0, dip=25.0,
        structure_kind="lineation", visual_family="fold_hinge_arc_arrow",
        host_norm="ηγO3", ord=2,
        geometry={"type": "Point", "coordinates": [1, 1]})
    _write_lite(tmp_path, "site_observation_view.geojson", [
        (fol.uri, site_observation_view(fol, None, None)),
        (lin.uri, site_observation_view(lin, None, None)),
    ])
    _write_lite(tmp_path, "fold_view.geojson", [(fold.uri, fold_view(fold))])

    fol_el = features.emit_foliation(fol)
    fold_el = features.emit_fold(fold, fold.profile_uri)
    _set_href(fol_el, "foliationType", f"{CGI}/foliationtype/schistosity")
    _set_href(fold_el, "profileType", f"{FOLD_URI}/syncline")

    doc = _doc(fol_el, features.emit_lineation(lin), fold_el)
    report = verify.controlled_slot_issues(doc, tmp_path, domains=("Foliation", "Fold"))
    assert [m["id"] for m in report["Foliation"]["mismatch"]] == ["fol.ηγO3.1"]
    assert [m["id"] for m in report["Fold"]["mismatch"]] == ["fold.1"]
    assert report["Foliation"]["missing_lite_feature"] == []
    assert report["Foliation"]["missing_gml_feature"] == []


def test_unknown_legal_fold_profile_term_is_compared_by_term(tmp_path):
    fold = _fold_rec("2", "custom_fold_profile")
    _write_lite(tmp_path, "fold_view.geojson", [(fold.uri, fold_view(fold))])
    ok = verify.controlled_slot_issues(
        _doc(features.emit_fold(fold, fold.profile_uri)), tmp_path, domains=("Fold",))["Fold"]
    assert verify.controlled_issue_count({"Fold": ok}) == 0


# --- Explicit missing reporting -----------------------------------------------


def test_missing_slots_features_and_views_are_reported_not_crashed(tmp_path):
    rec = _contact_rec(1)
    missing_lite = _contact_rec(2, code="01", term="conformable_contact", sem="整合接触")
    _write_lite(tmp_path, "contact_view.geojson", [(rec.uri, contact_view(rec))])
    c1 = features.emit_contact(rec)
    c2 = features.emit_contact(missing_lite)
    c1.remove(c1.find(f"{GSMLB}contactType"))

    entry = verify.controlled_slot_issues(_doc(c1, c2), tmp_path, domains=("Contact",))["Contact"]
    assert [m["id"] for m in entry["missing_gml_slot"]] == ["c.04.1"]
    assert [m["id"] for m in entry["missing_lite_feature"]] == ["c.01.2"]

    # Lite feature present but controlled URI key dropped.
    props = contact_view(rec)
    del props["contactType_uri"]
    _write_lite(tmp_path, "contact_view.geojson", [(rec.uri, props)])
    entry = verify.controlled_slot_issues(_doc(features.emit_contact(rec)), tmp_path, domains=("Contact",))["Contact"]
    assert [m["id"] for m in entry["missing_lite_slot"]] == ["c.04.1"]

    # Missing fold_view.geojson is reported as missing_view without raising.
    fold = _fold_rec("1", "anticline")
    fold_entry = verify.controlled_slot_issues(
        _doc(features.emit_fold(fold, fold.profile_uri)), tmp_path, domains=("Fold",))["Fold"]
    assert fold_entry["missing_view"] == ["fold_view.geojson"]
    assert fold_entry["missing_lite_feature"] == [{"id": "fold.1", "identifier": fold.uri, "slot": "profileType"}]


def test_lite_feature_is_reported_even_when_all_gml_features_are_missing(tmp_path):
    rec = _contact_rec(1)
    _write_lite(tmp_path, "contact_view.geojson", [(rec.uri, contact_view(rec))])
    entry = verify.controlled_slot_issues(
        _doc(), tmp_path, domains=("Contact",))["Contact"]
    assert entry["missing_gml_feature"] == [{
        "id": rec.uri.rsplit("/", 1)[-1], "identifier": rec.uri,
        "slot": "contactType",
    }]


def test_duplicate_lite_identifier_is_reported(tmp_path):
    rec = _contact_rec(1)
    _write_lite(tmp_path, "contact_view.geojson", [
        (rec.uri, contact_view(rec)), (rec.uri, contact_view(rec))])
    entry = verify.controlled_slot_issues(
        _doc(features.emit_contact(rec)), tmp_path, domains=("Contact",))["Contact"]
    assert entry["duplicate_id"] == [rec.uri]


# --- End-to-end verify.main() assertion integration (A08 / A28 / A11) ---------


@pytest.fixture(scope="module")
def td_products(tmp_path_factory):
    """Read-only copy of bundled td GML + Lite views for verify.main() runs.

    Native D:\\testdata is only read; all reports and mutated GML copies live in
    pytest tmp_path. Skips when the local td product tree is not materialized.
    """
    try:
        config.init_sheet("td")
    except (KeyError, ValueError) as exc:
        pytest.skip(f"td sheet is not registered in this public environment: {exc}")
    src_gml = Path(config.GML_OUT)
    src_lite = Path(config.LITE_OUT)
    if not src_gml.is_file() or not (src_lite / "contact_view.geojson").is_file():
        pytest.skip("td GML/Lite products not materialized on this machine")
    dst = tmp_path_factory.mktemp("f03_td_products")
    gml_copy = dst / src_gml.name
    shutil.copy2(src_gml, gml_copy)
    lite_copy = dst / "lite"
    shutil.copytree(src_lite, lite_copy)
    return gml_copy, lite_copy


def _run_verify_main(monkeypatch, gml_path: Path, lite_dir: Path, report_path: Path) -> int:
    monkeypatch.setattr(sys, "argv", [
        "g4c verify", "--sheet", "td",
        "--allow-legacy-missing-decision-store",
        "--gml", str(gml_path), "--lite-dir", str(lite_dir),
        "--report", str(report_path),
    ])
    return verify.main()


def _assertion_level(report_path: Path, cid: str) -> str:
    for line in report_path.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"| {cid} |"):
            return line.split("|")[2].strip()
    raise AssertionError(f"{cid} not found in {report_path}")


def _mutate_first_gml_slot(src: Path, dst: Path, tag: str, slot: str, new_href: str) -> None:
    tree = etree.parse(str(src))
    node = tree.find(f".//{GSMLB}{tag}/{GSMLB}{slot}")
    assert node is not None
    node.set(f"{XLINK}href", new_href)
    tree.write(str(dst), encoding="utf-8", xml_declaration=True)


def test_verify_main_passes_on_unmutated_td_copy(monkeypatch, tmp_path, td_products):
    gml_copy, lite_copy = td_products
    report = tmp_path / "verify.md"
    rc = _run_verify_main(monkeypatch, gml_copy, lite_copy, report)
    assert rc == 0
    for cid in ("A08", "A11", "A28"):
        assert _assertion_level(report, cid) == "PASS"


def test_verify_main_a08_fails_on_sds_faulttype_mutation(monkeypatch, tmp_path, td_products):
    gml_copy, lite_copy = td_products
    bad_gml = tmp_path / "bad_sds.gml"
    _mutate_first_gml_slot(gml_copy, bad_gml, "ShearDisplacementStructure",
                           "faultType", f"{CGI}/faulttype/normal_fault")
    report = tmp_path / "verify_sds.md"
    rc = _run_verify_main(monkeypatch, bad_gml, lite_copy, report)
    assert rc == 1
    assert _assertion_level(report, "A08") == "FAIL"


def test_verify_main_a28_fails_on_contact_and_foliation_mutation(monkeypatch, tmp_path, td_products):
    gml_copy, lite_copy = td_products
    for tag, slot, href, cid in (
        ("Contact", "contactType", f"{CGI}/contacttype/conformable_contact", "A28"),
        ("Foliation", "foliationType", f"{CGI}/foliationtype/schistosity", "A28"),
        ("Fold", "profileType", f"{FOLD_URI}/syncline", "A11"),
    ):
        bad_gml = tmp_path / f"bad_{tag}.gml"
        _mutate_first_gml_slot(gml_copy, bad_gml, tag, slot, href)
        report = tmp_path / f"verify_{tag}.md"
        rc = _run_verify_main(monkeypatch, bad_gml, lite_copy, report)
        assert rc == 1, f"{tag} controlled-term mutation did not fail verify"
        assert _assertion_level(report, cid) == "FAIL"
