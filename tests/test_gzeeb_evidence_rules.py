# -*- coding: utf-8 -*-
"""Pure regression tests for fault evidence atoms and graphic vote tiers."""
from geosciml4china.calibrate.graphics import GraphicEvidence
from geosciml4china.calibrate.gzeeb import (
    broad_kin_compatible,
    burial_cover_weight,
    close_activity_axes,
    cover_boundary_metrics,
    enforce_activity_linestyle_gate,
    graphic_vote_weight,
    segment_hook_sense,
)


def test_broad_category_accepts_kinematic_refinement_without_conflict():
    """2026-11-18 用户裁定：边界断裂与逆断层并不冲突（属性补充非矛盾）。"""
    for refined in ("逆断层", "推覆体边界", "正断层", "走滑断层",
                    "左型走滑断层", "右型走滑断层", "复合断层",
                    "推测断层", "活动断层"):
        assert broad_kin_compatible("边界断裂", refined), refined
    # 一般断层兼容一切（2026-10-04 裁定；本幅标签「断层」同义落地）
    assert broad_kin_compatible("断层泛称", "逆断层")
    assert broad_kin_compatible("断层", "推覆体边界")
    assert broad_kin_compatible("断层泛称", None)
    # 区域性大断裂（二级断裂）同边界断裂（一级）相容（2026-11-18 分级评估）
    assert broad_kin_compatible("区域性大断裂", "推覆体边界")
    assert broad_kin_compatible("区域性大断裂", "逆断层")
    # 复活断层=构造历史/活动性轴，不约束运动学几何性质（2026-11-20 裁定）
    for refined in ("逆断层", "正断层", "推覆体边界", "左型走滑断层", "右型走滑断层"):
        assert broad_kin_compatible("复活断层", refined), refined
    assert not broad_kin_compatible("逆断层", "正断层")
    assert not broad_kin_compatible("边界断裂", "断层")
    assert not broad_kin_compatible("边界断裂", None)


def test_graphic_weight_requires_guard_for_top_tier():
    guarded = GraphicEvidence(domain="fault", status="resolved",
                              semantic="逆断层", guard="sha256")
    unguarded = GraphicEvidence(domain="fault", status="resolved",
                                semantic="逆断层")
    mismatch = GraphicEvidence(domain="fault", status="signature_mismatch",
                               semantic="逆断层")
    assert graphic_vote_weight(guarded, "decoded") == 3
    assert graphic_vote_weight(unguarded, "decoded") == 2
    assert graphic_vote_weight(None, "legacy") == 2
    assert graphic_vote_weight(unguarded, "legacy_fallback") == 2
    assert graphic_vote_weight(mismatch, "") == 0


def test_burial_signature_and_cover_share_one_evidence_atom():
    base = dict(q_fraction=0.0, cover_fraction=0.8, q_min=0.9)
    assert burial_cover_weight(signature_hit=False, boundary_hit=False, **base) == 2
    assert burial_cover_weight(signature_hit=True, boundary_hit=False, **base) == 0
    assert burial_cover_weight(signature_hit=False, boundary_hit=True, **base) == 0
    assert burial_cover_weight(signature_hit=False, boundary_hit=False,
                               q_fraction=0.95, cover_fraction=1.0, q_min=0.9) == 3
    assert burial_cover_weight(signature_hit=False, boundary_hit=False,
                               q_fraction=0.0, cover_fraction=0.1,
                               q_min=0.9, near_edge=True) == 1


