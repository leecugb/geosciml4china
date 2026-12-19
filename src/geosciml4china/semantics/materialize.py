"""L1 物化器：L0 GeoJSON + 正典/覆盖 → 语义 GeoJSON（2026-09-23 架构重构）。

把自支持判别系统产出的语义**内化进要素属性**（同步生成基于地质语义的
GeoJSON）：
- polygons：四 WP 合并 + strata_class + QDUECC_eff（polygon 覆盖库应用，
  含 expect 防漂移守卫，经 pdf_writer.corrected_polygon_code 复用）+ age_rank；
- boundaries：GZBD_eff/标定语义/侧别（=现行 _gzbd_semantic_interpretation.csv
  + _boundary_sides.csv + gzbd_overrides 的 side_overrides/cartographic_errors）；
- faults：fault_entities[_yingjisha].csv 全列内化（归组/级别/产状判别）；
- fault_aux：assoc CSV 逐列内化（kind/sub_no/seg_idx/method/in_band/
  confidence/dip_az/place_az/sem_type/place_dev/dip/paired_b/q_x/q_y +
  库尔干正典列），raw 与 effective 双份（sub_no_raw/angle_raw 保溯源）；
- attitudes/folds/water/fossil/mudvolcano：原始属性 + 图形参数。

知识库/覆盖库/正典 CSV 永远是人裁源本；语义 GeoJSON 恒为派生物（可重建）。
异常点不入 GeoJSON 主集——status=anomaly 标记保留（登记册 CSV 为审计链）。
"""
from __future__ import annotations

import json

from shapely.geometry import Point
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import pandas as pd

from geosciml4china.render.pdf_writer import (
    _unit_age_rank, corrected_polygon_code, load_polygon_overrides)
from geosciml4china.semantics.profile import read_profile

SEMANTICS_VERSION = "1.1.0"  # 2026-09-27：置信度统一切换（S×I×F 框架）

_STRATA_CLASS = {"LDZOFBB001.WP": "sediment", "LDZOFBB002.WP": "volcanic",
                 "LDZOFBB003.WP": "intrusive", "LDZOFBB004.WP": "metamorphic"}
_ZORDER = {"sediment": 4, "volcanic": 3, "intrusive": 2, "metamorphic": 1}


def _l0(sheet_dir: Path, name: str) -> gpd.GeoDataFrame:
    return gpd.read_file(sheet_dir / "geojson" / "L0" / f"{name}.geojson")


def _find(sheet_dir: Path, *rel: str) -> Path | None:
    """按约定寻找载体：sheet_dir 优先，其次 sheet_dir/data。"""
    for r in rel:
        for base in (sheet_dir, sheet_dir / "data"):
            p = base / r
            if p.exists():
                return p
    return None


def _profile_aliases(profile: dict) -> tuple[str, ...]:
    """Return runtime sheet aliases in key-then-code order without file guessing."""
    from geosciml4china.sheets import get_sheet

    key = str(profile.get("sheet") or "")
    try:
        code = str(get_sheet(key).code or "")
    except Exception:
        code = str(profile.get("code") or "")
    return tuple(dict.fromkeys(value for value in (key, code) if value))


def _resolve_profile_artifact(
        sheet_dir: Path, profile: dict, field: str, default: str, template: str,
) -> tuple[Path | None, dict]:
    """Resolve a declared artifact, then current auxchain alias/code products.

    A missing legacy filename must not silently zero a calibrated layer. The
    declared file always wins; generated candidates are tried in deterministic
    alias-then-code order and every resolution is recorded in L1's manifest.
    """
    declared = str(profile.get(field) or default)
    aliases = _profile_aliases(profile)
    candidates = [declared] + [template.format(alias) for alias in aliases]
    candidates = list(dict.fromkeys(candidates))
    resolved = _find(sheet_dir, *candidates)
    if resolved:
        try:
            resolved_name = resolved.relative_to(sheet_dir).as_posix()
        except ValueError:
            resolved_name = str(resolved)
    else:
        resolved_name = ""
    return resolved, {
        "declared": declared, "candidates": candidates,
        "resolved": resolved_name, "fallback_used": bool(resolved_name and resolved_name != declared),
        "missing": resolved is None,
    }


def _synth_key(assoc_p: Path | None) -> str:
    """从 assoc 文件名（fault_aux_<key>.csv）推图幅 key。"""
    if assoc_p is None:
        return ""
    n = assoc_p.name
    if n.startswith("fault_aux_") and n.endswith(".csv"):
        return n[len("fault_aux_"):-len(".csv")]
    return ""


