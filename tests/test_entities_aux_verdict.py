# -*- coding: utf-8 -*-
"""Entity-level auxiliary-attitude aggregation regressions."""
from geosciml4china.calibrate.entities import aggregate_aux_verdict


def test_mixed_normal_reverse_aux_verdict_is_pending_not_first_wins():
    values = ["逆断层产状点", "正断层产状点", "逆断层产状点"]
    assert aggregate_aux_verdict(values) == "混合判别（交检核）"
    assert aggregate_aux_verdict(list(reversed(values))) == "混合判别（交检核）"


def test_aux_verdict_aggregation_collapses_consensus_and_handles_empty():
    assert aggregate_aux_verdict(["正断层产状点", "正断层产状点"]) == "正断层产状点"
    assert aggregate_aux_verdict([]) == ""
    assert aggregate_aux_verdict([None, "nan", ""]) == ""
    assert aggregate_aux_verdict(["存疑", "存疑"]) == "存疑"
