"""Mechanical graphic-evidence census, including low-frequency code coverage.

This module aggregates calibration CSVs only.  It never decodes libraries or
infers geological semantics, so census generation cannot change the evidence
epoch it describes.
"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path

import pandas as pd

from ..sheets import get_sheet, list_sheets
from .codebook import _norm_code

SCHEMA = "geosciml4china/graphic-census/v1"


def _read_csv(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pd.read_csv(path, dtype=str, encoding="gb18030")


def _values(series: pd.Series) -> list[str]:
    return sorted({str(v).strip() for v in series.dropna()
                   if str(v).strip() and str(v).lower() != "nan"})


def _domain_census(path: Path, code_column: str, low_frequency: int,
                   root: Path) -> dict:
    relative = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    if not path.exists():
        return {"path": relative, "available": False,
                "warning": "标定 CSV 缺席；图形证据不可评价"}
    frame = _read_csv(path)
    if code_column not in frame.columns:
        candidates = [code_column, "GZBD原码", "GZBD", "GZBD_eff"]
        actual = next((c for c in candidates if c in frame.columns), None)
        if actual is None:
            return {"path": relative, "available": False,
                    "warning": f"缺少编码列 {code_column}；图形证据不可评价"}
        code_column = actual
    warning = None
    if "graphic_status" not in frame.columns:
        warning = "pre-integration CSV：graphic_status 缺席，全部按 not_evaluated"
        frame = frame.copy()
        frame["graphic_status"] = "not_evaluated"

    work = frame.copy()
    work["_code"] = work[code_column].map(_norm_code)
    work["_status"] = work["graphic_status"].fillna("not_evaluated").map(
        lambda v: str(v).strip() or "not_evaluated")
    work["_semantic"] = work.get("graphic_semantic", pd.Series("", index=work.index)).fillna("")
    work["_decisive"] = ((work["_status"] == "resolved")
                         & (work["_semantic"].map(str).str.strip() != ""))
    status_counts = {str(k): int(v) for k, v in
                     work["_status"].value_counts().sort_index().items()}
    invalid = work[(work["_status"] == "resolved") & ~work["_decisive"]]
    rows = []
    for code, group in work.groupby("_code", dropna=False):
        statuses = {str(k): int(v) for k, v in
                    group["_status"].value_counts().sort_index().items()}
        rows.append({
            "code": code,
            "features": int(len(group)),
            "decisive": int(group["_decisive"].sum()),
            "ambiguous": int((group["_status"] == "ambiguous").sum()),
            "status_counts": statuses,
            "refs": _values(group["graphic_ref"]) if "graphic_ref" in group else [],
            "lib_ids": _values(group["graphic_lib_id"]) if "graphic_lib_id" in group else [],
            "variants": _values(group["graphic_variant"]) if "graphic_variant" in group else [],
        })
    low = [row for row in rows if row["features"] <= low_frequency]
    low_features = sum(row["features"] for row in low)
    low_decisive = sum(row["decisive"] for row in low)
    return {
        "path": relative,
        "available": True,
        "code_column": code_column,
        "warning": warning,
        "total": int(len(work)),
        "status_counts": status_counts,
        "decisive": int(work["_decisive"].sum()),
        "invalid_resolved": int(len(invalid)),
        "codes": sorted(rows, key=lambda row: (row["features"], row["code"])),
        "low_frequency": {
            "threshold_features": low_frequency,
            "code_count": len(low),
            "features": low_features,
            "decisive": low_decisive,
            "ambiguous": sum(row["ambiguous"] for row in low),
            "decisive_coverage": (low_decisive / low_features if low_features else None),
            "codes": low,
        },
    }


def build_graphic_census(sheet_key: str, *, low_frequency: int = 5) -> dict:
    """Write and return a sheet's mechanical graphic-evidence census."""
    if not 1 <= int(low_frequency) <= 100:
        raise ValueError("low_frequency must be within [1, 100]")
    sh = get_sheet(sheet_key)
    root = sh.root
    sh.out_dir.mkdir(parents=True, exist_ok=True)
    domains = {
        "attitude": (root / "_attitude_calibration.csv", "GZBBGA"),
        "contact": (root / "_gzbd_semantic_interpretation.csv", "GZBD原码"),
        "fault": (root / f"_gzeeb_calibration_{sheet_key}.csv", "GZEEB"),
    }
    doc = {
        "graphic_census": SCHEMA,
        "sheet": sheet_key,
        "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "aggregation": "calibration CSV only; no library decode and no semantic inference",
        "domains": {
            name: _domain_census(path, code_column, int(low_frequency), root)
            for name, (path, code_column) in domains.items()
        },
    }
    out = sh.out_dir / "graphic_census.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def summary(doc: dict) -> str:
    lines = [f"graphic census {doc['sheet']}（{doc['graphic_census']}）"]
    for name, domain in doc["domains"].items():
        low = domain.get("low_frequency") or {}
        coverage = low.get("decisive_coverage")
        coverage_text = "n/a" if coverage is None else f"{coverage:.1%}"
        lines.append(
            f"  {name}: total={domain.get('total', 0)} decisive={domain.get('decisive', 0)} "
            f"low-frequency codes={low.get('code_count', 0)} features={low.get('features', 0)} "
            f"coverage={coverage_text}"
            + (f"；{domain['warning']}" if domain.get("warning") else ""))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(prog="g4c census")
    parser.add_argument("--sheet", choices=[s.key for s in list_sheets()], required=True)
    parser.add_argument("--low-frequency", type=int, default=5)
    args = parser.parse_args()
    doc = build_graphic_census(args.sheet, low_frequency=args.low_frequency)
    print(summary(doc))
    print(f"已写出: {get_sheet(args.sheet).out_dir / 'graphic_census.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