def _write(gdf: gpd.GeoDataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        gdf.to_file(path, driver="GeoJSON", RFC7946="NO",
                    COORDINATE_PRECISION=15)
    except Exception:
        gdf.to_file(path, driver="GeoJSON")


def _base(gdf: gpd.GeoDataFrame, theme: str) -> gpd.GeoDataFrame:
    gdf = gdf.copy()
    gdf["_theme"] = theme
    gdf["semantics_version"] = SEMANTICS_VERSION
    return gdf


def specimen_subset(wt_all, theme: str, profile, calibration) -> gpd.GeoDataFrame:
    """Join calibrated specimen IDs/kind to L0, with declared legacy fallback."""
    if calibration is not None and len(calibration) and "kind" in calibration.columns:
        ids = calibration.loc[calibration["kind"] == theme, "idx"].astype(int)
        return wt_all[wt_all["_src_id"].astype(int).isin(set(ids))].copy()
    default = "化石" if theme == "fossil" else "泥火山"
    configured = (profile.get(f"{theme}_categories") if isinstance(profile, dict)
                  else getattr(profile, f"{theme}_categories", None))
    categories = list(configured or [default])
    return wt_all[wt_all["CHFCEC"].isin(categories)].copy()


# 语义标签归一（2026-10-03 同码继承原则）：已裁定标签的变体形式
# （「角度不整合界线」→「角度不整合」）归一为码义规范标签；「（先验
# 建议→xx）」待裁定标签保持原样（裁定前不改写）
_SEM_NORM = {"角度不整合界线": "角度不整合",
             "平行不整合界线": "平行不整合",
             # 2026-10-04 GZBD=16 案：三检核定标签「推测地质界线
             # （覆盖区延伸段）」归一为标准语义「推测界线」——
             # 下游样式表（推测界线：灰色虚线 [11.1,3.2]）直接命中
             "推测地质界线（覆盖区延伸段）": "推测界线"}


def materialize_sheet(sheet_dir: str | Path) -> dict:
    """L0 + 正典/覆盖 → geojson/L1/<theme>.geojson + l1_manifest.json。"""
    sheet_dir = Path(sheet_dir)
    prof = read_profile(sheet_dir)
    out = sheet_dir / "geojson" / "L1"
    stats = {}

    # ---------- polygons ----------
    frames = []
    ov_path = _find(sheet_dir, "polygon_attribution_overrides.json")
    ov = load_polygon_overrides(ov_path) if ov_path else {"overrides": {}}
    for src, cls in _STRATA_CLASS.items():
        f = sheet_dir / "geojson" / "L0" / f"{src}.geojson"
        if not f.exists():
            continue
        g = gpd.read_file(f)
        g["strata_class"] = cls
        g["zorder"] = _ZORDER[cls]
        frames.append(g)
    if frames:
        poly = pd.concat(frames, ignore_index=True)
        eff, flag = [], []
        for sf, sid, raw in zip(poly["_src_file"], poly["_src_id"],
                                poly["QDUECC"].astype(str)):
            corr = corrected_polygon_code(sf, int(sid), raw, ov) \
                if ov_path else raw
            eff.append(corr)
            flag.append("adjudicated" if corr != raw else "none")
        poly["QDUECC_eff"] = eff
        poly["poly_override"] = flag
        poly["unit_age_rank"] = [_unit_age_rank(c) for c in
                                 poly["QDUECC"].astype(str)]
        poly["status"] = "normal"
        poly = _base(poly, "polygon")
        _write(poly, out / "polygons.geojson")
        stats["polygons"] = len(poly)

    # ---------- boundaries ----------
    f = sheet_dir / "geojson" / "L0" / "LDZOFBA002.WL.geojson"
    if f.exists():
        bnd = gpd.read_file(f)
        interp_p = _find(sheet_dir, "_gzbd_semantic_interpretation.csv")
        gzbd_ov = _find(sheet_dir, "gzbd_overrides.json")
        interp = pd.read_csv(interp_p, dtype=str) if interp_p else pd.DataFrame()
        im = {int(r.idx): r for r in interp.itertuples()} if len(interp) else {}
        side_ov, carto_err = {}, {}
        if gzbd_ov:
            jo = json.loads(gzbd_ov.read_text(encoding="utf-8"))
            side_ov = jo.get("side_overrides", {})
            carto_err = jo.get("cartographic_errors", {})

        # 界线 L1 紧凑模式（2026-09-24 用户定）：类别三元（GZBD 原码 /
        # GZBD_eff 生效码 / sem_label 标定语义）+ verdict（标定状态）+
        # confidence（统一框架 C=S×I×F，2026-09-27 裁定）+ conf_breakdown/
        # conf_band + younger_side（04/24 渲染用）+ status；
        # 原始属性/图形参数/两侧单元清单不内化（标定 CSV 供裁检查阅）
        _CONF_BASE = {"user": 1.0, "adjudicated": 1.0, "user_confirmed": 1.0,
                      "verified": 0.9, "memoir_multi": 0.85, "memoir": 0.8,
                      "consistent": 0.75, "inferred": 0.6, "generic": 0.6,
                      "uncovered": 0.4, "conflict": 0.3}

        def _bnd_conf(status, conf_raw, conf_u=None):
            """统一置信列优先（confidence_u）；缺列回退旧标签映射（P3 切换，
            2026-09-27 对账报告签认）。D4：制图误差剔除行 C=1.0（剔除裁定
            可信），剔除语义由 status=excluded 承载。"""
            if conf_u is not None and str(conf_u) not in ("", "None", "nan"):
                try:
                    return float(conf_u)
                except (TypeError, ValueError):
                    pass
            st = str(status)
            if st == "用户裁定改码":
                return 1.0
            if st == "分歧未裁定":
                return 0.3
            if st.startswith("制图误差"):
                return 0.2
            if st.startswith("未覆盖"):
                return 0.4
            return _CONF_BASE.get(str(conf_raw).lower(), 0.6)

        out_cols = {"GZBD_eff": [], "sem_label": [], "verdict": [],
                    "confidence": [], "conf_breakdown": [], "conf_band": [],
                    "younger_side": [], "status": []}
        for i_raw, gzbd_raw in zip(bnd["_src_id"], bnd["GZBD"]):
            i = int(i_raw)
            it = im.get(i)
            # 首接基线（无解释 CSV）：生效码=原码恒等（2026-09-29 新幅；
            # 否则 GZBD_eff 全 NaN→skip 路由失效+泛洪 pending）
            eff = getattr(it, "GZBD_eff", None) or str(gzbd_raw)
            status_c = getattr(it, "状态", None)
            conf_c = getattr(it, "置信度", None)
            conf_u = getattr(it, "confidence_u", None)
            out_cols["GZBD_eff"].append(eff)
            _sem_raw = getattr(it, "标定语义", None)
            out_cols["sem_label"].append(_SEM_NORM.get(_sem_raw, _sem_raw))
            out_cols["verdict"].append(status_c)
            out_cols["confidence"].append(_bnd_conf(status_c, conf_c, conf_u))
            out_cols["conf_breakdown"].append(
                getattr(it, "conf_breakdown_u", None))
            out_cols["conf_band"].append(getattr(it, "conf_band_u", None))
            sd = side_ov.get(str(i))
            out_cols["younger_side"].append(
                sd if sd else getattr(it, "先验年轻侧", None))
            out_cols["status"].append(
                "excluded" if str(i) in carto_err else "normal")
        keep = ["_src_id", "GZBD", "geometry"]
        for k, v in out_cols.items():
            bnd[k] = v
        bnd = bnd[keep + list(out_cols.keys())].copy()
        bnd["_theme"] = "boundary"
        bnd["semantics_version"] = SEMANTICS_VERSION
        _write(bnd, out / "boundaries.geojson")
        stats["boundaries"] = len(bnd)

    # ---------- faults ----------
    f = sheet_dir / "geojson" / "L0" / "LDZOFBA003.WL.geojson"
    ent_p, ent_source = _resolve_profile_artifact(
        sheet_dir, prof, "entities_csv", "fault_entities.csv", "fault_entities_{}.csv")
    assoc_p, assoc_source = _resolve_profile_artifact(
        sheet_dir, prof, "assoc_csv", "fault_aux_point_association.csv", "fault_aux_{}.csv")
    anom_p, anom_source = _resolve_profile_artifact(
        sheet_dir, prof, "anomaly_csv", "_fault_aux_anomalies.csv",
        "_fault_aux_anomalies_{}.csv")
    auxiliary_sources = {
        "entities_csv": ent_source, "assoc_csv": assoc_source, "anomaly_csv": anom_source}
    if f.exists():
        flt = gpd.read_file(f)
        ent = pd.read_csv(ent_p) if ent_p else pd.DataFrame()
        em = {int(r.seg_idx): r for r in ent.itertuples()} if len(ent) else {}
        ren = {"name": "fault_name", "type": "fault_type",
               "level": "fault_level", "method": "group_method"}
        ecols = ["fault_id", "role", "fault_name", "fault_type", "fault_level",
                 "level_basis", "len_km", "group_method", "aux_verdict",
                 "n_triplets"]
        for c in ecols:
            src_c = {v: k for k, v in ren.items()}.get(c, c)
            flt[c] = [getattr(em.get(int(sid)), src_c, None)
                      if em.get(int(sid)) is not None else None
                      for sid in flt["_src_id"]]
        if not len(ent):
            # 首接基线（无实体表）：fault_name=GZEAB 原字段透传（实体名归组
            # 建立前，名称语义=原始命名字段；英吉沙/库尔干 fault_name 亦
            # 源自 GZEAB 归组）。C4 镜像（SDS.name==L1.GZEAB）基线自洽。
            flt["fault_name"] = [None if str(v).strip() in ("", "nan")
                                 else str(v).strip() for v in flt["GZEAB"]]
        # 断层类别标定接入（2026-09-25 三维分层模型）：gzeeb_eff 生效码 +
        # structural_type/evidence_class/activity 三维 + verdict + confidence；
        # 原始 GZEEB 不改写
        gz_p = _find(sheet_dir, f"_gzeeb_calibration_{prof['sheet']}.csv")
        if gz_p:
            gzcal = pd.read_csv(gz_p, dtype=str)
            gm = {int(r.idx): r for r in gzcal.itertuples()}
            # 统一框架切换（2026-09-27）：confidence 取 confidence_u（统一 C），
            # conf_breakdown/conf_band 同行；缺影子列回退旧 confidence 透传
            has_u = "confidence_u" in gzcal.columns
            for c in ("gzeeb_eff", "structural_type", "evidence_class",
                      "activity", "verdict", "checks",
                      "gzeld", "gzeld_sem"):
                # gzeld/gzeld_sem 内化（2026-10-05 契约审计修复 P1-1）：
                # GZELD 运动学语义随 L1 落地——build 的 movementSense
                # 回退通道消费源（钩对优先、GZELD 兜底）
                flt[c] = [getattr(gm.get(int(sid)), c, None)
                          if gm.get(int(sid)) is not None else None
                          for sid in flt["_src_id"]]
            flt["confidence"] = [
                getattr(gm.get(int(sid)),
                        "confidence_u" if has_u else "confidence", None)
                if gm.get(int(sid)) is not None else None
                for sid in flt["_src_id"]]
            flt["conf_breakdown"] = [
                getattr(gm.get(int(sid)), "conf_breakdown_u", None)
                if gm.get(int(sid)) is not None else None
                for sid in flt["_src_id"]]
            flt["conf_band"] = [
                getattr(gm.get(int(sid)), "conf_band_u", None)
                if gm.get(int(sid)) is not None else None
                for sid in flt["_src_id"]]
        else:
            # 首接基线（无 gzeeb 标定 CSV，2026-09-29 奥依亚依拉克新幅）：
            # L1 schema 稳定——gzeeb_eff=原码恒等、三维/置信列空载、
            # evidence_class=实测（FBA003 即实测断层图层，图层语义）。
            # 标定审计链（三审）接入后本分支自动失效。
            flt["gzeeb_eff"] = flt["GZEEB"].astype(str)
            flt["evidence_class"] = "实测"
            for c in ("structural_type", "activity", "verdict", "checks",
                      "confidence", "conf_breakdown", "conf_band"):
                flt[c] = None
        # 归组置信双通道不混（2026-09-27 方案）：group_conf/group_band 取
        # 归组影子列（链接级最弱继承），faults.confidence 仍属 gzeeb 标定
        if len(ent) and "confidence_u" in ent.columns:
            flt["group_conf"] = [getattr(em.get(int(sid)), "confidence_u", None)
                                 if em.get(int(sid)) is not None else None
                                 for sid in flt["_src_id"]]
            flt["group_band"] = [getattr(em.get(int(sid)), "conf_band_u", None)
                                 if em.get(int(sid)) is not None else None
                                 for sid in flt["_src_id"]]
        flt["status"] = "normal"
        flt = _base(flt, "fault")
        _write(flt, out / "faults.geojson")
        stats["faults"] = len(flt)

    # ---------- fault_aux ----------
    f = sheet_dir / "geojson" / "L0" / "LDZOFBB099.WT.geojson"
    if f.exists():
        wt = gpd.read_file(f)
        aux = wt[wt["CHFCEC"] == prof["aux_filter"]].copy()
        # 线层合成点并入（2026-10-14 LDZOFBB098.WL 补充载体定版）：合成
        # a/b 点仅存在于 assoc CSV 与 _line_aux_synth CSV，L0 BB099 无源行——
        # materialize 显式并入（aux_idx 与 auxchain 注入口径一致：接续
        # len(wt)），后续 assoc 关联循环自然携带其 kind/sub_no/fault_id/
        # angle（b 的 angle=auxchain 按 dip_az 反演）等
        _synth_p = _find(sheet_dir, f"_line_aux_synth_{_synth_key(assoc_p)}.csv")
        if _synth_p:
            _sdf = pd.read_csv(_synth_p)
            _n0 = len(wt)
            _syn_rows = []
            for _k, _sr in _sdf.iterrows():
                _syn_rows.append({
                    "_src_id": _n0 + _k,
                    "symbol_no": 1894 if str(_sr["role"]) == "b" else 1281,
                    "CHFCEC": prof["aux_filter"],
                    "CHFCED": "",
                    "FEATUREID": f"LINE_SYNTH_{int(_sr['synth_id'])}",
                    "point_type": 1,
                    "geometry": Point(float(_sr["lon"]), float(_sr["lat"])),
                })
            if _syn_rows:
                aux = pd.concat(
                    [aux, gpd.GeoDataFrame(_syn_rows, crs=wt.crs,
                                           geometry="geometry")],
                    ignore_index=True)
        assoc = pd.read_csv(assoc_p) if assoc_p else pd.DataFrame()
        am = {int(r.aux_idx): r for r in assoc.itertuples()} \
            if len(assoc) else {}
        anom = set()
        if anom_p:
            # 空表/缺列容忍（2026-10-05 x1 全新项目案）：零异常册可能为
            # 空表头文件（auxchain 空表兜底）或旧空文件——缺 aux_idx 列
            # 即空集（无排除项）
            try:
                _an = pd.read_csv(anom_p, dtype=str)
                anom = {int(x) for x in _an["aux_idx"]
                        if str(x).strip().lstrip("-").isdigit()} \
                    if "aux_idx" in _an.columns else set()
            except Exception:
                anom = set()
        ent = pd.read_csv(ent_p) if ent_p else pd.DataFrame()
        s2f = {int(r.seg_idx): r.fault_id for r in ent.itertuples()} \
            if len(ent) else {}
        assoc_cols = [c for c in (assoc.columns if len(assoc) else [])
                      if c not in ("aux_idx", "angle", "sub_no")]
        n_rows = len(aux)
        data = {c: [None] * n_rows for c in
                ["kind", "sub_no", "angle", "fault_id"] + list(assoc_cols)}
        stat_list = []
        for j, sid_raw in enumerate(aux["_src_id"]):
            sid = int(sid_raw)
            a = am.get(sid)
            if a is not None:
                data["kind"][j] = getattr(a, "kind", None)
                data["sub_no"][j] = getattr(a, "sub_no", None)
                data["angle"][j] = getattr(a, "angle", None)
                sg = getattr(a, "seg_idx", None)
                # 实体链判别（2026-09-29）：assoc 自带 fault_id（实体号）优先；
                # 旧逐段表经 seg_idx→实体映射兜底
                data["fault_id"][j] = (getattr(a, "fault_id", None)
                                       or (s2f.get(int(sg)) if sg == sg else None))
                for c in assoc_cols:
                    data[c][j] = getattr(a, c, None)
                stat_list.append("normal")
            elif sid in anom:
                stat_list.append("anomaly")
            else:
                stat_list.append("unassigned")
        aux["sub_no_raw"] = aux["symbol_no"]
        aux["angle_raw"] = aux["angle"]
        for c, v in data.items():
            aux[c] = v  # angle=assoc 有效角（注释行 None），angle_raw 保原始
        aux["status"] = stat_list
        # 实体收窄（2026-10-02 用户裁定「a 与倾角注释依附于 b 存在，不构成
        # 实体」）：L1 断层产状测量点层只含 b（b_symbol_raw）实体——
        # a（1281）运动学语义已折叠入三联体 verdict（b 的 mode）、注释倾角
        # 已折叠入 b 的 dip、钩符号（238/239）语义在 hooks CSV 与 GML
        # movementSense；其余行不再入层（异常/未归属审计留 assoc 与异常册）
        # b 族已由 auxchain 统一归一为 1894（英吉沙 1851 正典化同构——
        # 「b 符号归一 1894」build 平面装配键），过滤须按归一口径而非
        # 图幅原始子图号
        aux = aux[aux["sub_no"].astype(str).str.replace(".0", "", regex=False)
                  == "1894"]
        aux = _base(aux, "fault_aux")
        _write(aux, out / "fault_aux.geojson")
        stats["fault_aux"] = len(aux)

    # ---------- 其余原始主题 ----------
    for theme, src in (("attitude", "LDZOFBA016.WT"),
                       ("fold", "LDZOFBA005.WL"),
                       ("waterline", "LDLYAAE001.WL"),
                       ("waterpoly", "LDLYAAE002.WP")):
        f = sheet_dir / "geojson" / "L0" / f"{src}.geojson"
        if f.exists():
            g = _base(gpd.read_file(f), theme)
            g["status"] = "normal"
            if theme == "attitude":
                # 产状 L1 紧凑模式（2026-09-24 用户定）：仅保留 类别（GZBBGA 原码
                # + sem_type 有效类型）/ 倾向（GZBBAC）/ 倾角（GZBBAD）/ 置信度
                # （confidence）+ 裁定证据（verdict/host_code）；走向列舍弃
                # （渲染器按 倾向−90° 派生，数据已核验 ⊥ 偏差 0.00°）；
                # 原始 MapGIS 属性与图形参数不内化（标定 CSV 供裁检查阅）
                cal_p = _find(sheet_dir, "_attitude_calibration.csv")
                # 产状字段互换约定（2026-10-17 用户裁定）：互换制幅倾角
                # 实存 GZBBAB——L1 规范列 GZBBAD（倾角）改写为其值，
                # 倾向 GZBBAC 不变；无互换幅零影响。逐点条件：GZBBAD 空的
                # 尾点（克克吐鲁克北 6 点）→ 走向在常规槽、倾角缺失（None）
                if prof.get("attitude_ba_swap"):
                    _sw_ok = g["GZBBAD"].astype(str).str.strip().isin(
                        ("", "nan", "None", "NaN"))
                    g.loc[~_sw_ok, "GZBBAD"] = g.loc[~_sw_ok, "GZBBAB"]
                    g.loc[_sw_ok, "GZBBAD"] = None
                g = g[["_src_id", "GZBBGA", "GZBBAC", "GZBBAD",
                        "geometry"]].copy()
                g["_theme"] = theme
                g["semantics_version"] = SEMANTICS_VERSION
                if cal_p:
                    cal = pd.read_csv(cal_p, dtype=str)
                    cm = {int(r.idx): r for r in cal.itertuples()}
                    # 统一框架切换（2026-09-27）：confidence 取 confidence_u
                    has_u = "confidence_u" in cal.columns
                    # Graphic-resolved linear attitudes carry a semantic trend
                    # derived from the native SLIB initial axis and CCW angle.
                    # Only the derived L1 is changed; native GZBBAC and angle
                    # remain in L0 and the calibration evidence columns.
                    def derived_trend(sid, native_value):
                        value = getattr(cm.get(int(sid)), "graphic_trend", None)
                        if value is None or str(value).strip().lower() in ("", "nan", "none"):
                            return native_value
                        return float(value)
                    g["GZBBAC"] = [derived_trend(sid, value) for sid, value in
                                   zip(g["_src_id"], g["GZBBAC"])]
                    g["sem_type"] = [getattr(cm.get(int(sid)), "sem_type", None)
                                     for sid in g["_src_id"]]
                    g["verdict"] = [getattr(cm.get(int(sid)), "verdict", None)
                                    for sid in g["_src_id"]]
                    g["host_code"] = [getattr(cm.get(int(sid)), "host_code", None)
                                      for sid in g["_src_id"]]
                    g["confidence"] = [
                        getattr(cm.get(int(sid)),
                                "confidence_u" if has_u else "confidence", None)
                        for sid in g["_src_id"]]
                    g["conf_breakdown"] = [
                        getattr(cm.get(int(sid)), "conf_breakdown_u", None)
                        for sid in g["_src_id"]]
                    g["conf_band"] = [
                        getattr(cm.get(int(sid)), "conf_band_u", None)
                        for sid in g["_src_id"]]
                else:
                    # 首接基线（无产状标定 CSV）：schema 稳定，标定列空载
                    for c in ("sem_type", "verdict", "host_code", "confidence",
                              "conf_breakdown", "conf_band"):
                        g[c] = None
                # D4 制图误差剔除（2026-10-16 裁定，I44C001004 尾批案）：
                # 登记册逐点 status=excluded——build 侧跳过不发射；源数据
                # 不改写。支持历史根目录及隔离裁定层 data/attitude_cartographic_errors.json。
                from ..calibrate.attitude_adjudications import load_attitude_cartographic_errors
                _excl_doc, _excl, _excl_entries = load_attitude_cartographic_errors(sheet_dir)
                g["status"] = [
                    "excluded" if int(sid) in _excl else "normal"
                    for sid in g["_src_id"]]
                _write(g, out / f"{theme}.geojson")
                stats[theme] = len(g)
                continue
            _write(g, out / f"{theme}.geojson")
            stats[theme] = len(g)
    # BB099 化石/泥火山子集（2026-09-26 泛化：按类别存在性驱动，双幅通用——
    # 英吉沙化石 40 点（1445 动物×34 + 3021 孢粉×6，三类体系用户裁定），
    # 无泥火山类；库尔干化石 27 + 泥火山 21 不变）
    if f.exists():
        wt_all = gpd.read_file(
            sheet_dir / "geojson" / "L0" / "LDZOFBB099.WT.geojson")
        # 化石标定内化（2026-09-26 _audit_fossils.py）：sem_type/verdict/
        # confidence/host_code 逐点入属性（_src_id=WT 行号锚）
        _fcm = {}
        _fc = None
        _fcp = _find(sheet_dir, f"_fossil_calibration_{prof['sheet']}.csv")
        if _fcp:
            try:
                _fc = pd.read_csv(_fcp, dtype=str)
            except pd.errors.EmptyDataError:
                # 空化石件容忍（2026-10-08 新疆115 泛化：无化石幅的空件）
                _fc = pd.DataFrame()
            _fcm = {int(r.idx): r for r in _fc.itertuples()}
        # 标本类别词（pymapgis 不反向依赖 geosciml4china——本地同值常量，
        # 跨包单源靠约定+审计；2026-10-02 泛化审计）
        for theme in ("fossil", "mudvolcano"):
            g = specimen_subset(wt_all, theme, prof, _fc)
            if len(g):
                g["status"] = "normal"
                # 统一框架切换（2026-09-27）：confidence 取 confidence_u
                _fc_has_u = len(_fcm) and hasattr(
                    next(iter(_fcm.values())), "confidence_u")
                for c in ("sem_type", "verdict", "host_code"):
                    g[c] = [getattr(_fcm.get(int(sid)), c, None)
                            if _fcm.get(int(sid)) is not None else None
                            for sid in g["_src_id"]]
                g["confidence"] = [
                    getattr(_fcm.get(int(sid)),
                            "confidence_u" if _fc_has_u else "confidence", None)
                    if _fcm.get(int(sid)) is not None else None
                    for sid in g["_src_id"]]
                for c, src_c in (("conf_breakdown", "conf_breakdown_u"),
                                 ("conf_band", "conf_band_u")):
                    g[c] = [getattr(_fcm.get(int(sid)), src_c, None)
                            if _fcm.get(int(sid)) is not None else None
                            for sid in g["_src_id"]]
                g = _base(g, theme)
                _write(g, out / f"{theme}.geojson")
                stats[theme] = len(g)

    # ---------- l1_manifest ----------
    man_dir = sheet_dir / "geojson" / "manifest"
    man_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"semantics_version": SEMANTICS_VERSION,
                "producer": "geosciml4china.semantics.materialize",
                "produced_at": datetime.now(timezone.utc).isoformat(),
                "sheet": prof["sheet"], "auxiliary_sources": auxiliary_sources,
                "per_theme": {
                    k: {"file": f"{k}.geojson", "n_features": v}
                    for k, v in stats.items()}}
    (man_dir / "l1_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print("L1 物化:", ", ".join(f"{k}={v}" for k, v in stats.items()))
    return manifest
