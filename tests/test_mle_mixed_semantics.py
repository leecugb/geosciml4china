"""Below-half MLE pluralities must not become specific native-code labels."""
import json

from geosciml4china.calibrate.codebook import (
    _fit_gzbd_from_decisions, _fit_gzeeb_from_decisions)
from geosciml4china.calibrate.decisions import (
    DecisionRecord, _sha, decision_store_path)


def _write(root, key, domain, semantics):
    records = [DecisionRecord(
        domain=domain, feature_id=idx, native_code="01", calibrated_code="01",
        semantic=semantic, status="resolved", source="self_support",
        relation="self_support_context", review_required=False,
        evidence_refs=(f"synthetic#{idx}",)).with_hash()
        for idx, semantic in enumerate(semantics)]
    payload = {"schema": "geosciml4china/decision-store/v2", "sheet": key,
               "decisions": [r.to_dict() for r in records]}
    payload["store_sha256"] = _sha(payload["decisions"])
    decision_store_path(root, key).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return records


def test_gzeeb_below_half_plurality_is_mixed_not_specific_label(tmp_path):
    records = _write(tmp_path, "mixed_fault", "GZEEB",
                     ["逆断层", "逆断层", "左型走滑断层", "右型走滑断层", "推测断层"])
    codes = {"GZEEB": {}}
    _fit_gzeeb_from_decisions(codes, tmp_path, "mixed_fault")
    entry = codes["GZEEB"]["01"]
    assert entry["semantic"] == ""
    assert entry["source"] == "MLE多义"
    assert entry["mle_mixed"] is True and entry["mle_tie"] is False
    assert entry["mle_top_share"] == 0.4
    assert entry["segs"] == 5 and entry["native_total"] == 5
    assert "逆断层×2" in entry["label_distribution"]
    assert records[0].semantic == "逆断层"  # segment decisions are not flattened


def test_gzbd_below_half_plurality_is_mixed_not_specific_label(tmp_path):
    _write(tmp_path, "mixed_contact", "GZBD",
           ["整合接触", "整合接触", "第四系界线", "侵入接触", "角度不整合"])
    codes = {"GZBD": {}}
    _fit_gzbd_from_decisions(codes, tmp_path, "mixed_contact")
    entry = codes["GZBD"]["01"]
    assert entry["semantic"] == ""
    assert entry["source"] == "MLE多义"
    assert entry["mle_mixed"] is True and entry["mle_tie"] is False
    assert entry["mle_top_share"] == 0.4
    assert "整合接触×2" in entry["label_distribution"]
