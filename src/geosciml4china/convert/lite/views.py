"""GeoSciML Lite view builders (flat properties per view type)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .. import config, model, vocab
from ...semantics.attitude_orientation import ccw_angle_from_trend

NIL = config.NIL_URI


def _rgb_hex(rgb: Optional[List[int]]) -> Optional[str]:
    if not rgb:
        return None
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def geologic_unit_view(mf: model.MappedFeatureRec, unit: model.UnitRec) -> Dict[str, Any]:
    """GeologicUnitView properties (713 polygon MappedFeatures)."""
    props: Dict[str, Any] = {
        "@featureType": "GeologicUnitView",
        "identifier": {"value": mf.uri, "@codeSpace": config.CODE_SPACE},
        "name": unit.name,
        "description": f"{unit.norm} · {unit.layer_role}",
        "geologicUnitType": unit.unittype_term.replace("_", " "),
        "geologicUnitType_uri": vocab.cgi_term("geologicunittype", unit.unittype_term)[0],
        "rank": unit.rank_term,
        # 2026-09-28（F1 解耦）：stylegen 语义源字段——GeoSciML 侧自足携带
        # norm/角色/原码/源图层，样式生成不再回读 MapGIS（原则：与转换解耦）
        "unit_norm": unit.norm,
        "layer_role": unit.layer_role,
        "map_code": mf.map_code,
        "src_file": mf.src_file,
    }
    if unit.compositions:
        comp = unit.compositions[0]
        props["lithology"] = comp.lithology_label
        props["representativeLithology_uri"] = comp.lithology_uri
    else:
        props["representativeLithology_uri"] = NIL
    ev = unit.event
    if ev and ev.older_era:
        era_o = vocab.era(ev.older_era) or {}
        era_y = vocab.era(ev.younger_era) or {}
        zh_o, zh_y = era_o.get("label_zh", ev.older_era), era_y.get("label_zh", ev.younger_era)
        props["geologicHistory"] = zh_o if zh_o == zh_y else f"{zh_o}–{zh_y}"
        props["representativeAge_uri"] = vocab.era_uri(ev.older_era)
        props["representativeOlderAge_uri"] = vocab.era_uri(ev.older_era)
        props["representativeYoungerAge_uri"] = vocab.era_uri(ev.younger_era)
        props["numericOlderAge"] = era_o.get("older_Ma")
        props["numericYoungerAge"] = era_y.get("younger_Ma")
    else:
        props["representativeAge_uri"] = NIL
        props["representativeOlderAge_uri"] = NIL
        props["representativeYoungerAge_uri"] = NIL
    props["source"] = f"1:250000 {config.SHEET_TITLE}"
    props["specification_uri"] = unit.uri
    props["genericSymbolizer"] = _rgb_hex(unit.rgb)
    props["shape"] = mf.geometry
    return props


def contact_view(c: model.ContactRec) -> Dict[str, Any]:
    """ContactView properties (1317 contacts)."""
    if c.decided and c.contacttype_term:
        ct_uri, ct_label = vocab.cgi_term("contacttype", c.contacttype_term)
    else:
        ct_uri, ct_label = NIL, "unknown"
    desc = (c.verdict or "") + (f"；年轻侧 {c.younger_side}" if c.younger_side else "")
    if c.calibration_sem_label and c.calibration_sem_label != c.sem_label:
        desc += f"；标定原标签：{c.calibration_sem_label}"
    if c.note:
        desc += f"；{c.note}"
    props = {
        "@featureType": "ContactView",
        "identifier": {"value": c.uri, "@codeSpace": config.CODE_SPACE},
        "name": c.sem_label or c.code,
        "description": desc or "地质界线",
        "contactType": ct_label,
        "contactType_uri": ct_uri,
        "observationMethod": (c.observation_term or "outcrop_observation").replace("_", " "),
        "specification_uri": c.uri,
        # genericSymbolizer 使用统一权威梯解析后的产品语义标签；
        # 原 L1 标签仅经 calibration_sem_label 进入 description 溯源。
        "genericSymbolizer": c.sem_label or c.code,
        "product_basis": c.product_basis,
        "evidence_status": c.evidence_status,
        "codebook_sample_n": c.codebook_sample_n,
        "inheritance_conflict": c.inheritance_conflict,
        "inheritance_conflict_reason": c.inheritance_conflict_reason,
        "decision_hash": c.decision_hash,
        "shape": c.geometry,
    }
    # 结构化年轻侧（2026-10-02 渲染优化）：04/24 不整合双线须用标定侧
    # （渲染层不再现场探针）；仅 truthy 发射——null 行属性缺席→探针回落
    if c.younger_side:
        props["younger_side"] = c.younger_side
    return props


def sds_view(f: model.FaultRec) -> Dict[str, Any]:
    """ShearDisplacementStructureView properties (310 faults)."""
    if f.faulttype_term:
        ft_uri, ft_label = vocab.cgi_term("faulttype", f.faulttype_term)
    else:
        ft_uri, ft_label = NIL, "unknown"
    desc = f.gzehg or ""
    if f.description_append:
        desc = (desc + "；" if desc else "") + f.description_append
    if f.attitude_note:
        desc = (desc + "；" if desc else "") + f.attitude_note
    if f.slip_sense:
        desc = (desc + "；" if desc else "") +             f"走滑旋向 {f.slip_sense}{f.slip_span}"
    props = {
        "@featureType": "ShearDisplacementStructureView",
        "identifier": {"value": f.uri, "@codeSpace": config.CODE_SPACE},
        # B2 联动（2026-09-28）：name 只载真名——无名断层保持空串（渲染注记
        # 与 L1 侧同口径只标真名；fault_id 回退仅用于 GML 名称槽，不渲染）
        "name": f.fault_name or "",
        "description": desc or "断层",
        "faultType": ft_label,
        "faultType_uri": ft_uri,
        "observationMethod": (f.observation_term or "").replace("_", " "),
        "specification_uri": f.uri,
        # 2026-10-03 转换完全基于地质语义：genericSymbolizer 由 GZEEB 码
        # 改为标定结构语义 structural_type（码不再进入 GeoSciML 语义槽）
        "genericSymbolizer": f.structural_type or "",
        # 证据层出站（2026-10-03：推测断层虚线化接线——渲染器消费本列，
        # 不再依赖覆盖库逐段裁定）
        "evidence_class": f.evidence_class or "",
        # 结构语义层出站（2026-10-03：渲染按地质语义进行——渲染器以本列
        # 优先取样式，码级样式作回退）
        "structural_type": f.structural_type or "",
        "visual_level": f.visual_level or "",
        "attribute_level": f.attribute_level or "",
        "level_relation": f.level_relation or "",
        "product_basis": f.product_basis,
        "evidence_status": f.evidence_status,
        "codebook_sample_n": f.codebook_sample_n,
        "inheritance_conflict": f.inheritance_conflict,
        "inheritance_conflict_reason": f.inheritance_conflict_reason,
        "decision_hash": f.decision_hash,
        "shape": f.geometry,
    }
    if f.deformation_style:
        props["deformationStyle"] = f.deformation_style
        props["tbt_ids"] = f.tbt_ids
    return props


def site_observation_view(
    a: model.AttitudeRec, host_name: Optional[str], host_uri: Optional[str]
) -> Dict[str, Any]:
    """SiteObservationView properties (305 attitudes)."""
    linear = a.structure_kind == "lineation"
    if linear:
        f_uri, f_label = NIL, (a.sem_type or "unknown")
    elif a.foliation_term:
        f_uri, f_label = vocab.foliation_uri(a.foliation_term)
    else:
        f_uri, f_label = NIL, "unknown"
    _dip_text = (f"{a.dip:g}–{a.dip_hi:g}"
                 if a.dip is not None and a.dip_hi is not None
                 else (f"{a.dip:g}" if a.dip is not None else ""))
    _label = ((f"{a.azimuth:.6f}°∠{_dip_text}°" if a.dip is not None
               else f"{a.azimuth:.6f}°") if linear else
              (f"{a.azimuth:g}°∠{_dip_text}°" if a.dip is not None
               else f"{a.azimuth:g}°"))
    symbol_rotation = (int(round(ccw_angle_from_trend(a.visual_family, a.azimuth))) % 360
                       if linear else int(round((a.azimuth - 90.0) % 360.0)))
    props: Dict[str, Any] = {
        "@featureType": "SiteObservationView",
        "identifier": {"value": a.uri, "@codeSpace": config.CODE_SPACE},
        "observationName": f_label,
        "label": _label,
        "observedProperty": "linear orientation" if linear else "planar orientation",
        "observedValue": _dip_text,
        "observedValueUom": "deg",
        "propertyType_uri": f_uri,
        "symbolRotation": symbol_rotation,
        # 2026-10-03 渲染完全基于地质语义：genericSymbolizer 由 GZBBGA 码
        # 改为标定语义 sem_type（宿主裁定规则已定类型；码不再出站）
        "genericSymbolizer": a.sem_type or "",
        "sem_type": a.sem_type,
        "shape": a.geometry,
    }
    if linear:
        props.update({
            "structure_kind": "lineation",
            "trend": a.azimuth,
            "nativeRotationConvention": "E-CCW",
        })
    for field_name in ("visual_family", "visual_status", "visual_semantic",
                       "graphic_ref", "graphic_fingerprint", "graphic_eligibility"):
        value = getattr(a, field_name, "")
        if value:
            props[field_name] = value
    if host_name:
        props["featureOfInterest"] = host_name
        props["featureOfInterest_uri"] = host_uri or NIL
    return props


def fault_measure_point_view(
    plane: model.FaultAuxPlane, sds_uri: str, sds_name: str
) -> Dict[str, Any]:
    """FaultAttitudePointView properties（断层产状测量点，09-27 用户裁定：
    点位=b 到所属段的垂足；b 原始点位不入产品）。

    symbolRotation=dip_az（b 的倾向方位，倾向箭头符号语义）。"""
    az = plane.azimuth
    dip_txt = (f"{plane.dip:g}–{plane.dip_hi:g}"
               if plane.dip is not None and plane.dip_hi is not None
               else (f"{plane.dip:g}" if plane.dip is not None else ""))
    dip_label = (f"{az:g}°∠{dip_txt}°" if dip_txt else f"{az:g}°（仅倾向）")
    props: Dict[str, Any] = {
        "@featureType": "FaultAttitudePointView",
        "identifier": {"value": f"{config.BASE_URI}mappedfeature/fp.{plane.aux_idx}",
                       "@codeSpace": config.CODE_SPACE},
        "observationName": "fault attitude measurement point",
        "label": dip_label,
        "description": plane.mode,
        "observedProperty": "planar orientation",
        "observedValue": dip_txt if dip_txt else "unknown",
        "observedValueUom": "deg",
        "propertyType_uri": "http://resource.geosciml.org/classifier/cgi/planarorientationtype/planar_orientation",
        "symbolRotation": int(round(az)) % 360,
        "genericSymbolizer": "fault_attitude_point",
        "featureOfInterest": sds_name,
        "featureOfInterest_uri": sds_uri,
        "shape": plane.foot,
    }
    return props


def fossil_specimen_view(s) -> Dict[str, Any]:
    """GeologicSpecimenView properties（化石/泥火山产地，2026-09-28 转入）。

    槽位与 geosciml-lite.xsd GeologicSpecimenViewType 对齐：
    identifier/label/description/specimenType/materialClass/source/
    specimenType_uri/materialClass_uri/genericSymbolizer/shape。"""
    host_txt = s.host_name or s.host_norm or "未查明宿主"
    desc = f"{s.sem_type}（{s.kind}产地；宿主 {host_txt}；标定 verdict={s.verdict or '未评'}）"
    if s.note:
        desc += f"；{s.note}"
    return {
        "@featureType": "GeologicSpecimenView",
        "identifier": {"value": s.uri, "@codeSpace": config.CODE_SPACE},
        "label": s.sem_type,
        "description": desc,
        "specimenType": (f"{model.SPECIMEN_KINDS['fossil']}产地"
                         if s.kind == model.SPECIMEN_KINDS["fossil"]
                         else model.SPECIMEN_KINDS["mudvolcano"]),
        "source": "LDZOFBB099.WT（1:25万建造构造图）",
        "specimenType_uri": NIL,
        "materialClass_uri": NIL,
        "genericSymbolizer": str(s.sub_no),
        "symbol_no": int(s.sub_no or 0),   # render_fossil_layer 契约
        "height": float(s.height or 2.0),
        "angle": float(s.angle or 0.0),
        "shape": s.geometry,
    }


def fold_view(f: "model.FoldRec") -> Dict[str, Any]:
    """FoldView properties（褶皱轴线，2026-09-28 接入——2026-10-03 渲染
    完全基于地质语义：出站词表裁定语义 profile（anticline/syncline），
    不再携带 GZCE 码）。"""
    return {
        "@featureType": "FoldView",
        "identifier": {"value": f.uri, "@codeSpace": config.CODE_SPACE},
        "label": f.name or f.feature_id,
        "observationName": "fold axis",
        "genericSymbolizer": f.profile_term or "",
        "profile": f.profile_term or "",
        "shape": f.geometry,
    }
