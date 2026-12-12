"""MLE plurality size must not masquerade as a stable native-code meaning."""
from geosciml4china.calibrate.codebook import _mle_quality


def test_below_half_plurality_is_explicitly_mixed_not_strong_evidence():
    confidence, share, mixed = _mle_quality(True, 109, 41)
    assert share == 0.376147 and mixed is True
    assert confidence.startswith("多义(已决109段·38%")
    assert "不足半数" in confidence and "强证" not in confidence


def test_clear_majority_reports_conditional_frequency_not_accuracy():
    confidence, share, mixed = _mle_quality(True, 20, 20)
    assert share == 1.0 and mixed is False
    assert confidence == "已决条件频率(20段·100%)"


def test_single_segment_is_thin_evidence_even_when_unanimous():
    confidence, share, mixed = _mle_quality(True, 1, 1)
    assert share == 1.0 and mixed is False
    assert confidence.startswith("已决薄样本(1段·100%")
    assert "已决样本<10" in confidence


def test_tie_is_unresolved_not_mixed_plurality():
    confidence, share, mixed = _mle_quality(False, 2, 1)
    assert share == 0.5 and mixed is False
    assert "未决" in confidence
