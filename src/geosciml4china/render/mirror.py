"""镜像验证（geosciml_render）。

--check-only 前置一致性断言（渲染前必过）：Lite 视图 vs L1 语义层。
像素级镜像对账在 P2（render_map_to_pdf 双数据源同路径+掩膜归类差分）。
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

import geopandas as gpd

from . import adapters, sources
from ..convert.ids import CONTACT_CODES
from .codemap import build_reverse_unit_map, feature_id, hex_to_rgb

ND = 12  # 几何比对舍入（1e-12°，repr 14 位精度内，F2 实测零误差）


def _geom_key(g) -> tuple:
    """几何→可哈希坐标多重集键（多边形含孔）。"""
    def ring(cs):
        return tuple((round(x, ND), round(y, ND)) for x, y in cs)
    if g.geom_type == "Point":
        return ("P", round(g.x, ND), round(g.y, ND))
    if g.geom_type == "LineString":
        return ("L", ring(g.coords))
    if g.geom_type == "MultiLineString":
        return ("ML", tuple(sorted(ring(part.coords) for part in g.geoms)))
    if g.geom_type == "Polygon":
        return ("PG", ring(g.exterior.coords),
                tuple(sorted(ring(r.coords) for r in g.interiors)))
    if g.geom_type == "MultiPolygon":
        return ("MP", tuple(sorted(
            (ring(p.exterior.coords),
             tuple(sorted(ring(r.coords) for r in p.interiors)))
            for p in g.geoms)))
    raise ValueError(f"unsupported geom {g.geom_type}")


def _multiset(gdf) -> Counter:
    return Counter(_geom_key(g) for g in gdf.geometry)


def semantic_identity_mismatches(actual: dict, expected: dict) -> list[dict]:
    """Return missing, extra and mismatched stable feature IDs explicitly."""
    issues = []
    for feature_id in sorted(set(actual) | set(expected)):
        if feature_id not in actual:
            kind = "missing_actual"
        elif feature_id not in expected:
            kind = "extra_actual"
        elif actual[feature_id] == expected[feature_id]:
            continue
        else:
            kind = "mismatch"
        issues.append({"id": feature_id, "kind": kind,
                       "actual": actual.get(feature_id),
                       "expected": expected.get(feature_id)})
    return issues


def _expected_product_semantics(conv8, l1_flt, root: Path, *, with_ids: bool = False):
    """Resolve L1 labels through the same codebook/visual authority as build.

    C6 is a product-provenance check, not a demand that GeoSciML repeat stale
    L1 labels.  The calibration CSVs remain read-only evidence sidecars; no
    graphic library is decoded and no new semantic is inferred here.
    """
    from ..calibrate.graphics import read_graphic_evidence
    from ..convert import codebook as _cb_mod, config as _config
    from ..convert import mapping as _mapping
    from ..convert.build import _contact_feature_human

    from ..convert.decisions import load_store
    cb = _cb_mod.load()
    store = load_store(Path(root), _config.SHEET_KEY)
    semantic_c_by_id, semantic_s_by_id = {}, {}
    if store is not None:
        dist_c, dist_s = Counter(), Counter()
        n_c = n_s = 0
        for _, row in conv8.iterrows():
            idx = int(row["_src_id"])
            record = store.require("GZBD", idx)
            raw = str(row["sem_label"])
            product = _cb_mod.semantic_from_decision(cb, record)
            display = product or str(row["GZBD_eff"] or row["GZBD"])
            dist_c[display] += 1
            semantic_c_by_id[idx] = display
            n_c += int(product != raw)
        for _, row in l1_flt.iterrows():
            idx = int(row["_src_id"])
            record = store.require("GZEEB", idx)
            raw = str(row["structural_type"])
            product = _cb_mod.semantic_from_decision(cb, record)
            dist_s[product] += 1
            semantic_s_by_id[idx] = product
            n_s += int(product != raw)
        result = (dist_s, dist_c, n_s, n_c)
        return result + ((semantic_s_by_id, semantic_c_by_id) if with_ids else ())

    sheet_mapping = _mapping.sheet_mapping_exists()
    contact_ev = read_graphic_evidence(
        Path(root) / "_gzbd_semantic_interpretation.csv", id_column="idx")
    fault_ev = read_graphic_evidence(
        Path(root) / f"_gzeeb_calibration_{_config.SHEET_KEY}.csv",
        id_column="idx")

    dist_c = Counter()
    n_c = 0
    for _, row in conv8.iterrows():
        raw = str(row["sem_label"])
        sem = raw
        if raw != "岩相接触":
            code_sem = _cb_mod.sem_of(
                cb, "GZBD", row.get("GZBD_eff") or row.get("GZBD"))
            graphic = contact_ev.get(int(row["_src_id"]))
            sem = _cb_mod.sem_with_graphic(
                cb, "GZBD", row.get("GZBD_eff") or row.get("GZBD"),
                graphic=graphic, fallback=raw,
                resolve_code_semantic=True,
                feature_human_semantic=_contact_feature_human(row, code_sem))
            if graphic is not None and graphic.candidates and not sem:
                sem = "未解析（候选证据不足）"
        display = sem or str(row.get("GZBD_eff") or row.get("GZBD"))
        dist_c[display] += 1
        semantic_c_by_id[int(row["_src_id"])] = display
        n_c += int(sem != raw)

    dist_s = Counter()
    n_s = 0
    for _, row in l1_flt.iterrows():
        raw = str(row["structural_type"])
        sem = _cb_mod.sem_with_graphic(
            cb, "GZEEB", row["gzeeb_eff"],
            graphic=fault_ev.get(int(row["_src_id"])), fallback=raw,
            resolve_code_semantic=not sheet_mapping)
        dist_s[sem] += 1
        semantic_s_by_id[int(row["_src_id"])] = sem
        n_s += int(sem != raw)
    result = (dist_s, dist_c, n_s, n_c)
    return result + ((semantic_s_by_id, semantic_c_by_id) if with_ids else ())


def filter_contact_l1(l1_bnd, sheet_key: str, root: Path, *, store=None, cb=None):
    """Return L1 contacts admitted by the build/DecisionStore semantic contract.

    Native skip codes are not a substitute for segment semantics.  Explicit
    unresolved fault-code rows and earned non-ice semantics stay in the mirror;
    only true ice/non-geologic duplicates and uncalibrated rows are removed.
    """
    from ..convert import mapping as _mapping
    from ..convert import codebook as _cb_mod
    from ..convert.decisions import load_store

    if store is None:
        store = load_store(Path(root), sheet_key)
    if store is not None and cb is None:
        cb = _cb_mod.load()
    gzbd_eff = l1_bnd["GZBD_eff"].astype(str).str.replace(".0", "", regex=False).str.zfill(2)
    is_excl = l1_bnd["status"].astype(str) == "excluded"
    verdict_null = l1_bnd["verdict"].isna()
    label_null = l1_bnd["sem_label"].isna()
    keep = []
    for idx, row in l1_bnd.iterrows():
        code = gzbd_eff.loc[idx]
        status = _mapping.gzbd_row(code).get("status")
        record = store.get("GZBD", int(row["_src_id"])) if store is not None else None
        product = (_cb_mod.semantic_from_decision(cb, record) if record is not None
                   else str(row.get("sem_label") or ""))
        base = re.sub(r"（.*?）", "", product).strip()
        if status in ("skip_nongeologic", "skip_fault"):
            if record is None:
                continue
            # Skip only the codebook-confirmed duplicate/non-geologic product,
            # never an audit-only suggestion carried by record.semantic.
            if base == "断层接触" or base.startswith("冰雪区界线"):
                continue
        _geometry = row.get("geometry")
        _invalid_geometry = (_geometry is None or _geometry.is_empty
                             or float(_geometry.length) <= 0.0)
        # Blank L1 labels are legal only when a frozen codebook projection and
        # valid non-zero geometry exist.  Legacy/no-store and zero-length rows
        # retain the established exclusion path.
        if is_excl.loc[idx] or verdict_null.loc[idx] \
                or (label_null.loc[idx] and (store is None or _invalid_geometry)):
            continue
        if base.startswith("水体边界") or base.startswith("冰雪区界线"):
            continue
        keep.append(idx)
    return l1_bnd.loc[keep]


def check_fold_render_consistency(lite_dir: str | Path,
                                  l1_dir: str | Path) -> tuple[bool, str]:
    """C8: fold profile + native geometry + actual renderer branch agreement."""
    lite_dir, l1_dir = Path(lite_dir), Path(l1_dir)
    feats = sources.load_lite_features(lite_dir, "fold_view")
    l1_path = l1_dir / "fold.geojson"
    if not l1_path.exists():
        return not feats, f"fold_view={len(feats)}，L1 fold.geojson缺失"
    l1_fold = gpd.read_file(l1_path)
    if len(feats) != len(l1_fold):
        return False, f"fold_view={len(feats)}/L1={len(l1_fold)}"
    gdf, _ = adapters.adapt_folds(feats)
    geometry_ok = _multiset(gdf) == _multiset(l1_fold)
    if not geometry_ok:
        return False, f"folds={len(feats)}，几何多重集不一致"

    evidence = {}
    from matplotlib import pyplot as plt
    from .pdf_writer import render_fold_layer
    fig, ax = plt.subplots()
    try:
        render_fold_layer(ax, gdf, render_evidence=evidence)
    finally:
        plt.close(fig)
    records = evidence.get("folds") or []
    problems = []
    for rec in records:
        profile = rec.get("profile")
        closure = rec.get("geometry_closure")
        mode = rec.get("render_mode")
        if profile not in ("anticline", "syncline", "pending"):
            problems.append(f"非法profile={profile}")
        if closure == "closed":
            if mode != "neutral_closed" or rec.get("lens_patches") \
                    or rec.get("directional_arrow_lines"):
                problems.append(f"闭合误入开放轴={rec.get('feature_id')}")
        elif profile == "pending":
            if mode != "neutral_pending" or rec.get("lens_patches") \
                    or rec.get("directional_arrow_lines"):
                problems.append(f"pending误入方向轴={rec.get('feature_id')}")
        else:
            expected = f"{profile}_open_axis"
            if mode != expected:
                problems.append(f"profile/分支不符={rec.get('feature_id')}:{mode}")
    identities = {str(rec.get("feature_id") or "") for rec in records}
    if len(identities) != len(feats):
        problems.append(f"渲染要素身份数={len(identities)}/{len(feats)}")
    detail = (f"folds={len(feats)}，几何={'=' if geometry_ok else '≠'}，"
              f"pending={sum(r.get('profile') == 'pending' for r in records)}，"
              f"闭合={sum(r.get('geometry_closure') == 'closed' for r in records)}，"
              f"问题={len(problems)}")
    if problems:
        detail += "（" + "；".join(problems[:4]) + "）"
    return not problems, detail


def check_consistency(lite_dir: str | Path,
                      l1_dir: str | Path,
                      color_mapping_path: str | Path,
                      expect_counts: tuple = (713, 1316, 310, 305),
                      ) -> tuple[bool, list[str]]:
    """8 项前置一致性断言。返回 (ok, 行报告)。

    expect_counts: (面, 界线, 断层, 产状)——由图幅注册表提供；
    英吉沙 (808,1199,289,165)。其余断言全数据驱动。
    """
    lines: list[str] = []
    ok_all = True

    def rep(tag: str, ok: bool, detail: str):
        nonlocal ok_all
        ok_all = ok_all and ok
        lines.append(f"[{'PASS' if ok else 'FAIL'}] {tag} — {detail}")

    l1_dir = Path(l1_dir)
    l1_poly = gpd.read_file(l1_dir / "polygons.geojson")
    # 空码面元剔除对齐（2026-10-05 td 案）：build 对 QDUECC_eff 空行
    # （原始 WP 无代号面）不发射 MF——L1 侧同口径过滤
    l1_poly = l1_poly[l1_poly["QDUECC_eff"].astype(str).str.strip() != ""]
    l1_bnd = gpd.read_file(l1_dir / "boundaries.geojson")
    l1_flt = gpd.read_file(l1_dir / "faults.geojson")
    l1_att = gpd.read_file(l1_dir / "attitude.geojson")
    # 与assemble_attitudes同构：已确认空间位置错误保留在L1，但不进入Lite。
    l1_att = l1_att[l1_att["status"].astype(str) != "excluded"]

    # 与 build 共用 DecisionRecord 语义过滤：显式未决 Contact 不被旧 skip_fault
    # 码值误删；水体/冰雪标签也按产品语义而不是旧 L1 标签判定。
    from ..convert import config as _config
    conv8 = filter_contact_l1(l1_bnd, _config.SHEET_KEY, l1_dir.parent.parent)

    feats_u = sources.load_lite_features(lite_dir, "geologic_unit_view")
    feats_c = sources.load_lite_features(lite_dir, "contact_view")
    feats_s = sources.load_lite_features(lite_dir, "shear_displacement_structure_view")
    feats_a = sources.load_lite_features(lite_dir, "site_observation_view")

    # ① 计数
    counts = (len(feats_u), len(feats_c), len(feats_s), len(feats_a))
    if expect_counts is None:
        # 无预设期望画像（fleet 新幅）：计数仅报告——GML↔L1 一致性由
        # C2 几何多重集及后续数据驱动断言承担（2026-10-17 测试集 20 幅案）
        rep("C1 要素计数（无期望画像，仅报告）", True,
            f"面/界线/断层/产状 = {counts}（L1 侧 {len(l1_poly)}/{len(conv8)}/{len(l1_flt)}/{len(l1_att)}）")
        _exp = (None, None, None, None)
    else:
        rep("C1 要素计数", counts == expect_counts,
            f"面/界线/断层/产状 = {counts}（L1 侧 {len(l1_poly)}/{len(conv8)}/{len(l1_flt)}/{len(l1_att)}，"
            f"期望 {expect_counts}）")
        _exp = expect_counts

    # 适配（供后续断言复用）
    rmap = build_reverse_unit_map(color_mapping_path)
    from .codemap import zorder_table
    gdf_u, rep_u = adapters.adapt_geologic_units(feats_u, rmap, zorder_table())
    gdf_c, _ = adapters.adapt_contacts(feats_c)
    gdf_s, _ = adapters.adapt_shear_structures(feats_s)
    gdf_a, rep_a = adapters.adapt_site_observations(feats_a)

    # ② 几何多重集相等
    geo_ok = True
    details = []
    for name, a_gdf, b_gdf in (("面", gdf_u, l1_poly), ("界线", gdf_c, conv8),
                               ("断层", gdf_s, l1_flt), ("产状", gdf_a, l1_att)):
        ka, kb = _multiset(a_gdf), _multiset(b_gdf)
        same = ka == kb
        geo_ok = geo_ok and same
        details.append(f"{name}{'=' if same else '≠'}({sum(ka.values())}/{sum(kb.values())})")
    rep("C2 几何多重集相等@1e-12", geo_ok, " ".join(details))

    # ③ 面色逐要素 == 反查 rgb（适配器报告）
    bad = rep_u.get("symbolizer_mismatch") or []
    unm = rep_u.get("unmapped") or []
    rep("C3 面色 genericSymbolizer==反查 rgb", not bad and not unm,
        f"mismatch={len(bad)} unmapped={unm[:5]}（{len(gdf_u)}"
        f"{'/' + str(_exp[0]) if _exp[0] is not None else ''}）")

    # ④ SDS.name == L1.GZEAB（语义 sds id join，2026-10-02 裁定）
    from ..convert import ids as _ids
    _seg_ord = _ids.fault_seg_ordinals(l1_flt)
    l1_name = {}
    for _, r in l1_flt.iterrows():
        v = r.get("GZEAB")
        v = "" if v is None or str(v).strip().lower() in ("nan", "none") else str(v).strip()
        l1_name[f"{r['fault_id']}.{_seg_ord[int(r['_src_id'])][1]}"] = v
    n_hit = n_tot = 0
    for _, r in gdf_s.iterrows():
        fid = str(r["FEATUREID"])
        if l1_name.get(fid):
            n_tot += 1
            n_hit += int(str(r["GZEAB"]) == l1_name[fid])
    rep("C4 SDS.name==L1.GZEAB", n_hit == n_tot,
        f"{n_hit}/{n_tot} 非空名一致（Lite 空名 {int((gdf_s['GZEAB']=='').sum())}）")

    # ⑤ 产状角度（点位键 join：GZBBAC + GZBBAD 区间 == L1）
    # 双侧共用共享区间解析器：区间比较上下限，不再对 '35–40' float() 失败后跳过；
    # 任一侧有有效测量而另一侧缺测/非法即判失配，缺测绝不冒充 0°。
    def _dip_interval(row, *, adapted: bool):
        if adapted:
            m, _ = adapters.classify_dip_value(row.get("dip"))
            if m is None:
                m, _ = adapters.classify_dip_value(row.get("dip_raw"))
            if m is None:
                return None
            hi_v = row.get("dip_hi")
            if hi_v is not None and not gpd.pd.isna(hi_v):
                hi_m, _ = adapters.classify_dip_value(hi_v)
                if hi_m is None or hi_m.is_range or hi_m.lower < m.lower:
                    return "invalid"
                return (float(m.lower), float(hi_m.lower))
            return (float(m.lower), float(m.lower))
        m, _ = adapters.classify_dip_value(row.get("GZBBAD"))
        if m is None:
            return None
        return (float(m.lower), float(m.lower if m.upper is None else m.upper))

    l1_att_map = {}
    for _, r in l1_att.iterrows():
        g = r.geometry
        l1_att_map[(round(g.x, 9), round(g.y, 9))] = (
            float(r["GZBBAC"]) % 360.0, _dip_interval(r, adapted=False))
    n_bad = n_miss = n_range = n_missing_dip = 0
    for _, r in gdf_a.iterrows():
        k = (round(r.geometry.x, 9), round(r.geometry.y, 9))
        if k not in l1_att_map:
            n_miss += 1
            continue
        az, l1_iv = l1_att_map[k]
        # 单位圆规范化同口径（build 侧 GZBBAC%360；360≡0，奥依亚依拉克 1 点首遇）
        if abs((r["dip_az"] % 360.0) - az) > 1e-6:
            n_bad += 1
            continue
        lite_iv = _dip_interval(r, adapted=True)
        if l1_iv is not None and l1_iv[0] != l1_iv[1]:
            n_range += 1
        if lite_iv is None or l1_iv is None:
            if lite_iv != l1_iv:
                n_bad += 1
            else:
                # 双侧均无有效倾角（缺测或原生畸形已登记）→ 位置/倾向保留
                n_missing_dip += 1
            continue
        if lite_iv == "invalid" or abs(lite_iv[0] - l1_iv[0]) > 1e-6 \
                or abs(lite_iv[1] - l1_iv[1]) > 1e-6:
            n_bad += 1
            continue
        # 规范化注记列与数值区间一致（防标签与数值分叉）
        if "dip_label" in r:
            expected_lbl = (f"{lite_iv[0]:g}–{lite_iv[1]:g}"
                            if lite_iv[0] != lite_iv[1] else f"{lite_iv[0]:g}")
            if str(r.get("dip_label") or "") != expected_lbl:
                n_bad += 1
    bad_dip_n = int(rep_a.get("bad_dip") or 0)
    rep("C5 产状角度一致", n_bad == 0 and n_miss == 0 and bad_dip_n == 0,
        f"mismatch={n_bad} missing={n_miss} ranges={n_range}"
        f" missing_dip={n_missing_dip} bad_dip={bad_dip_n}（{len(gdf_a)}"
        f"{'/' + str(_exp[3]) if _exp[3] is not None else ''}）")

    # ⑥ 产品语义分布一致。L1 是标定原标签层；codebook 人工裁定或
    # decisive 视觉证据可在接口二合法改变产品语义，因此 C6 必须先用同一
    # 权威梯求出期望产品标签，再与 Lite 比较，不能把这类纠错误报成漂移。
    dist_s = Counter(gdf_s["structural_type"])
    dist_c = Counter(gdf_c["sem_label"])
    dist_s_l1, dist_c_l1, n_s_resolved, n_c_resolved, semantic_s_by_id, semantic_c_by_id = \
        _expected_product_semantics(
            conv8, l1_flt, l1_dir.parent.parent, with_ids=True)
    from ..convert import ids as _ids
    native_c_ids = _ids.contact_ids(l1_bnd)
    fault_ord = _ids.fault_seg_ordinals(l1_flt)
    expected_c = {native_c_ids[idx]: value for idx, value in semantic_c_by_id.items()
                  if idx in native_c_ids}
    expected_s = {_ids.sds_id(*fault_ord[idx]): value
                  for idx, value in semantic_s_by_id.items() if idx in fault_ord}
    actual_c = {str(row["contact_id"]): str(row["sem_label"])
                for _, row in gdf_c.iterrows()}
    actual_s = {str(row["FEATUREID"]): str(row["structural_type"])
                for _, row in gdf_s.iterrows()}
    identity_issues = (semantic_identity_mismatches(actual_s, expected_s)
                       + semantic_identity_mismatches(actual_c, expected_c))
    duplicate_ids = ((len(gdf_s) - len(actual_s)) + (len(gdf_c) - len(actual_c)))
    c6_ok = (dist_s == dist_s_l1 and dist_c == dist_c_l1
             and not identity_issues and duplicate_ids == 0)
    rep("C6 产品语义逐要素一致（codebook/视觉证据解析后）", c6_ok,
        f"SDS {'=' if dist_s == dist_s_l1 else '≠'}"
        f"（解析 {n_s_resolved}） / Contact "
        f"{'=' if dist_c == dist_c_l1 else '≠'}（解析 {n_c_resolved}）；"
        f"逐ID问题={len(identity_issues)} 重复ID={duplicate_ids} "
        f"样例={identity_issues[:3]}")

    # C7 断层产状测量点视图（09-27 裁定新增）：计数=b 数；点位==L1 独立重算垂足
    import json as _json
    from shapely.geometry import Point as _Pt
    fp_path = Path(lite_dir) / "fault_attitude_point_view.geojson"
    if fp_path.exists():
        fp = _json.loads(fp_path.read_text(encoding="utf-8"))
        feats = fp.get("features", [])
        l1_fl = gpd.read_file(l1_dir / "faults.geojson")
        l1_fa_x = gpd.read_file(l1_dir / "fault_aux.geojson")
        if len(l1_fa_x) == 0:
            # 空辅助点层（2026-10-17 柯坪案：0 点层文件丢失列 schema、
            # KeyError _src_id）——b 期望 0，视图亦应空
            rep("C7 测量点视图一致（计数/垂足）", len(feats) == 0,
                f"view={len(feats)}/0 错位=0")
        else:
            l1_fa_x["_src_id"] = l1_fa_x["_src_id"].astype(int)
            b_sub = l1_fa_x[(l1_fa_x["kind"] == "symbol")
                            & (l1_fa_x["sub_no"].astype(str).str.replace(".0", "", regex=False) == "1894")
                            & (l1_fa_x["status"].astype(str) == "normal")]
            n_view = len(feats)
            pos_bad = 0
            # 垂足坐标多重集比对（语义 id 下不复用 URI 解析，2026-10-02 裁定）
            from collections import Counter as _Counter
            expect_feet = _Counter()
            for _, r in b_sub.iterrows():
                seg_geom = l1_fl.geometry.iloc[int(r["seg_idx"])]
                expect = seg_geom.interpolate(seg_geom.project(r.geometry))
                expect_feet[(round(expect.x, 9), round(expect.y, 9))] += 1
            for ft in feats:
                gx, gy = ft["geometry"]["coordinates"][:2]
                key = (round(gx, 9), round(gy, 9))
                if expect_feet[key] <= 0:
                    pos_bad += 1
                else:
                    expect_feet[key] -= 1
            rep("C7 测量点视图一致（计数/垂足）",
                n_view == len(b_sub) and pos_bad == 0,
                f"view={n_view}/{len(b_sub)} 错位={pos_bad}")
    else:
        rep("C7 测量点视图一致（计数/垂足）", False, "fault_attitude_point_view.geojson 缺失")

    fold_ok, fold_detail = check_fold_render_consistency(lite_dir, l1_dir)
    rep("C8 褶皱语义渲染一致（几何/profile/pending/闭合）", fold_ok, fold_detail)

    return ok_all, lines


# ================= 镜像渲染对账（P2） =================

LAYER_TABLE_L1 = [
    ("polygons", "polygon|merged", "polygon", 2),
    ("boundaries", "boundary|LDZOFBA002.WL", "boundary", 10),
    ("fold", "fold|LDZOFBA005.WL", "fold", 14),
    ("faults", "fault|LDZOFBA003.WL", "fault", 15),
    ("fossil", "fossil|LDZOFBB099.WT", "fossil", 17),
    ("mudvolcano", "mudvolcano|LDZOFBB099.WT", "mudvolcano", 17),
    ("attitude", "attitude|LDZOFBA016.WT", "attitude", 18),
]


def assemble_l1_map(l1_dir: str | Path, bbox, *, dpi: int = 200):
    """L1 侧镜像装配 + 中性化（仅改数据列，绘制路径不动）。

    中性化：faults GZEEB:=gzeeb_eff、删 GZEEE 列；boundaries 保 younger_side
    （双侧同用标定列，null → 双侧同探针）
    列（两侧均现场计算）；保留 10/81 码行（10 静默跳过、81 归 M1）；
    attitude 保留 sem_type（差异归 M3）；polygons 不动（zorder 稳定排序）。
    """
    import geopandas as gpd
    import numpy as np
    from geosciml4china.render import Layer, Map

    l1_dir = Path(l1_dir)
    m = Map(title="L1 镜像", figsize=(24.0, 16.0), dpi=dpi)
    for theme, lname, role, z in LAYER_TABLE_L1:
        fp = l1_dir / f"{theme}.geojson"
        if not fp.exists():
            continue  # 可选主题（mudvolcano 仅库尔干；缺主题不破坏对账）
        g = gpd.read_file(fp)
        if theme == "polygons":
            g = g.sort_values("zorder", kind="stable")
        elif theme == "faults":
            g = g.copy()
            g["GZEEB"] = (g["gzeeb_eff"].astype(str)
                          .str.replace(".0", "", regex=False).str.zfill(2))
            g = g.drop(columns=[c for c in ("GZEEE",) if c in g.columns])
        elif theme in ("boundaries", "attitude"):
            # B1/D4：双侧同口径剔除已确认制图误差行；产状点仍留在L1供审计。
            g = g[g["status"].astype(str) != "excluded"]
        m.add_layer(Layer(name=lname, geodataframe=g, zorder=z, role=role))
    m.bbox = bbox
    # 比例尺锚定画布与 GeoSciML 侧同源（样式尺寸跨幅固定——build_geosciml_map
    # figsize=None 时同此锚定；两侧画布尺寸必须逐位一致，否则像素差分失真）
    from .map_builder import _scale_anchored_figsize
    m.figsize = _scale_anchored_figsize(bbox, dpi)
    return m


def shared_bbox(l1_dir: str | Path, margin: float = 0.05):
    """bbox 单源计算（L1 四层并集+margin）——同一个 tuple 塞两侧（R12）。"""
    import geopandas as gpd
    import numpy as np
    l1_dir = Path(l1_dir)
    bs = []
    for theme, *_ in LAYER_TABLE_L1:
        fp = l1_dir / f"{theme}.geojson"
        if fp.exists():
            bs.append(gpd.read_file(fp).total_bounds)
    B = np.array(bs)
    minx, miny = B[:, 0].min(), B[:, 1].min()
    maxx, maxy = B[:, 2].max(), B[:, 3].max()
    dx, dy = (maxx - minx) * margin, (maxy - miny) * margin
    return (minx - dx, miny - dy, maxx + dx, maxy + dy)


def run_mirror(lite_dir: str | Path, l1_dir: str | Path, out_dir: str | Path,
               *, dpi: int = 200, color_mapping_path: str | Path,
               fault_styles_path: str | Path, svg_registry: str | Path,
               channel_tol: int = 8) -> tuple[bool, dict]:
    """双数据源同路径渲染 + 像素差分 + 掩膜归类。硬门 unclassified==0。

    掩膜仿射从实际渲染的 ax.transData 捕获（savefig 探针）——
    各向异性布局教训：不得手算等比满幅仿射（2026-09-27）。
    """
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_pdf import PdfPages

    from geosciml4china.render import render_map_to_pdf
    from geosciml4china.render import pdf_writer as _pw
    from geosciml4china.render.pattern_engine import set_svg_pattern_registry_path

    from . import diff as _diff
    from . import masks as _masks
    from .map_builder import build_geosciml_map

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    set_svg_pattern_registry_path(svg_registry)
    bbox = shared_bbox(l1_dir)

    # savefig 探针：捕获每次 render_map_to_pdf 的真实 transData
    captured: list[dict] = []
    _orig_sf = PdfPages.savefig

    def _spy(self, figure=None, **kwargs):
        import matplotlib.pyplot as plt
        fig = figure or plt.gcf()
        ax = fig.axes[0]
        captured.append({"trans": ax.transData, "fig_dpi": float(fig.dpi)})
        return _orig_sf(self, figure, **kwargs)

    PdfPages.savefig = _spy
    try:
        assert getattr(_pw, "_fault_type_overrides", {}) in ({}, None), "R2 全局态污染"
        m1 = assemble_l1_map(l1_dir, bbox, dpi=dpi)
        png1 = out_dir / "_mirror_l1.png"
        render_map_to_pdf(m1, out_dir / "_mirror_l1.pdf",
                          color_mapping_path=color_mapping_path,
                          fault_styles_path=fault_styles_path, bare=True)
        print("L1 侧渲染完成")

        assert getattr(_pw, "_fault_type_overrides", {}) in ({}, None), "R2 全局态污染"
        m2, _ = build_geosciml_map(lite_dir, bbox=bbox, dpi=dpi,
                                   color_mapping_path=color_mapping_path)
        png2 = out_dir / "_mirror_geosciml.png"
        render_map_to_pdf(m2, out_dir / "_mirror_geosciml.pdf",
                          color_mapping_path=color_mapping_path,
                          fault_styles_path=fault_styles_path, bare=True)
        print("GeoSciML 侧渲染完成")
    finally:
        PdfPages.savefig = _orig_sf

    mism, shape = _diff.pixel_diff(png1, png2, channel_tol=channel_tol)
    assert captured, "transData 捕获失败（savefig 探针未触发）"
    cap = captured[0]
    to_px = _masks.RenderTransform(cap["trans"], cap["fig_dpi"], float(dpi), shape)
    import geopandas as gpd
    l1_bnd = gpd.read_file(Path(l1_dir) / "boundaries.geojson")
    l1_att = gpd.read_file(Path(l1_dir) / "attitude.geojson")
    masks = _masks.build_masks(l1_bnd, l1_att, to_px, shape)
    res = _diff.classify(mism, masks)
    rest = res.pop("_rest_mask")
    meta = {"shape": shape, "dpi": dpi, "channel_tol": channel_tol,
            "bbox": bbox, "lite_dir": str(lite_dir), "l1_dir": str(l1_dir)}
    _diff.write_diff_heat(png1, mism, rest, out_dir / "_geosciml_render_diff.png")
    _diff.write_report(res, out_dir / "_geosciml_render_reconcile.json",
                       out_dir / "_geosciml_render_reconcile.md", meta)
    ok = res["unclassified"] == 0
    print(f"镜像差分: mismatch={res['total_mismatch']} "
          f"classes={res['classes']} unclassified={res['unclassified']}"
          f" → {'PASS' if ok else 'FAIL'}")
    res["meta"] = meta
    return ok, res
