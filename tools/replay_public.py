#!/usr/bin/env python
"""Run the self-contained public 11-layer pipeline twice and compare products."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path

from geosciml4china import pipeline
from geosciml4china.testing.pipeline import register_synthetic_sheet
from geosciml4china.testing.synthetic_sheet import (
    generate_synthetic_sheet, native_hashes,
)

CORE_CSV_SUFFIXES = (
    "_gzbd_calibration_report.csv", "_attitude_calibration.csv",
    "_fold_calibration.csv", "_inferred_fault_calibration.csv",
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _codebook_semantics(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {key: doc.get(key) for key in (
        "codes", "decision_products", "fold_products", "sheet",
    )}


def run_one(key: str, root: Path, *, native_source: Path | None = None) -> dict:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError(f"public run root must be empty: {root}")
    if native_source is None:
        before = generate_synthetic_sheet(root)
    else:
        for path in Path(native_source).iterdir():
            if path.is_file() and path.suffix.upper() in (".WT", ".WL", ".WP"):
                shutil.copy2(path, root / path.name)
        before = native_hashes(root)
    variable = f"G4C_ROOT_{key.upper()}"
    previous = os.environ.get(variable)
    os.environ[variable] = str(root)
    try:
        sheet = register_synthetic_sheet(key, root)
        first = pipeline.run_pipeline(key, check_only=True, accept_portrait=True)
        if first != 0:
            raise RuntimeError(f"public first portrait run failed for {key}: {first}")
        register_synthetic_sheet(key, root)
        strict = pipeline.run_pipeline(key, check_only=True)
        if strict != 0:
            raise RuntimeError(f"public strict run failed for {key}: {strict}")
        after = native_hashes(root)
        if before != after:
            raise RuntimeError(f"native inputs changed for {key}")
        store_path = root / f"decisions_{key}.json"
        store = json.loads(store_path.read_text(encoding="utf-8"))
        report = (root / "output/geosciml/reconciliation_report.md").read_text(encoding="utf-8")
        if "PASS 32 / WARN 0 / FAIL 0" not in report:
            raise RuntimeError(f"unexpected public verification portrait for {key}")
        gml = sheet.gml_out
        exclusions = root / "output/geosciml/codebook_product_exclusions.json"
        lite = {path.name: _sha(path) for path in sorted(sheet.lite_out.glob("*.geojson"))}
        csv_names = [
            f"fault_aux_{key}.csv", f"_fault_triplets_{key}.csv",
            f"fault_entities_{key}.csv", f"_gzeeb_calibration_{key}.csv",
        ]
        csv_names += [
            f"_{stem}_{key}.csv" for stem in (
                "fold_calibration", "inferred_fault_calibration",
            )
        ]
        csv_names += list(CORE_CSV_SUFFIXES)
        csv_hashes = {
            name: _sha(root / name) for name in sorted(set(csv_names)) if (root / name).is_file()
        }
        return {
            "key": key,
            "root": str(root),
            "native_sha256": after,
            "decisions": store["decisions"],
            "store_sha256": store["store_sha256"],
            "codebook": _codebook_semantics(root / f"codebook_{key}.json"),
            "gml_sha256": _sha(gml),
            "codebook_exclusions_sha256": _sha(exclusions),
            "lite_sha256": lite,
            "core_csv_sha256": csv_hashes,
            "verification": "PASS 32 / WARN 0 / FAIL 0",
        }
    finally:
        if previous is None:
            os.environ.pop(variable, None)
        else:
            os.environ[variable] = previous


def compare(left: dict, right: dict) -> dict:
    checks = {
        "decision_records": left["decisions"] == right["decisions"],
        "decision_store_hash": left["store_sha256"] == right["store_sha256"],
        "codebook_semantics": left["codebook"] == right["codebook"],
        "gml_bytes": left["gml_sha256"] == right["gml_sha256"],
        "codebook_exclusions": left["codebook_exclusions_sha256"] == right["codebook_exclusions_sha256"],
        "all_lite_views": left["lite_sha256"] == right["lite_sha256"],
        "core_csvs": left["core_csv_sha256"] == right["core_csv_sha256"],
        "native_inputs": left["native_sha256"] == right["native_sha256"],
        "strict_verification": left["verification"] == right["verification"],
    }
    return {
        "schema": "geosciml4china/public-replay/v1",
        "checks": checks,
        "pass": all(checks.values()),
        "compared_timestamp_policy": (
            "DecisionRecord arrays and store hashes compared directly; codebook codes, "
            "decision_products and fold_products compared semantically. Generated timestamps, "
            "absolute roots and epoch IDs are intentionally outside the comparison."
        ),
        "left": {key: value for key, value in left.items() if key != "decisions"},
        "right": {key: value for key, value in right.items() if key != "decisions"},
    }


def replay(output: str | Path) -> dict:
    output = Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"public replay output must be empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    template = output / "template"
    generate_synthetic_sheet(template)
    left = run_one("public", output / "run-a", native_source=template)
    right = run_one("public", output / "run-b", native_source=template)
    report = compare(left, right)
    # Native file names and semantic products are identical despite different keys.
    (output / "public_replay.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(prog="python tools/replay_public.py")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = replay(args.output)
    print(json.dumps({"pass": report["pass"], "checks": report["checks"]}, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
