# -*- coding: utf-8 -*-
"""新图幅零注入普查（2026-10-05 用户指令「根据测试，优化泛化能力和速度」）：
一条命令完成新项目接入所需的全部普查与注册。

g4c probe --root D:/新图幅 --key x9 [--register]

普查项（全部来自图幅自身数据，零外部信息）：
  ① 中心纬度（BB001 面元范围中值）
  ② aux 类词与 b 子图号（BB099 CHFCEC 类词 × 子图号普查——含 1281/1894/
    1851 的类词即断层辅助点类；b=1281 的配对倾向码）
  ③ 要素计数（断层/界线/产状/褶皱/面元分布/单元数）
  ④ 数据形态预警（空码面元/零长度界线——td 案形态）
输出：TOML 段 + SheetProfile 段 + verify EXPECT 占位段（直接粘贴即可）。
--register：运行时注册（register_sheet + PROFILES 注入 + EXPECT 占位注入），
注册后即可 g4c pipeline --sheet <key>。
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
from pathlib import Path


def _bootstrap_visual_semantics(root: Path, key: str, code: str) -> dict:
    """Create an opt-in native visual config only when no registry exists.

    A copied SLIB alone does not activate structure-driven semantics. New clean
    roots get an explicit, hash-pinned configuration with visual_semantics=True;
    existing sheet or legacy registries and human rulings are never overwritten.
    """
    slib = root / "SLIB"
    candidates = []
    for alias in dict.fromkeys(str(value) for value in (key, code) if str(value)):
        candidates.extend((
            root / "data" / f"graphic_semantics_{alias}.json",
            root / f"graphic_semantics_{alias}.json",
            root / "data" / f"line_style_semantics_{alias}.json",
            root / f"line_style_semantics_{alias}.json",
            root / "data" / f"glyph_semantics_{alias}.json",
            root / f"glyph_semantics_{alias}.json",
        ))
    if any(path.exists() for path in candidates) or not slib.is_dir():
        return {"created": False, "config_path": "",
                "reason": "existing_registry" if any(path.exists() for path in candidates) else "missing_slib"}
    (root / "data").mkdir(exist_ok=True)
    hashes = {}
    for name in ("Subgraph.lib", "LINESTY.lib", "Fillgrph.lib", "Colorlib.lib", "Pcolor.lib"):
        path = slib / name
        if path.is_file():
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    path = root / "data" / f"graphic_semantics_{key}.json"
    payload = {
        "schema": "geosciml4china/graphic-config/v1",
        "slib": "SLIB",
        "slib_sha256": hashes,
        "linetype_semantics": {},
        "fault_linetype_semantics": {},
        "symbol_semantics": {},
        "fingerprint_recipe": "linesty-feature-v1",
        "visual_semantics": True,
        "provenance": "native_visual_bootstrap",
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": True, "config_path": str(path), "slib_dir": str(slib),
            "reason": "native_visual_bootstrap"}


def _load_l0(root: Path, fname: str):
    # 强制 raw：普查契约=图幅原始 MapGIS 数据（管道运行过的进程内
    # JWD_SOURCE 可能已被标定域设为 geojson——setdefault 会静默读错源）
    os.environ["JWD_SOURCE"] = "raw"
    from geosciml4china.semantics import load_source_layer
    return load_source_layer(str(root), fname, graphic=(fname.endswith(".WT")))


def fault_aux_category_candidates(wt) -> list[dict]:
    """Enumerate native WT auxiliary categories without changing selection authority.

    The returned candidates expose symbol evidence and eligibility.  The legacy
    first-compatible category remains the default profile choice, but reviewers
    can now see every compatible category before accepting it.
    """
    candidates = []
    for category in wt["CHFCEC"].unique():
        subset = wt[wt["CHFCEC"] == category]
        counts = collections.Counter()
        for value in subset["symbol_no"]:
            try:
                counts[str(int(float(value)))] += 1
            except (TypeError, ValueError):
                continue
        has_1281 = counts.get("1281", 0)
        partners = [code for code in counts if code not in ("1281", "0")
                    and counts[code] >= max(2, has_1281 // 2)]
        main = bool(has_1281 and partners)
        fallback = counts.get("1894", 0) >= 2 or counts.get("1851", 0) >= 2
        if main:
            b_raw = int(partners[0])
            rule = "1281_with_partner"
        elif fallback:
            b_raw = 1894 if counts.get("1894", 0) >= counts.get("1851", 0) else 1851
            rule = "1894_or_1851_census"
        else:
            b_raw = 1894
            rule = "insufficient"
        candidates.append({
            "category": str(category), "symbol_counts": dict(counts),
            "has_1281": has_1281, "partners": partners,
            "b_symbol_raw": b_raw, "eligible": main or fallback,
            "selection_rule": rule,
        })
    return candidates


def choose_aux_category(candidates: list[dict]) -> tuple[str, int]:
    """Preserve the legacy first-compatible profile selection."""
    for candidate in candidates:
        if candidate["selection_rule"] == "1281_with_partner":
            return candidate["category"], candidate["b_symbol_raw"]
    for candidate in candidates:
        if candidate["selection_rule"] == "1894_or_1851_census":
            return candidate["category"], candidate["b_symbol_raw"]
    return "", 1894


def line_aux_category_census(frame) -> dict:
    """Read-only 098 CHFCCD census; no category semantics are assigned."""
    if frame is None:
        return {"present": False, "total": 0, "categories": {}}
    return {"present": True, "total": int(len(frame)),
            "categories": {str(key): int(value) for key, value in
                           frame["CHFCCD"].value_counts().items()}}


def probe(root: Path, key: str, register: bool = False) -> dict:
    from shapely.geometry import mapping

    # ① 纬度（BB001 面元范围中值）
    g = _load_l0(root, "LDZOFBB001.WP")
    ys = []
    for geom in g.geometry:
        coords = mapping(geom)["coordinates"]
        polys = coords if geom.geom_type == "Polygon" else \
            [c for p in coords for c in p]
        ys += [pt[1] for ring in polys for pt in ring]
    lat_mid = round(sum(ys) / len(ys), 1)

    # ② aux 类词与 b 子图号（BB099 全类别普查；默认选择保持原首兼容项）
    wt = _load_l0(root, "LDZOFBB099.WT")
    candidates = fault_aux_category_candidates(wt)
    aux_cat, b_raw = choose_aux_category(candidates)

    # ③ 计数
    counts = {}
    for fn, name in (("LDZOFBA003.WL", "faults"), ("LDZOFBA002.WL", "boundaries"),
                     ("LDZOFBA016.WT", "attitudes"), ("LDZOFBA005.WL", "folds")):
        try:
            counts[name] = len(_load_l0(root, fn))
        except Exception:
            counts[name] = 0
    poly_dist, units = {}, set()
    for fn in ("LDZOFBB001.WP", "LDZOFBB002.WP", "LDZOFBB003.WP", "LDZOFBB004.WP"):
        try:
            gg = _load_l0(root, fn)
            poly_dist[fn] = len(gg)
            units |= set(str(c) for c in gg["QDUECC"])
        except Exception:
            pass

    # ④ 形态预警（td 案：空码面元/零长度界线）
    warnings = []
    for fn in ("LDZOFBB001.WP", "LDZOFBB002.WP", "LDZOFBB003.WP", "LDZOFBB004.WP"):
        try:
            gg = _load_l0(root, fn)
            nb = int((gg["QDUECC"].astype(str).str.strip() == "").sum())
            if nb:
                warnings.append(f"{fn} 空码面元×{nb}")
        except Exception:
            pass
    try:
        bb = _load_l0(root, "LDZOFBA002.WL")
        _b = bb.geometry.bounds
        nz = int(((_b["maxx"] - _b["minx"] < 1e-12)
                  & (_b["maxy"] - _b["miny"] < 1e-12)).sum())
        if nz:
            warnings.append(f"零长度界线×{nz}")
    except Exception:
        pass

    try:
        line098 = _load_l0(root, "LDZOFBB098.WL")
    except Exception:
        line098 = None
    out = {
        "key": key, "root": str(root), "lat_mid": lat_mid,
        "aux_filter": aux_cat, "b_symbol_raw": b_raw,
        "aux_filter_candidates": candidates,
        "line_aux_category_census": line_aux_category_census(line098),
        "counts": counts, "poly_dist": poly_dist,
        "n_units_raw": len(units), "warnings": warnings,
    }

    # 输出模板
    print(f"== 普查结果（{key}，全部来自图幅自身数据） ==")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    print("\n---- TOML 段（geosciml4china.toml） ----")
    print(f'[sheets.{key}]\nroot = "{root}"\ncode = "J43T00000{key[-1]}"'
          f'\ntitle = "零注入接入 {key}"\n'
          f'aux_pairs_csv = "fault_aux_number_{b_raw}_pairs.csv"\n'
          f'aux_assoc_csv = "fault_aux_{key}.csv"\n'
          f'aux_triplets_csv = "_fault_triplets_{key}.csv"\n'
          f'calibration_csv = "_gzbd_calibration_report.csv"')
    print("\n---- SheetProfile 段（pymapgis PROFILES） ----")
    print(f'"{key}": SheetProfile(sheet="{key}", sheet_title="零注入接入 {key}", '
          f'center_lat_hint={lat_mid}, bbox_margin_frac=0.05, '
          f'aux_filter="{aux_cat}", b_symbol_raw={b_raw}, b_dip_offset_deg=0.0, '
          f'char_dists={{}}, b_angle_remap_deg=0.0, '
          f'color_mapping="output/geosciml/{key}_style_generated.json", '
          f'fault_styles="output/geosciml/{key}_fault_styles_generated.json", '
          f'svg_pattern_registry="", assoc_csv="fault_aux_{key}.csv", '
          f'entities_csv="fault_entities_{key}.csv", '
          f'anomaly_csv="_fault_aux_anomalies.csv", render_themes=[], '
          f'l1_stages=[], verify_stages=[])')

    if register:
        _register(out, Path(root), key, title=None, code=None)
        print(f"\n已注册 {key}（profile+sheet+EXPECT 占位）——"
              f"可运行 g4c pipeline --sheet {key}")
    return out


def _register(out: dict, root: Path, key: str, title=None, code=None) -> None:
    """运行时注册（probe --register 与 onboard 共用）：PROFILES + sheets +
    verify EXPECT 占位画像。title/code 缺省取零注入模板值。"""
    from geosciml4china.sheets import register_sheet, Sheet
    from geosciml4china.semantics.profile import PROFILES, SheetProfile
    _title = title or f"零注入接入 {key}"
    _code = code or f"J43T00000{key[-1]}"
    visual = _bootstrap_visual_semantics(root, key, _code)
    if visual.get("created"):
        print(f"   原生视觉语义配置: {Path(visual['config_path']).name}（visual_semantics=True）")
    PROFILES[key] = SheetProfile(
        sheet=key, sheet_title=_title,
        center_lat_hint=out["lat_mid"], bbox_margin_frac=0.05,
        aux_filter=out["aux_filter"], b_symbol_raw=out["b_symbol_raw"],
        b_dip_offset_deg=0.0, char_dists={}, b_angle_remap_deg=0.0,
        color_mapping=f"output/geosciml/{key}_style_generated.json",
        fault_styles=f"output/geosciml/{key}_fault_styles_generated.json",
        svg_pattern_registry="",
        assoc_csv=f"fault_aux_{key}.csv",
        entities_csv=f"fault_entities_{key}.csv",
        anomaly_csv="_fault_aux_anomalies.csv",
        render_themes=[], l1_stages=[], verify_stages=[])
    register_sheet(Sheet(
        key=key, code=_code, title=_title, root=root,
        aux_pairs_csv=f"fault_aux_number_{out['b_symbol_raw']}_pairs.csv",
        aux_assoc_csv=f"fault_aux_{key}.csv",
        aux_triplets_csv=f"_fault_triplets_{key}.csv",
        calibration_csv="_gzbd_calibration_report.csv"))
    from geosciml4china.convert import verify
    verify.EXPECT[key] = dict(
        units=out["n_units_raw"], poly_mfs=sum(out["poly_dist"].values()),
        contacts=0, contact_nil=0,
        sds=out["counts"]["faults"], sds_nil_faulttype=0,
        planes=out["counts"]["attitudes"], polarity=0,
        folds=out["counts"]["folds"], fold_nil=0,
        members=0, compositions=0,
        six_mode=(0, 0, 0, 0, 0, 0), orphan_tolerance=True,
        banners=0, dv_blocks=0, ms_dist={}, hwd=0, relations=0,
        measure_points=0, char_dist_b=0.0,
        lite_counts={
            "geologic_unit_view": out["poly_dist"].get("LDZOFBB001.WP", 0),
            "contact_view": 0,
            "shear_displacement_structure_view": out["counts"]["faults"],
            "site_observation_view": out["counts"]["attitudes"],
            "fault_attitude_point_view": 0,
            "fossil_specimen_view": 0})


def onboard(root, key: str, title=None, code=None) -> dict:
    """零注入接入一步式 Python API：普查 + 运行时注册（sheet+profile+EXPECT）。

    等价于 ``g4c probe --root ROOT --key KEY --register``，供程序化接入：:

        from geosciml4china import onboard
        from geosciml4china.pipeline import run_pipeline
        onboard("D:/my-sheet", "mykey", title="My sheet")
        run_pipeline("mykey", check_only=True)   # 首跑 --accept-portrait 落盘画像

    需要 pymapgis 完整栈在场（profiles/semantics）。返回普查结果 dict
    （lat_mid/aux_filter/b_symbol_raw/counts/poly_dist/n_units_raw/warnings）。
    """
    out = probe(Path(root), key, register=False)
    _register(out, Path(root), key, title=title, code=code)
    print(f"\nonboard 完成：{key} 已注册（profile+sheet+EXPECT 占位）——"
          f"可运行 g4c pipeline --sheet {key}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(prog="g4c probe")
    ap.add_argument("--root", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--register", action="store_true")
    args = ap.parse_args()
    probe(Path(args.root), args.key, args.register)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
