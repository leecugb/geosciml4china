"""Structure-guided attribution candidate ranking tests."""
from geosciml4china.calibrate.auxchain import (
    direction_member_supported,
    select_structural_candidate,
    structural_candidate_rank,
)


def candidate(fid, form="a-b-a", support=3, span=500, distance=100):
    return {"fault_id": fid, "form": form, "direction_support_n": support,
            "span_m": span, "distance_m": distance}


def test_structure_then_direction_then_compactness_without_id_order():
    full = candidate("F090", form="a-b-a", support=2)
    single = candidate("F006", form="a-b", support=1)
    assert structural_candidate_rank(full["form"], 2, 500, 100) > \
        structural_candidate_rank("a-b", 1, 100, 50)
    best, tied = select_structural_candidate([single, full])
    assert best is full and tied == []

    strong = candidate("F006", support=3)
    weak = candidate("F090", support=2)
    best, _ = select_structural_candidate([weak, strong])
    assert best is strong

    compact = candidate("F006", span=400)
    wide = candidate("F090", span=800)
    best, _ = select_structural_candidate([wide, compact])
    assert best is compact


def test_exactly_tied_best_candidates_remain_ambiguous():
    first = candidate("F006")
    second = candidate("F090")
    best, tied = select_structural_candidate([first, second])
    assert best is None
    assert {x["fault_id"] for x in tied} == {"F006", "F090"}
    assert select_structural_candidate([]) == (None, [])


def test_direction_support_thresholds_match_candidate_metrics():
    assert direction_member_supported(1894, 45)
    assert not direction_member_supported(1894, 45.1)
    assert direction_member_supported(1281, 70)
    assert not direction_member_supported(1281, 69.9)
    assert not direction_member_supported(1281, None)


def test_production_attribution_does_not_read_adjudication_examples():
    from pathlib import Path
    import geosciml4china.calibrate.auxchain as module
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert "fault_triplet_adjudication_examples" not in source
    assert "fault_triplet_rulings" not in source
