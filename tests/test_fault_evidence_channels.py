# -*- coding: utf-8 -*-
"""Fault hook-head, attitude-point and name semantic evidence contracts."""
from geosciml4china.calibrate.auxchain import (
    hook_head_movement_sense, triplet_strength_note)
from geosciml4china.calibrate.gzeeb import (
    add_aux_semantic_vote, fault_name_semantic_relation, name_sem,
    structural_self_support_branch, triplet_aux_vote_weights)


def test_hook_head_direction_and_host_block_determine_slip_sense():
    # East-trending fault: left=north (+1), right=south (-1).  The two
    # opposite-side hooks of a left-lateral pair point in opposite directions.
    assert hook_head_movement_sense(270, 90, 1) == "左行"
    assert hook_head_movement_sense(90, 90, -1) == "左行"
    assert hook_head_movement_sense(90, 90, 1) == "右行"
    assert hook_head_movement_sense(270, 90, -1) == "右行"
    # Digitising the fault in the opposite direction also reverses side and
    # along-strike direction, so the geological sense remains invariant.
    assert hook_head_movement_sense(270, 270, -1) == "左行"
    assert hook_head_movement_sense(90, 270, 1) == "左行"
    assert hook_head_movement_sense(0, 90, 1) == ""  # no along-fault component
    assert hook_head_movement_sense(90, 90, 0) == ""
    assert hook_head_movement_sense(None, 90, 1) == ""


def test_fault_name_semantics_validate_even_when_code_semantics_exist():
    assert name_sem("F48") == ""
    assert name_sem("刀峰山逆冲推覆断层") == "推覆体边界"
    assert fault_name_semantic_relation("某逆冲断层", "逆断层") == "equivalent"
    assert fault_name_semantic_relation("某走滑断层", "左型走滑断层") == \
        "compatible_refinement"
    assert fault_name_semantic_relation("某正断层", "逆断层") == "distinct"
    assert fault_name_semantic_relation("F48", "区域性大断裂") == ""


def test_reactivated_and_active_specific_verification_branches_are_reachable():
    assert structural_self_support_branch("复活断层") == "reactivated_verification"
    assert structural_self_support_branch("活动断层") == "active_verification"
    assert structural_self_support_branch("推覆体边界") == "nappe_verification"
    assert structural_self_support_branch("断层") == "nappe_discovery"
    assert structural_self_support_branch("区域性大断裂") == "nappe_discovery"
    assert structural_self_support_branch("逆断层") == "none"
    assert structural_self_support_branch("左型走滑断层") == "none"


def test_triplet_weak_member_notes_and_entity_vote_weights_are_real():
    note = triplet_strength_note("", ["unique_support", "unsupported"])
    assert "unsupported降信" in note
    note = triplet_strength_note(note, ["ambiguous", "unsupported"])
    assert "ambiguous降信" in note and note.count("unsupported降信") == 1
    rows = [
        {"fault_id": "Fweak", "gzeeb_check": "a 归属歧义降信"},
        {"fault_id": "Fmixed", "gzeeb_check": "成员方向unsupported降信"},
        {"fault_id": "Fmixed", "gzeeb_check": "独立强组合"},
        {"fault_id": "Fstrong", "gzeeb_check": "互证"},
    ]
    assert triplet_aux_vote_weights(rows) == {"Fweak": 1.0, "Fmixed": 2.0,
                                               "Fstrong": 2.0}


def test_aux_ablation_blocks_both_normal_and_reverse_votes():
    from collections import defaultdict
    for verdict, semantic in (("正断层产状点", "正断层"),
                              ("逆断层产状点", "逆断层")):
        votes, aux = defaultdict(float), defaultdict(float)
        add_aux_semantic_vote(verdict, 2, votes, aux, ablated=True)
        assert not votes and not aux
        add_aux_semantic_vote(verdict, 1, votes, aux)
        assert votes[semantic] == 1 and aux[semantic] == 1
