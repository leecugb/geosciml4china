"""Research-grade operational and independent-gold evaluation of decisions.

Operational rates describe what the pipeline did.  They are not geological
accuracy.  Accuracy is defined only against independent, concrete gold labels
that were not used to construct rules or adjudication overlays.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from typing import Any

DecisionKey = tuple[str, int]
Record = Mapping[str, Any] | Any


def _value(record: Record, name: str, default=None):
    if isinstance(record, Mapping):
        return record.get(name, default)
    return getattr(record, name, default)


def _key(record: Record) -> DecisionKey:
    return str(_value(record, "domain")), int(_value(record, "feature_id"))


def _semantic(record: Record) -> str:
    return str(_value(record, "semantic", "") or "").strip()


def is_final_resolved(record: Record) -> bool:
    """Whether a record is a concrete, non-review final prediction.

    A semantic string attached to a review/unresolved record is not counted as
    reliable automatic coverage.  This prevents pending suggestions from being
    scored as if they were final model output.
    """
    return bool(_semantic(record)
                and str(_value(record, "status", "")) == "resolved"
                and not bool(_value(record, "review_required", True)))


def operational_metrics(records: Iterable[Record]) -> dict[str, Any]:
    """Return run/provenance metrics without claiming geological correctness."""
    materialized = list(records)
    keys = [_key(r) for r in materialized]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate decision keys")
    total = len(materialized)
    final = sum(is_final_resolved(r) for r in materialized)
    human = sum(str(_value(r, "source", "")) == "human_ruling" for r in materialized)
    self_support = sum(str(_value(r, "source", "")) == "self_support" for r in materialized)
    evidence = sum(bool(_value(r, "evidence_refs", ())) for r in materialized)
    conflicts = sum(bool(_value(r, "conflict_refs", ())) for r in materialized)

    def rate(value: int) -> float | None:
        return value / total if total else None

    return {
        "metric_type": "operational_not_geological_accuracy",
        "total": total,
        "final_resolved": final,
        "not_final_or_abstained": total - final,
        "semantic_present": sum(bool(_semantic(r)) for r in materialized),
        "status_counts": dict(Counter(str(_value(r, "status", "")) for r in materialized)),
        "source_counts": dict(Counter(str(_value(r, "source", "")) for r in materialized)),
        "relation_counts": dict(Counter(str(_value(r, "relation", "")) for r in materialized)),
        "human_ruling": human,
        "self_support": self_support,
        "evidence_refs_present": evidence,
        "conflict_refs_present": conflicts,
        "final_resolution_rate": rate(final),
        "human_ruling_rate": rate(human),
        "self_support_rate": rate(self_support),
        "evidence_ref_coverage": rate(evidence),
        "conflict_ref_record_rate": rate(conflicts),
    }


def operational_metrics_by_domain(records: Iterable[Record]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Record]] = {}
    for record in records:
        grouped.setdefault(str(_value(record, "domain")), []).append(record)
    return {domain: operational_metrics(items) for domain, items in sorted(grouped.items())}


def _index_unique(records: Iterable[Record], *, label: str) -> dict[DecisionKey, Record]:
    result = {}
    for record in records:
        key = _key(record)
        if key in result:
            raise ValueError(f"duplicate {label} key {key}")
        result[key] = record
    return result


def evaluate_selective_semantics(
        records: Iterable[Record], gold: Mapping[DecisionKey, str], *,
        eligible: Callable[[Record], bool] | None = None,
        normalizer: Callable[[str], str] | None = None) -> dict[str, Any]:
    """Score concrete predictions and abstention against independent gold.

    ``gold`` contains only concrete reference semantics.  Empty labels are
    rejected rather than silently treated as correct unknowns.  Every gold key
    must have exactly one decision.  ``eligible`` can restrict an experiment,
    for example to non-human decisions; excluded records are outside the
    evaluation cohort, not silently converted into correct answers.
    """
    normalize = normalizer or (lambda value: str(value).strip())
    decision_map = _index_unique(records, label="decision")
    clean_gold: dict[DecisionKey, str] = {}
    for raw_key, raw_label in gold.items():
        if not isinstance(raw_key, tuple) or len(raw_key) != 2:
            raise ValueError(f"invalid gold key {raw_key!r}")
        key = (str(raw_key[0]), int(raw_key[1]))
        if key in clean_gold:
            raise ValueError(f"duplicate gold key {key}")
        label = normalize(str(raw_label or ""))
        if not label:
            raise ValueError(f"empty concrete gold label at {key}")
        if key not in decision_map:
            raise ValueError(f"gold key has no decision {key}")
        record = decision_map[key]
        if eligible is not None and not eligible(record):
            continue
        clean_gold[key] = label

    correct = incorrect = review_or_unresolved = 0
    confusion: Counter[tuple[str, str]] = Counter()
    per_record = []
    for key, reference in sorted(clean_gold.items()):
        record = decision_map[key]
        final = is_final_resolved(record)
        prediction = normalize(_semantic(record)) if final else "__ABSTAIN__"
        if not final:
            review_or_unresolved += 1
            outcome = "abstained"
        elif prediction == reference:
            correct += 1
            outcome = "correct"
        else:
            incorrect += 1
            outcome = "incorrect"
        confusion[(reference, prediction)] += 1
        per_record.append({
            "domain": key[0], "feature_id": key[1], "gold": reference,
            "prediction": prediction, "outcome": outcome,
            "source": str(_value(record, "source", "")),
            "status": str(_value(record, "status", "")),
        })
    total = len(clean_gold)
    resolved = correct + incorrect

    def divide(numerator: int, denominator: int) -> float | None:
        return numerator / denominator if denominator else None

    return {
        "metric_type": "independent_gold_selective_semantic_evaluation",
        "gold_total": total,
        "resolved_gold": resolved,
        "correct": correct,
        "incorrect": incorrect,
        "abstained_or_review": review_or_unresolved,
        "coverage": divide(resolved, total),
        "selective_risk": divide(incorrect, resolved),
        "resolved_precision": divide(correct, resolved),
        "abstention_rate": divide(review_or_unresolved, total),
        "all_gold_exact_match_with_abstention_penalized": divide(correct, total),
        "confusion": [
            {"gold": gold_label, "prediction": prediction, "count": count}
            for (gold_label, prediction), count in sorted(confusion.items())
        ],
        "records": per_record,
        "independent_gold_required": True,
        "human_ruling_labels_must_not_be_reused_as_test_gold": True,
    }


def decision_changes(before: Iterable[Record], after: Iterable[Record], *,
                     fields: tuple[str, ...] = (
                         "semantic", "status", "source", "relation",
                         "review_required", "decision_hash")) -> list[dict[str, Any]]:
    """Return an auditable before/after diff for an ablation or rule change."""
    left = _index_unique(before, label="before decision")
    right = _index_unique(after, label="after decision")
    if set(left) != set(right):
        missing_after = sorted(set(left) - set(right))
        missing_before = sorted(set(right) - set(left))
        raise ValueError(f"decision cohort mismatch, missing_after={missing_after}, "
                         f"missing_before={missing_before}")
    changes = []
    for key in sorted(left):
        differences = {field: {"before": _value(left[key], field),
                               "after": _value(right[key], field)}
                       for field in fields
                       if _value(left[key], field) != _value(right[key], field)}
        if differences:
            changes.append({"domain": key[0], "feature_id": key[1], "changes": differences})
    return changes
