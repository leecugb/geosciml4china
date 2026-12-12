"""Late spatial/adjudicated combinations share the final direction gate."""
from geosciml4china.calibrate.auxchain import apply_triplet_direction_gate


def _spatial_row():
    return {
        "fault_id": "F017", "src": "spatial_nearest_ext",
        "a1281": "1042", "a1894": 1041, "form": "a-b",
        "verdict": "逆断层产状点", "gzeeb_check": "",
    }


def test_late_spatial_combination_receives_direction_check_and_idempotent_note():
    rows = [_spatial_row()]
    review = []
    metrics = {1041: {"F017": 0.883}, 1042: {"F017": 87.651}}
    statuses = {1041: "unique_support", 1042: "ambiguous"}
    passed = apply_triplet_direction_gate(rows, metrics, statuses, review,
                                          stage="最终出站复核")
    assert len(passed) == 1 and review == []
    assert passed[0]["direction_check"] == "通过"
    assert passed[0]["gzeeb_check"] == "成员方向ambiguous降信"
    passed = apply_triplet_direction_gate(passed, metrics, statuses, review,
                                          stage="最终出站复核")
    assert passed[0]["gzeeb_check"].count("ambiguous降信") == 1


def test_late_spatial_combination_cannot_bypass_reverse_side_arrow_guard():
    row = _spatial_row()
    row["direction_check"] = "通过"  # pre-filled text must not bypass rechecking
    review = []
    passed = apply_triplet_direction_gate(
        [row], {1041: {"F017": 170.0}, 1042: {"F017": 87.651}},
        {1041: "unsupported", 1042: "unique_support"}, review,
        stage="最终出站复核")
    assert passed == []
    assert len(review) == 1
    assert "最终出站复核" in review[0]["note"]
    assert "1041" in review[0]["note"]


def test_late_spatial_combination_cannot_bypass_near_parallel_tick_guard():
    review = []
    passed = apply_triplet_direction_gate(
        [_spatial_row()], {1041: {"F017": 0.883}, 1042: {"F017": 30.0}},
        {1041: "unique_support", 1042: "unsupported"}, review,
        stage="最终出站复核")
    assert passed == []
    assert len(review) == 1 and "1042" in review[0]["note"]
