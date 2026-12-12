"""GML/Lite provenance fields for codebook-inherited products."""
from geosciml4china.convert.lite.views import contact_view, sds_view
from geosciml4china.convert.model import ContactRec, FaultRec
from geosciml4china.convert.verify import review_product_issues


def _geometry():
    return {"type": "LineString", "coordinates": [[0.0, 0.0], [1.0, 0.0]]}


def test_contact_lite_exposes_inheritance_provenance():
    record = ContactRec(
        src_id=0, code="01", sem_label="整合接触", verdict="分歧未裁定",
        younger_side=None, geometry=_geometry(), decided=True,
        contacttype_term="conformable_contact", product_basis="codebook_fallback",
        evidence_status="review", codebook_sample_n=5,
        inheritance_conflict=True, inheritance_conflict_reason="角度不整合≠整合接触",
        decision_hash="a" * 64, note="product_basis=codebook_fallback")
    props = contact_view(record)
    assert props["contactType"] == "conformable contact"
    assert props["product_basis"] == "codebook_fallback"
    assert props["evidence_status"] == "review"
    assert props["codebook_sample_n"] == 5
    assert props["inheritance_conflict"] is True
    assert props["inheritance_conflict_reason"] == "角度不整合≠整合接触"
    assert props["decision_hash"] == "a" * 64
    assert "product_basis=codebook_fallback" in props["description"]


def test_fault_lite_exposes_inheritance_provenance():
    record = FaultRec(
        feature_id="F001.1", fault_id="F001", fault_name="", gzeeb_eff="05",
        structural_type="逆断层", evidence_class="实测",
        faulttype_term="reverse_fault", geometry=_geometry(),
        product_basis="codebook_fallback", evidence_status="unresolved",
        codebook_sample_n=5, inheritance_conflict=False, decision_hash="b" * 64)
    props = sds_view(record)
    assert props["faultType"] == "reverse fault"
    assert props["product_basis"] == "codebook_fallback"
    assert props["evidence_status"] == "unresolved"
    assert props["codebook_sample_n"] == 5
    assert props["inheritance_conflict"] is False
    assert props["decision_hash"] == "b" * 64


def test_review_codebook_inheritance_is_not_a_review_product_error():
    cb = {"decision_products": {"GZBD": {
        "1": {"status": "review", "semantic": "整合接触",
              "product_basis": "codebook_fallback"},
        "2": {"status": "review", "semantic": "角度不整合",
              "product_basis": "segment_evidence"},
    }}}
    assert review_product_issues(cb) == ["GZBD:2"]