def test_point_contact_is_not_near_edge_evidence_but_shared_or_near_boundary_is():
    from shapely.geometry import LineString, Polygon
    cover = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    point = cover_boundary_metrics(LineString([(-1, -1), (0, 0)]), cover,
                                   100000.0, 100000.0)
    assert point["point_contact"] and point["shared_boundary_m"] == 0.0
    assert burial_cover_weight(signature_hit=False, boundary_hit=False,
                               q_fraction=0.0, cover_fraction=0.0, q_min=0.9,
                               near_edge=True, point_contact=point["point_contact"]) == 0

    shared = cover_boundary_metrics(LineString([(0, 0), (1, 0)]), cover,
                                    100000.0, 100000.0)
    assert not shared["point_contact"] and shared["shared_boundary_m"] == 100000.0
    assert burial_cover_weight(signature_hit=False, boundary_hit=False,
                               q_fraction=0.0, cover_fraction=0.0, q_min=0.9,
                               near_edge=True, point_contact=shared["point_contact"]) == 1

    near = cover_boundary_metrics(LineString([(0, 1.00001), (1, 1.00001)]), cover,
                                  100000.0, 100000.0)
    assert not near["point_contact"] and near["contact_type"] == ""
    assert 1.0 < near["distance_m"] < 2.0

    # A true interior measurement still wins even if its endpoint also touches.
    assert burial_cover_weight(signature_hit=False, boundary_hit=False,
                               q_fraction=0.95, cover_fraction=1.0, q_min=0.9,
                               near_edge=True, point_contact=True) == 3


def test_null_intersection_is_no_evidence_not_a_point_contact():
    from shapely.geometry import Polygon
    class NullIntersectionGeometry:
        is_empty = False
        def intersection(self, _boundary):
            return None
        def distance(self, _boundary):
            return 0.25
    cover = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    metrics = cover_boundary_metrics(NullIntersectionGeometry(), cover,
                                     100000.0, 100000.0)
    assert metrics["contact_type"] == ""
    assert metrics["shared_boundary_m"] == 0.0
    assert metrics["point_contact"] is False


def test_mixed_segment_hooks_do_not_vote():
    assert segment_hook_sense([{"sense": "左行"}, {"sense": "左行"}]) == ("左行", False)
    assert segment_hook_sense([{"sense": "右行"}]) == ("右行", False)
    assert segment_hook_sense([{"sense": "左行"}, {"sense": "右行"}]) == ("", True)
    assert segment_hook_sense([]) == ("", False)


def test_activity_requires_specific_linestyle_but_other_structure_is_not_erased():
    row = enforce_activity_linestyle_gate({
        "structural_type": "活动断层", "own_structural_type": "活动断层",
        "activity": "活动", "graphic_visual_family": "单实线",
        "evidence_semantic": "活动断层", "evidence_status": "resolved",
        "evidence_votes": "活动断层=3", "checks": "Q-地层边界重合 8032m",
        "verdict": "标定（活动先验）",
    })
    assert row["structural_type"] == "断层泛称"
    assert row["own_structural_type"] == "断层泛称"
    assert row["activity"] == "未评"
    assert row["evidence_semantic"] == ""
    assert row["evidence_status"] == "unresolved"
    assert row["activity_linestyle_gate"] is True
    assert row["evidence_votes"] == "活动断层=3"  # rejected evidence stays auditable
    assert "Q-地层边界重合" in row["checks"]

    supported = enforce_activity_linestyle_gate({
        "structural_type": "活动断层", "activity": "活动",
        "graphic_visual_family": "专用活动线形",
        "graphic_visual_status": "resolved",
        "graphic_visual_semantic": "活动断层表达",
    })
    assert supported["structural_type"] == "活动断层"
    unrelated = enforce_activity_linestyle_gate({
        "structural_type": "活动断层", "activity": "活动",
        "graphic_visual_family": "点-短线相间线",
        "graphic_visual_semantic": "脉动接触表达",
        "graphic_status": "not_registered",
    })
    assert unrelated["structural_type"] == "断层泛称"
    reverse = enforce_activity_linestyle_gate({
        "structural_type": "逆断层", "graphic_visual_family": "单实线",
    })
    assert reverse["structural_type"] == "逆断层"


def test_activity_structure_axes_close_without_overwriting_specific_structure():
    row = close_activity_axes({"structural_type": "活动断层", "activity": "未评"})
    assert row["activity"] == "活动"
    row = close_activity_axes({"structural_type": "断层泛称", "activity": "活动"})
    assert row["structural_type"] == "活动断层"
    row = close_activity_axes({"structural_type": "逆断层", "activity": "活动"})
    assert row["structural_type"] == "逆断层"
