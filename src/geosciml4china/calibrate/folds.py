# -*- coding: utf-8 -*-
"""褶皱（GZCE）码义与逐要素褶皱轴裁定标定。

默认机制仍为词表先验：GZCE 01=向斜、02=背斜等进入 code_prior，未注册码
保持待裁定，不进行码级投票。逐要素人工褶皱轴裁定是独立的通用通道：
裁定按原生 CHFCAC 绑定，核验原生码、名称和开/闭几何，并随标定 CSV 进入
Codebook fold_products。它不把同码其他要素一起赋义，也不修改原生编码。
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import pandas as pd

from ..convert import mapping as _mp
from ..sheets import get_sheet
from .fold_aux import infer_fold_auxiliary
# pymapgis 完整地质栈导入守卫（2026-10-04 CI 泛化：PyPI mapgis2shp 仅含
# 极简读取器——semantics 子包未发布；缺席时绑定 None 使模块 import 安全，
# 执行路径首用自然报错；完整栈在场行为不变）
try:
    from geosciml4china.semantics import load_source_layer
    from geosciml4china.semantics.profile import get_profile
except ModuleNotFoundError:  # PyPI-minimal 环境
    load_source_layer = get_profile = None


def _norm_code(value) -> str:
    code = str(value or "").strip()
    code = code[:-2] if code.endswith(".0") else code
    return code.zfill(2) if code else ""


def fold_geometry_closure(geom) -> str:
    """Return open/closed/mixed/unknown without inferring geological type."""
    if geom is None or geom.is_empty:
        return "unknown"
    parts = ([geom] if geom.geom_type == "LineString"
             else list(geom.geoms) if geom.geom_type == "MultiLineString" else [])
    if not parts:
        return "unknown"
    states = set()
    for part in parts:
        coords = list(part.coords)
        closed = bool(getattr(part, "is_ring", False)) or (
            len(coords) >= 4 and coords[0] == coords[-1])
        states.add("closed" if closed else "open")
    return states.pop() if len(states) == 1 else "mixed"


def _load_axis_adjudications(root: Path, key: str) -> dict:
    candidates = [root / "data" / f"fold_axis_adjudications_{key}.json",
                  root / f"fold_axis_adjudications_{key}.json"]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != "geosciml4china/fold-axis-adjudications/v1":
        raise ValueError(f"Unsupported fold-axis adjudication schema: {path}")
    if str(doc.get("sheet") or key) != key:
        raise ValueError(f"Fold-axis adjudication sheet mismatch: {path}")
    entries = doc.get("adjudications") or {}
    if not isinstance(entries, dict):
        raise ValueError(f"Fold-axis adjudications must be an object: {path}")
    return entries


def calibrate_folds(sheet_key: str, out_dir=None) -> dict:
    sh = get_sheet(sheet_key)
    out_dir = Path(out_dir or sh.root)
    from ..convert import config as _cfg
    _cfg.init_sheet(sheet_key)  # 词表按幅切换（与 stylegen_fault._vocab_of 同口径）
    vocab = _mp.load().get("gzce_foldprofile") or {}
    adjudications = _load_axis_adjudications(sh.root, sheet_key)
    # CONDITIONAL 层缺席守卫：缺褶皱层优雅跳过。
    try:
        gdf = load_source_layer(str(sh.root), "LDZOFBA005.WL", graphic=False)
    except Exception:
        print(f"   褶皱标定: LDZOFBA005.WL 缺席（{sheet_key}）——优雅跳过")
        return {"rows": 0, "distribution": {}, "pending": [],
                "skipped": "missing fold layer"}
    aux_evidence = {
        "schema": "geosciml4china/fold-auxiliary-evidence/v1",
        "points": [], "pairs": [], "folds": {},
        "summary": {"native_fold_arrows": 0, "legal_pairs": 0, "resolved_folds": 0},
        "status": "fold_auxiliary_layer_missing",
    }
    aux_present = ((sh.root / "LDZOFBB099.WT").is_file()
                   or (sh.root / "geojson/L0/LDZOFBB099.WT.geojson").is_file())
    if aux_present:
        aux_gdf = load_source_layer(str(sh.root), "LDZOFBB099.WT", graphic=True)
        if len(aux_gdf):
            profile = get_profile(sheet_key)
            aux_evidence = infer_fold_auxiliary(
                gdf, aux_gdf, target_crs=sh.render_target_crs,
                dip_offset_deg=float(getattr(profile, "b_dip_offset_deg", 0.0)))
            aux_evidence["status"] = "evaluated"
    aux_json = out_dir / f"_fold_auxiliary_{sh.key}.json"
    aux_json.write_text(json.dumps(aux_evidence, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    pair_columns = [
        "pair_id", "host_CHFCAC", "left_CHFCAC", "right_CHFCAC",
        "direction_mode", "semantic", "profile", "arc_separation_m",
        "distance_ratio", "accepted", "reason",
    ]
    pd.DataFrame(aux_evidence.get("pairs") or [], columns=pair_columns).to_csv(
        out_dir / f"_fold_auxiliary_pairs_{sh.key}.csv",
        index=False, encoding="utf-8-sig")
    print(f"   褶皱辅助: {aux_evidence.get('summary', {})}")
    aux_by_feature = aux_evidence.get("folds") or {}

    rows = []
    for i, (_, r) in enumerate(gdf.iterrows()):
        code = _norm_code(r.get("GZCE"))
        name = str(r.get("GZCAB") or "").strip()
        feature_id = str(r.get("CHFCAC") or "").strip()
        closure = fold_geometry_closure(r.geometry)
        entry = vocab.get(code) or {}
        term = (entry.get("term") or "")
        sem = (entry.get("label") or
               ({"anticline": "背斜", "syncline": "向斜"}.get(term, ""))
               or "")
        profile = term if term in ("anticline", "syncline") else ""
        verdict = (entry.get("status")
                   or ("裁定（词表登记册）" if term else "待裁定（码义未注册）"))
        source = "code_prior"
        geometry_role = "fold_axis" if profile and closure == "open" else ""
        note = ""

        aux = aux_by_feature.get(feature_id)
        if aux:
            pair_text = "/".join(aux.get("pair_ids") or [])
            aux_note = f"褶皱辅助配对={pair_text}"
            if aux.get("status") == "conflict":
                sem, profile, geometry_role = "", "", ""
                verdict = "待裁定（褶皱辅助冲突）"
                source = "fold_auxiliary"
                note = aux_note + "；" + str(aux.get("reason") or "")
            elif not profile:
                sem = str(aux["semantic"])
                profile = str(aux["profile"])
                geometry_role = "fold_axis"
                verdict = "标定通过（褶皱辅助）"
                source = "fold_auxiliary"
                note = aux_note + f"；{aux['direction_mode'] if 'direction_mode' in aux else '同轴两翼同向关系'}"
            elif profile == aux.get("profile"):
                note = aux_note + "；与码义互证"
            else:
                prior_sem, prior_profile = sem, profile
                sem, profile, geometry_role = "", "", ""
                verdict = "分歧（褶皱辅助与码义）"
                source = "fold_auxiliary"
                note = (aux_note + f"；码义={prior_sem}/{prior_profile}，"
                        f"辅助={aux.get('semantic')}/{aux.get('profile')}——不赋终态")

        ruling = adjudications.get(feature_id)
        if ruling is not None:
            expected_code = _norm_code(ruling.get("native_code"))
            if expected_code != code:
                raise ValueError(
                    f"Fold adjudication {feature_id} native-code mismatch: "
                    f"registry={expected_code}, native={code}")
            expected_name = str(ruling.get("name") or "").strip()
            if expected_name != name:
                raise ValueError(
                    f"Fold adjudication {feature_id} name mismatch: "
                    f"registry={expected_name!r}, native={name!r}")
            expected_closure = str(ruling.get("geometry_closure") or "").strip()
            if expected_closure and expected_closure != closure:
                raise ValueError(
                    f"Fold adjudication {feature_id} geometry-closure mismatch: "
                    f"registry={expected_closure}, native={closure}")
            geometry_role = str(ruling.get("geometry_role") or "").strip()
            if geometry_role != "fold_axis":
                raise ValueError(
                    f"Fold adjudication {feature_id} must declare geometry_role=fold_axis")
            if closure != "open":
                raise ValueError(
                    f"Fold-axis adjudication {feature_id} requires open native geometry; "
                    f"actual={closure}")
            sem = str(ruling.get("semantic") or "").strip()
            profile = str(ruling.get("profile") or "").strip()
            if (sem, profile) not in (("背斜", "anticline"), ("向斜", "syncline")):
                raise ValueError(
                    f"Fold adjudication {feature_id} has unsupported semantic/profile: "
                    f"{sem!r}/{profile!r}")
            verdict = "human_ruling"
            source = "human_ruling"
            ruling_note = str(ruling.get("note") or "").strip()
            note = "；".join(x for x in (ruling_note, note) if x)
            if aux and aux.get("profile") not in ("", profile):
                note += "；人工裁定优先，辅助张力保留"

        rows.append(dict(idx=i, CHFCAC=feature_id, name=name, GZCE=code,
                         geometry_closure=closure, geometry_role=geometry_role,
                         semantic=sem, profile=profile, verdict=verdict,
                         source=source, note=note))
    out = pd.DataFrame(rows)
    out.to_csv(f"{out_dir}/_fold_calibration_{sh.key}.csv",
               index=False, encoding="utf-8-sig")
    dist = Counter(r["semantic"] for r in rows)
    pending = [r["GZCE"] for r in rows if not r["profile"]]
    if pending:
        print(f"   褶皱码义未注册: {sorted(set(pending))} → 待裁定")
    print(f"   褶皱标定: {len(rows)} 条 → _fold_calibration_{sh.key}.csv"
          f"（{dict(dist)}）")
    return {"rows": len(rows), "distribution": dict(dist),
            "pending": sorted(set(pending)),
            "feature_rulings": sum(r["source"] == "human_ruling" for r in rows),
            "auxiliary_folds": sum(r["source"] == "fold_auxiliary" for r in rows),
            "auxiliary_evidence": aux_json.name}


def main() -> int:
    ap = argparse.ArgumentParser(prog="calibrate_folds")
    ap.add_argument("--sheet", required=True)
    args = ap.parse_args()
    calibrate_folds(args.sheet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
