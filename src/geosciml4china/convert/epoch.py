"""Content-hash epoch manifests for calibration, GeoSciML and rendering.

An epoch binds the exact L0/L1/calibration/codebook inputs to the exact
GeoSciML/style products.  Formal rendering verifies this manifest so products
from different conversion epochs cannot be mixed silently.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
from pathlib import Path

from ..sheets import get_sheet, list_sheets
from ..semantics.profile import get_profile, PROFILES
from ..calibrate.codebook import codebook_path
from ..calibrate.confidence import confidence_path
from ..calibrate.decisions import decision_store_path
from ..calibrate.quality import source_quality_path
from ..render.sources import VIEWS

SCHEMA = "geosciml4china/epoch/v1"


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_json_sha(path: Path) -> str:
    value = json.loads(path.read_text(encoding="utf-8"))
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _entry(root: Path, path: Path, role: str) -> dict:
    return {
        "role": role,
        "path": path.relative_to(root).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": _sha(path),
    }


def _epoch_id(sources: list, products: list, verification: dict | None = None,
              identity: dict | None = None) -> str:
    payload = json.dumps({"sources": sources, "products": products,
                          "verification": verification, "identity": identity},
                         ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _verification(report: Path) -> dict:
    text = report.read_text(encoding="utf-8")
    match = re.search(r"PASS\s+(\d+)\s*/\s*WARN\s+(\d+)\s*/\s*FAIL\s+(\d+)", text)
    failing = re.findall(r"^\|\s*([^|]+?)\s*\|\s*FAIL\s*\|", text, re.MULTILINE)
    warning = re.findall(r"^\|\s*([^|]+?)\s*\|\s*WARN\s*\|", text, re.MULTILINE)
    return {
        "pass": int(match.group(1)) if match else None,
        "warn": int(match.group(2)) if match else None,
        "fail": int(match.group(3)) if match else None,
        "failing_ids": [item.strip() for item in failing],
        "warning_ids": [item.strip() for item in warning],
        # 未决/质量警告不等于FAIL，但也不能被解释为地质语义已验收。
        "canonical_semantics_accepted": bool(match and int(match.group(3)) == 0
                                              and not warning),
    }


def build_epoch_manifest(sheet_key: str) -> dict:
    """Write and return the current conversion epoch after products are complete."""
    sh = get_sheet(sheet_key)
    root = sh.root
    required = [
        root / "geojson/manifest/l0_manifest.json",
        codebook_path(root, sheet_key),
        sh.gml_out, sh.style_generated, sh.fault_styles_generated,
        sh.report_out, sh.out_dir / "graphic_census.json",
    ] + [sh.lite_out / f"{view}.geojson" for view in VIEWS]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Cannot certify an incomplete conversion epoch; run prepare/census/"
            "convert first. Missing: " + ", ".join(missing))

    sources = [
        _entry(root, root / "geojson/manifest/l0_manifest.json", "l0_manifest"),
        _entry(root, codebook_path(root, sheet_key), "codebook"),
    ]
    ds_path = decision_store_path(root, sheet_key)
    codebook_links = {}
    cb_path = codebook_path(root, sheet_key)
    if ds_path.exists():
        sources.append(_entry(root, ds_path, "decision_store"))
        if cb_path.exists():
            from .decisions import validate_codebook_decision_link
            store = json.loads(ds_path.read_text(encoding="utf-8"))
            validate_codebook_decision_link(root, sheet_key, store)
            calibration_hash = str((store.get("model") or {}).get("sha256") or "")
            current_hash = _canonical_json_sha(cb_path)
            codebook_links = {
                "calibration_codebook_canonical_sha256": calibration_hash,
                "current_codebook_canonical_sha256": current_hash,
                "current_matches_calibration": calibration_hash == current_hash,
                "decision_store_sha256": store["store_sha256"],
                "codebook_to_store_valid": True,
                "hash_scope": "canonical_json; calibration provenance versus current conversion input",
            }
    quality_path = source_quality_path(root, sheet_key)
    if quality_path.exists():
        sources.append(_entry(root, quality_path, "mapgis_source_quality"))
    l1_manifest = root / "geojson/manifest/l1_manifest.json"
    if l1_manifest.exists():
        sources.append(_entry(root, l1_manifest, "l1_manifest"))
    for path in sorted((root / "geojson/L0").glob("*.geojson")):
        sources.append(_entry(root, path, "l0"))
    for path in sorted(sh.geojson_l1.glob("*.geojson")):
        sources.append(_entry(root, path, "l1"))
    for path, role in (
        (root / "_attitude_calibration.csv", "calibration:attitude"),
        (root / "_gzbd_semantic_interpretation.csv", "calibration:contact"),
        (root / "_boundary_sides.csv", "calibration:contact_side_probes"),
        (root / "_boundary_probe_stations.csv", "calibration:contact_probe_stations"),
        (root / f"_gzeeb_calibration_{sheet_key}.csv", "calibration:fault"),
        (root / f"_fossil_calibration_{sheet_key}.csv", "calibration:fossil"),
        (root / f"_fold_calibration_{sheet_key}.csv", "calibration:fold"),
        (root / f"_fold_auxiliary_{sheet_key}.json", "calibration:fold_auxiliary"),
        (root / f"_fold_auxiliary_pairs_{sheet_key}.csv", "calibration:fold_auxiliary_pairs"),
        (root / "_inferred_fault_calibration.csv", "calibration:inferred_fault"),
        (root / f"fault_aux_{sheet_key}.csv", "aux:points"),
        (root / f"fault_aux_number_{(get_profile(sheet_key).b_symbol_raw if sheet_key in PROFILES else 1894)}_pairs.csv",
         "aux:dip_annotation_pairs"),
        (root / f"_fault_dip_annotation_class_audit_{sheet_key}.csv",
         "aux:dip_annotation_class_boundary"),
        (root / f"_fault_dip_annotation_rescue_{sheet_key}.csv",
         "aux:dip_annotation_local_competition"),
        (root / f"_fault_aux_excluded_{sheet_key}.csv", "aux:excluded_points"),
        (root / f"_fault_triplets_{sheet_key}.csv", "aux:triplets"),
        (root / f"_relation_topology_{sheet_key}.csv", "relation_topology"),
        (root / f"_relation_direction_{sheet_key}.csv", "relation_direction"),
        (root / (get_profile(sheet_key).entities_csv if sheet_key in PROFILES
                 else "fault_entities.csv"), "fault_entities"),
        (root / f"_fault_hooks_{sheet_key}.csv", "aux:hooks"),
        (root / f"_fault_hooks_shape_excluded_{sheet_key}.csv", "aux:hooks_shape_excluded"),
        (root / f"_line_aux_synth_{sheet_key}.csv", "aux:line_synth"),
        (root / f"_line_aux_slip_{sheet_key}.csv", "aux:slip"),
        (root / f"_fault_tbt_{sheet_key}.csv", "deformation_style:tbt"),
        (root / f"_fault_tbt_rejected_{sheet_key}.csv", "deformation_style:tbt_rejected"),
        (root / "data" / f"ductile_pairs_{sheet_key}.json",
         "human_rulings:ductile_pairs"),
        (root / "data" / f"line_aux_shape_semantics_{sheet_key}.json",
         "human_rulings:line_aux_shape"),
        (root / f"line_aux_shape_semantics_{sheet_key}.json",
         "human_rulings:line_aux_shape:legacy"),
        (root / "data" / f"line_aux_pair_overrides_{sheet_key}.json",
         "human_rulings:line_aux_pairs"),
        (root / f"_fault_contact_activity_{sheet_key}.csv", "fault_contact_activity"),
        (root / f"_gzeeb_conflicts_{sheet_key}.csv", "conflicts:fault"),
        (root / f"_fault_aux_verdict_conflicts_{sheet_key}.csv", "conflicts:aux"),
        (root / "_attitude_anomalies.csv", "conflicts:attitude"),
        (root / f"_gzbd_conflicts_{sheet_key}.csv", "conflicts:contact"),
        (root / "fault_aux_code_semantics.json", "aux:semantics"),
        (root / "data" / f"fault_aux_code_semantics_{sheet_key}.json",
         "human_rulings:aux_code_semantics"),
        (root / "data" / f"fault_aux_point_overrides_{sheet_key}.json",
         "human_rulings:aux_point_overrides"),
        (root / "data" / f"fault_aux_profile_{sheet_key}.json",
         "human_rulings:aux_profile"),
        (root / f"data/fault_dip_annotation_adjudications_{sheet_key}.json",
         "human_rulings:dip_annotation_ownership"),
        (root / f"fault_dip_annotation_adjudications_{sheet_key}.json",
         "human_rulings:dip_annotation_ownership:legacy"),
        (root / "geojson/manifest/sheet_profile.json", "profile:resolved"),
        (root / "data" / f"graphic_semantics_{sheet_key}.json", "graphic_config"),
        (root / f"graphic_semantics_{sheet_key}.json", "graphic_config"),
        (root / "data" / f"line_style_semantics_{sheet_key}.json", "graphic_config:legacy"),
        (root / "data" / f"glyph_semantics_{sheet_key}.json", "graphic_config:legacy"),
        (root / "data" / f"fault_triplet_adjudication_examples_{sheet_key}.json",
         "evaluation:aux_triplets"),
        (root / "data" / f"fault_conflict_adjudications_{sheet_key}.json",
         "human_rulings:fault_conflicts"),
        (root / "data" / f"fold_axis_adjudications_{sheet_key}.json",
         "human_rulings:fold_axis"),
        (root / f"fold_axis_adjudications_{sheet_key}.json",
         "human_rulings:fold_axis:legacy"),
        (root / "data" / "fault_type_overrides.json", "human_rulings:fault_type_overrides"),
        (root / f"fault_type_overrides_{sheet_key}.json", "human_rulings:fault_type_overrides"),
        (root / "fault_type_overrides.json", "human_rulings:fault_type_overrides"),
        (root / "data" / "attitude_cartographic_errors.json",
         "human_rulings:attitude_cartographic_errors"),
        (root / "attitude_cartographic_errors.json",
         "human_rulings:attitude_cartographic_errors:legacy"),
        (root / "data" / "attitude_unit_mix_overrides.json",
         "human_rulings:attitude_unit_mix_overrides"),
        (root / "attitude_unit_mix_overrides.json",
         "human_rulings:attitude_unit_mix_overrides:legacy"),
        (root / "data" / "attitude_data_quality_adjudications.json",
         "human_rulings:attitude_data_quality_adjudications"),
        (root / "attitude_data_quality_adjudications.json",
         "human_rulings:attitude_data_quality_adjudications:legacy"),
        (root / "data" / "gzbd_overrides.json", "human_rulings:contact_overrides"),
        (root / "gzbd_overrides.json", "human_rulings:contact_overrides:legacy"),
        (root / "data" / f"fault_group_overrides_{sheet_key}.json",
         "human_rulings:fault_group_overrides"),
        (root / f"fault_group_overrides_{sheet_key}.json", "human_rulings:fault_group_overrides"),
        (root / "data" / f"topology_defect_adjudications_{sheet_key}.json",
         "human_rulings:topology_defects"),
        (root / "data" / f"a25_relation_adjudications_{sheet_key}.json",
         "human_rulings:a25_relations"),
        (root / "data" / f"younger_side_adjudications_{sheet_key}.json",
         "human_rulings:younger_side"),
        (root / f"younger_side_adjudications_{sheet_key}.json",
         "human_rulings:younger_side:legacy"),
        (root / "_gzbd_younger_side_adjudications.csv",
         "human_rulings:younger_side_audit"),
        (root / "_gzbd_stratigraphic_age_order.csv",
         "evidence:stratigraphic_age_order"),
        (root / "_gzbd_younger_side_evidence.csv",
         "evidence:younger_side_native_self_support"),
        (root / "_gzbd_station_unconformity_guards.csv",
         "evidence:station_unconformity_guards"),
        (root / "data" / "gzeeb_codes.json", "registry:fault"),
        (root / "data" / "gzbd_codes.json", "registry:contact"),
        (root / f"fault_semantics_{sheet_key}.json", "registry:fault_sheet"),
        (root / "data" / "boundary_linetype_semantics.json", "visual_registry:contact"),
        (root / "data" / "attitude_symbol_semantics.json", "visual_registry:attitude"),
        (confidence_path(root, sheet_key), "confidence"),
        (sh.aux_pairs, "aux:pairs"),
        (sh.aux_assoc, "aux:association"),
        (sh.aux_triplets, "aux:triplets_detail"),
        (sh.calibration, "calibration:report"),
        (sh.vocab_mapping, "vocab_mapping"),
        (sh.unit_to_ics, "unit_to_ics"),
        (sh.age_table_csv, "age_table"),
        (sh.style_overrides, "style_overrides"),
        (sh.fault_style_overrides, "style_overrides:fault"),
        (sh.style_skeleton, "style_skeleton"),
        (sh.handauth_fault_styles, "style_handauth:fault"),
    ):
        if path is not None and path.exists():
            sources.append(_entry(root, path, role))

    products = [
        _entry(root, sh.gml_out, "gml"),
        _entry(root, sh.style_generated, "style:polygon"),
        _entry(root, sh.fault_styles_generated, "style:fault"),
        _entry(root, sh.report_out, "verification"),
        _entry(root, sh.out_dir / "graphic_census.json", "graphic_census"),
    ]
    products += [_entry(root, sh.lite_out / f"{view}.geojson", f"lite:{view}")
                 for view in VIEWS]
    if sh.pending_out.exists():
        products.append(_entry(root, sh.pending_out, "pending_review"))
    if sh.style_report.exists():
        products.append(_entry(root, sh.style_report, "style_report"))

    verification = _verification(sh.report_out)
    doc = {
        "epoch": SCHEMA,
        "sheet": sheet_key,
        "code": sh.code,
        "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "hash_algorithm": "sha256",
        "sources": sources,
        "products": products,
        "verification": verification,
        "codebook_links": codebook_links,
    }
    doc["epoch_id"] = _epoch_id(
        sources, products, verification,
        identity={"epoch": SCHEMA, "sheet": sheet_key, "code": sh.code,
                  "codebook_links": codebook_links})
    out = sh.epoch_manifest
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def _check_entry(root: Path, entry: dict) -> str | None:
    path = root / entry["path"]
    if not path.exists():
        return f"missing {entry['path']}"
    if path.stat().st_size != entry["bytes"] or _sha(path) != entry["sha256"]:
        return f"changed {entry['path']} ({entry['role']})"
    return None


def _certification_problems(verification: dict) -> list[str]:
    problems = []
    if verification.get("fail") != 0:
        problems.append(f"verification.fail={verification.get('fail')!r}")
    if verification.get("failing_ids"):
        problems.append(f"failing_ids={verification['failing_ids']}")
    if verification.get("canonical_semantics_accepted") is not True:
        problems.append("canonical_semantics_accepted is not true")
    return problems


def verify_epoch_products(manifest_path: str | Path, root: str | Path,
                          *, gml_path: str | Path, color_mapping_path: str | Path,
                          fault_styles_path: str | Path,
                          lite_dir: str | Path | None = None) -> dict:
    """Fail unless the manifest and all products remain in one exact epoch."""
    manifest_path = Path(manifest_path)
    root = Path(root)
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"GeoSciML epoch manifest is required for certified rendering: "
            f"{manifest_path}. Run `g4c census --sheet K` and `g4c epoch --sheet K`, "
            "or rerun prepare + convert.")
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    if doc.get("epoch") != SCHEMA:
        raise ValueError(f"Unsupported epoch schema in {manifest_path}")
    expected_id = _epoch_id(
        doc.get("sources") or [], doc.get("products") or [],
        doc.get("verification"),
        identity={"epoch": SCHEMA, "sheet": doc.get("sheet"), "code": doc.get("code"),
                  "codebook_links": doc.get("codebook_links") or {}})
    if doc.get("epoch_id") != expected_id:
        raise ValueError("Epoch ID mismatch: manifest content was edited without re-issuing")
    problems = [problem for entry in doc.get("sources") or []
                if (problem := _check_entry(root, entry))]
    problems += [problem for entry in doc.get("products") or []
                 if (problem := _check_entry(root, entry))]
    for role, actual in (
        ("gml", Path(gml_path)),
        ("style:polygon", Path(color_mapping_path)),
        ("style:fault", Path(fault_styles_path)),
    ):
        entry = next((item for item in doc["products"] if item["role"] == role), None)
        if entry is None:
            problems.append(f"manifest lacks role {role}")
        elif not actual.exists() or _sha(actual) != entry["sha256"]:
            problems.append(f"render input differs from epoch role {role}: {actual}")
    lite_root = Path(lite_dir) if lite_dir is not None else root / "output/geosciml/lite"
    for entry in doc["products"]:
        if not entry["role"].startswith("lite:"):
            continue
        actual = lite_root / Path(entry["path"]).name
        if not actual.exists() or _sha(actual) != entry["sha256"]:
            problems.append(f"render Lite input differs from epoch role {entry['role']}: {actual}")
    if problems:
        raise ValueError("GeoSciML epoch verification failed: " + "; ".join(problems))
    return {
        "status": "verified",
        "schema": SCHEMA,
        "epoch_id": expected_id,
        "manifest": str(manifest_path.resolve()),
        "source_files": len(doc["sources"]),
        "product_files": len(doc["products"]),
        "verification": doc["verification"],
        "certification_eligible": not _certification_problems(doc["verification"]),
    }


def verify_epoch_for_certification(*args, **kwargs) -> dict:
    """Require both hash integrity and an accepted structural verification account."""
    info = verify_epoch_products(*args, **kwargs)
    problems = _certification_problems(info["verification"])
    if problems:
        raise ValueError(
            "hash-verified but not certification-eligible: " + "; ".join(problems)
        )
    return {
        **info,
        "integrity_status": "verified",
        "certification_status": "eligible",
        "certification_eligible": True,
    }


def summary(doc: dict) -> str:
    verification = doc["verification"]
    return (
        f"epoch {doc['sheet']} id={doc['epoch_id'][:16]} "
        f"sources={len(doc['sources'])} products={len(doc['products'])} "
        f"verify=PASS {verification['pass']} / WARN {verification['warn']} / "
        f"FAIL {verification['fail']} {verification['failing_ids']}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(prog="g4c epoch")
    parser.add_argument("--sheet", choices=[s.key for s in list_sheets()], required=True)
    args = parser.parse_args()
    doc = build_epoch_manifest(args.sheet)
    print(summary(doc))
    print(f"已写出: {get_sheet(args.sheet).epoch_manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
