"""Human fault-triplet combination ruling tests."""
import json

import pandas as pd

from geosciml4china.convert.verify import audit_triplet_rulings


def _inputs(tmp_path, *, form="a-b-a", direction="通过", verdict="任意既有判别"):
    triplets = pd.DataFrame([{
        "fault_id": "F096", "a1894": "1765", "a1281": "1798/1797",
        "form": form, "direction_check": direction, "verdict": verdict,
    }])
    triplet_path = tmp_path / "triplets.csv"
    triplets.to_csv(triplet_path, index=False)
    ruling = {
        "schema": "geosciml4china/fault-triplet-adjudication-examples/v1",
        "sheet": "jwdcheck",
        "rulings": [{
            "fault_id": "F096", "b": 1765, "a": [1797, 1798],
            "form": "a-b-a", "adjudication_status": "accepted",
        }],
    }
    ruling_path = tmp_path / "rulings.json"
    ruling_path.write_text(json.dumps(ruling), encoding="utf-8")
    return ruling_path, triplet_path


def test_human_ruling_accepts_unordered_members_without_prescribing_verdict(tmp_path):
    ruling, triplets = _inputs(tmp_path, verdict="逆断层产状点")
    count, issues = audit_triplet_rulings(ruling, triplets, "jwdcheck")
    assert count == 1
    assert issues == []


def test_human_ruling_fails_closed_when_automatic_group_changes(tmp_path):
    ruling, triplets = _inputs(tmp_path, form="a-b")
    count, issues = audit_triplet_rulings(ruling, triplets, "jwdcheck")
    assert count == 1
    assert any("form=a-b" in issue for issue in issues)


def test_human_ruling_does_not_bypass_shared_direction_guard(tmp_path):
    ruling, triplets = _inputs(tmp_path, direction="")
    _, issues = audit_triplet_rulings(ruling, triplets, "jwdcheck")
    assert any("direction_check" in issue for issue in issues)
