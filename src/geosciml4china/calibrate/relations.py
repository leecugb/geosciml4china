"""Lightweight semantic relations shared by calibration and visual fusion.

Equality, compatibility and contradiction are different relations.  In
particular, a broad structural category may carry a kinematic refinement
without creating a conflict.  This module deliberately has no geological
calibration imports so every decision layer can use the same declaration.
"""
from __future__ import annotations

from typing import Any

# Broad structural category -> admissible refinements.  None means every
# refinement is accepted.  These are user-adjudicated geological relations,
# not statistical co-occurrences learned from the current sheet.
_BROAD_KIN_OK: dict[str, set[str] | None] = {
    "断层泛称": None,
    "断层": None,
    "边界断裂": {
        "逆断层", "正断层", "推覆体边界", "走滑断层",
        "左型走滑断层", "右型走滑断层", "复合断层",
        "推测断层", "活动断层",
    },
    "区域性大断裂": {
        "逆断层", "正断层", "推覆体边界", "走滑断层",
        "左型走滑断层", "右型走滑断层", "复合断层",
        "推测断层", "活动断层",
    },
    # 2026-11-20 用户裁定：复活断层属构造历史/活动性轴，不指示运动学
    # 几何性质；不得据此否决正/逆产状、推覆或走滑等段级细化。
    "复活断层": None,
}


def broad_kin_compatible(code_sem: str, seg_sem: Any) -> bool:
    """Whether ``seg_sem`` is an admitted refinement of ``code_sem``.

    Unregistered categories return False.  False alone does not prove a
    geological contradiction; callers must retain the distinction between
    distinct and contradicted.
    """
    if code_sem not in _BROAD_KIN_OK:
        return False
    admitted = _BROAD_KIN_OK[code_sem]
    if admitted is None:
        return True
    return isinstance(seg_sem, str) and seg_sem in admitted


def semantic_relation(left: Any, right: Any, *, domain: str = "") -> str:
    """Return ``unspecified/equivalent/compatible_refinement/distinct``.

    ``distinct`` is intentionally not named ``contradictory``: an explicit
    geological or spatial rule is required before registering a contradiction.
    Compatibility is symmetric here because either side may be the broad
    category and the other its refinement.  Broad kinematic compatibility is
    defined only in the fault domain; ``断层`` must never become compatible
    with a contact or attitude label merely because its refinement set is open.
    """
    a = str(left or "").strip()
    b = str(right or "").strip()
    if not a or not b:
        return "unspecified"
    if a == b:
        return "equivalent"
    if domain == "fault" and (broad_kin_compatible(a, b)
                              or broad_kin_compatible(b, a)):
        return "compatible_refinement"
    return "distinct"


__all__ = ["broad_kin_compatible", "semantic_relation"]
