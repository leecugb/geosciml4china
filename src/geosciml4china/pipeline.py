"""管线三接口（2026-10-06 用户裁定）：geosciml4china 管线整体分三个接口。

  **接口一 prepare**  检验项目文件完整性（11项基础契约＋可选098扩展层预检）+ 完成地质语义
      标定（L0 转换 → 九域自支持标定 → 两相物化 → 缺口报告），生成
      **codebook**（编码-地质语义映射表 JSON，用户可改）。
  **接口二 convert**  按照 codebook 完成 GeoSciML 转换（stylegen → build
      → verify：GML + Lite 六视图 + pending，XSD + 29 业务断言）。
  **接口三 render**   完成 GeoSciML 渲染（DZ/T 0179-2025 样式 + 叠加层 +
      C1-C7 L1 镜像核验）。

接口正交可独立执行（codebook 编辑后只需重跑接口二；产品重建后只需重跑
接口三）；``run_pipeline`` = 三接口顺序编排（向后兼容原 g4c pipeline）。

CLI:
  g4c prepare --sheet K [--skip-convert] [--skip-calibrate-stages]
  g4c convert --sheet K [--accept-portrait]
  g4c census --sheet K             # 只读图形证据普查（低频覆盖率）
  g4c epoch --sheet K              # 显式签发内容哈希纪元
  g4c render  --sheet K [--dpi N] [--no-pattern] [--no-overlay] [--full-extent]
  g4c pipeline --sheet K [全链，参数兼容]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .sheets import get_sheet, list_sheets


def _require_final_entity_table(sheet, profile) -> Path | None:
    """Require the profile entity table only before final calibrated materialization."""
    relative = getattr(profile, "entities_csv", None)
    if not relative:
        return None
    path = Path(relative)
    if not path.is_absolute():
        path = sheet.root / path
    if not path.is_file():
        raise FileNotFoundError(
            f"终态标定物化需要实体表 {path}；请先完成实体归组，"
            "不得用缺失 fault_id 的产品继续转换"
        )
    return path


def _l0_needs_conversion(root: Path) -> bool:
    """Return true for stale *or incomplete* L0 coverage.

    A newly enabled optional source can be older than all existing L0 files;
    timestamp-only checks would then skip conversion forever.  Every current raw
    MapGIS input must have its own L0 GeoJSON before the timestamp comparison.
    """
    l0dir = root / "geojson" / "L0"
    raws = [p for p in root.iterdir()
            if p.is_file() and p.suffix.upper() in (".WL", ".WP", ".WT")
            and not p.name.endswith("~")]
    l0s = list(l0dir.glob("*.geojson")) if l0dir.exists() else []
    if not raws or not l0s:
        return True
    if any(not (l0dir / f"{p.name}.geojson").is_file() for p in raws):
        return True
    return min(p.stat().st_mtime for p in l0s) < max(p.stat().st_mtime for p in raws)


def prepare(sheet_key: str, *, skip_convert=False,
            skip_calibrate_stages=False) -> int:
    """接口一：完整性检验 + 地质语义标定 + codebook 生成。"""
    sh = get_sheet(sheet_key)
    print(f"=== g4c prepare：{sh.title}（{sh.root}）===")

    # ⓪ 图幅预检：11项基础文件＋可选098扩展层；
    # CORE 缺即中止，CONDITIONAL 缺声明登记继续
    from .preflight import check_scope_files, format_report
    ok, rows = check_scope_files(sheet_key)
    print(format_report(sheet_key, rows))
    if not ok:
        failed = [r.fname for r in rows if r.tier == "CORE" and not r.present]
        print(f"!! 预检失败（{', '.join(failed)}），中止")
        return 1

    # ① convert：MapGIS → L0（profile 须在——pymapgis PROFILES 注册驱动）
    if not skip_convert:
        from geosciml4china.semantics import convert_sheet, validate_l0
        from geosciml4china.semantics.profile import PROFILES, write_profile
        if sh.key not in PROFILES:
            print(f"!! 图幅剖面未注册（geosciml4china.semantics.profile.PROFILES 缺 "
                  f"{sh.key!r}）——先注册剖面再跑 prepare")
            return 2
        # 增量跳过须同时满足“每个当前原生文件都有L0”和时间戳不陈旧；
        # 新增可选层（如098）即使mtime较旧，也不能被既有L0遮蔽。
        _stale = _l0_needs_conversion(sh.root)
        if _stale:
            print("① MapGIS → L0 转换")
            convert_sheet(sh.root)
            write_profile(sh.key, sh.root)
            if not validate_l0(sh.root):
                print("!! L0 校验失败，中止")
                return 1
        else:
            print("① 跳过（L0 新于源文件——增量通道；--skip-convert 同效）")
    else:
        print("① 跳过（--skip-convert）")

    # ② 自支持地质语义判别解析（geosciml4china.calibrate 六域全包原生，
    # 2026-10-02 用户对齐定版）——两相物化：基线 L1（实体/辅助链消费源）
    # → 实体/辅助链 → gzeeb/产状/化石/推测断层 → 终态 L1
    from geosciml4china.semantics.materialize import materialize_sheet
    if skip_calibrate_stages:
        print("② 跳过（--skip-calibrate-stages）")
        # 映射表陈旧守卫（2026-10-04 修改-再转化回路）：用户编辑映射表后
        # 须先重跑对应标定域使编辑生效——物化前检测并提醒
        for _map_name, _cal_name, _cmd in (
                (f"code_semantics_map_{sh.key}.csv",
                 f"_gzeeb_calibration_{sh.key}.csv", "calibrate-gzeeb"),
                (f"gzeld_semantics_map_{sh.key}.csv",
                 f"_gzeeb_calibration_{sh.key}.csv", "calibrate-gzeeb"),
                (f"boundary_semantics_map_{sh.key}.csv",
                 f"_gzbd_semantic_interpretation.csv", "calibrate-gzbd")):
            _map_p = sh.root / _map_name
            _cal_p = sh.root / _cal_name
            if _map_p.exists() and _cal_p.exists() \
                    and _map_p.stat().st_mtime > _cal_p.stat().st_mtime + 60:
                print(f"⚠ {_map_name} 新于校准件——若刚编辑映射表，"
                      f"请先重跑 g4c {_cmd} --sheet {sh.key} 再继续"
                      f"（否则本次物化沿用旧语义）")
        print("②b L1 物化")
        materialize_sheet(sh.root)
    else:
        from .calibrate.gzbd import calibrate_boundaries
        from .calibrate.entities import calibrate_entities
        from .calibrate.auxchain import calibrate_auxchain
        from .calibrate.gzeeb import calibrate_faults
        from .calibrate.attitudes import calibrate_attitudes
        from .calibrate.fossils import calibrate_fossils
        from .calibrate.folds import calibrate_folds
        from .calibrate.inferred_faults import calibrate_inferred_faults
        from .calibrate.lineaux import calibrate_lineaux
        from .calibrate.tbt import calibrate_ductile_tbt
        print("② 自支持地质语义判别解析")
        calibrate_boundaries(sh.key)               # 界线（GZBD）
        print("②a 基线 L1 物化（实体/辅助链消费源）")
        materialize_sheet(sh.root)
        calibrate_entities(sh.key)                 # 断层归组（实体；不消费陈旧线层产物）
        calibrate_lineaux(sh.key)                  # 可选098：线层a/b合成点＋走滑钩
        calibrate_auxchain(sh.key)                 # 原生点＋线层合成点共用辅助链
        calibrate_ductile_tbt(sh.key)              # 可选098韧性t-b-t（独立deformationStyle）
        calibrate_entities(sh.key,                 # aux＋线层走滑写回（A1）
                          triplets_csv=f"_fault_triplets_{sh.key}.csv",
                          triplet_attitude_csv=f"_fault_triplets_{sh.key}.csv",
                          slip_csv=f"_line_aux_slip_{sh.key}.csv")
        from .calibrate.fault_contact_activity import \
            calibrate_fault_contact_activity
        calibrate_fault_contact_activity(sh.key)   # 断裂接触审计兜底（活动断层判别；
        # 2026-10-02 A7：置于实体归组之后——候选归因需 fault_entities 表）
        calibrate_faults(sh.key)                   # 断层三维（GZEEB）
        calibrate_attitudes(sh.key)                # 产状类型
        calibrate_fossils(sh.key)                  # 化石/泥火山
        calibrate_folds(sh.key)                    # 褶皱（默认词表码义先验；
        # 逐要素人工褶皱轴裁定经标定CSV进入Codebook fold_products，未注册码
        # 与其他同码要素保持待裁定，不进行码级多数回填）
        calibrate_inferred_faults(sh.key)          # 推测断层（覆盖度核定）
        print("②b 终态 L1 物化（语义标定写回 geojson/L1）")
        from .semantics.profile import PROFILES as _FINAL_PROFILES
        _require_final_entity_table(sh, _FINAL_PROFILES.get(sh.key))
        materialize_sheet(sh.root)

    # ②c 缺口报告（2026-10-03 用户裁定：缺口兜底保障管线 + 文字报告
    # + 单要素渲染配图，供后期专家裁决）——两条路径汇聚点统一执行
    # （2026-10-04 再审修复：原仅全标定分支调用，--skip-calibrate-stages
    # 路径从不刷新——编辑-再转化回路迭代裁定时核验卡陈旧）
    from .render.gap_report import build_gap_report
    build_gap_report(sh.key)

    # ②d codebook（2026-10-06 用户裁定：校准完成后以 JSON 输出编码-地质
    # 语义映射表；用户可改 JSON；后续 GeoSciML 转换建立在 codebook 上——
    # 这个 JSON 就是 codebook。用户编辑跨轮保留；两路径汇聚点统一生成）
    from .calibrate.codebook import build_codebook, summary as _cb_summary
    print("②d codebook（编码-地质语义映射表 JSON = codebook）")
    print(_cb_summary(build_codebook(sh.key)))
    # 图形/自支持 → 逐要素 DecisionRecord → 更新 codebook 分布。
    # 转换阶段只读取冻结决策库，不再重新标定。
    from .calibrate.decisions import build_decision_store
    print("②d2 逐要素 DecisionRecord（不可变决策快照）")
    _ds = build_decision_store(sh.key)
    print(f"   decisions: {len(_ds['decisions'])}；sha256={_ds['store_sha256'][:16]}")
    print("②d3 codebook 模型更新（DecisionRecord 分布 MLE）")
    print(_cb_summary(build_codebook(sh.key)))
    from .calibrate.decisions import finalize_decision_store_codebook_link
    _linked = finalize_decision_store_codebook_link(sh.key)
    print("②d3b 标定版本链接（最终codebook规范JSON哈希）: "
          f"{_linked['model']['sha256'][:16]}")
    from .calibrate.quality import build_source_quality
    _quality = build_source_quality(sh.key)
    print("②d4 MapGIS 源结构质量（candidate/confirmed/unresolved分账）: "
          f"{len(_quality['records'])} 条")

    # ②e codebook 置信度文件（2026-10-07 用户裁定配套）：只读标定统计
    # 档案——机械汇总既有标定 CSV（不重算），与 codebook 同批纪元
    from .calibrate.confidence import build_confidence, summary as _cf_summary
    print("②e codebook 置信度文件（只读标定统计档案）")
    print(_cf_summary(build_confidence(sh.key)))

    # ②f 图形证据普查（只读标定 CSV，不重算语义）：低频编码的直接证据
    # 覆盖率与歧义/失败状态随本批纪元归档。
    from .calibrate.census import build_graphic_census, summary as _gc_summary
    print("②f 图形证据普查（低频编码覆盖率；只读标定 CSV）")
    print(_gc_summary(build_graphic_census(sh.key)))
    return 0


def convert(sheet_key: str, *, accept_portrait=False,
            allow_legacy_missing_decision_store=False) -> int:
    """接口二：WP引导 → build → 本轮Lite样式定版 → verify。"""
    sh = get_sheet(sheet_key)
    print(f"=== g4c convert：{sh.title}（按 codebook 转换 GeoSciML）===")

    # A present DecisionStore certifies a calibrated project and makes the final
    # codebook indispensable. Fail before stylegen/build; only a wholly absent
    # store retains the declared legacy compatibility route.
    from .convert.decisions import require_store as _require_decision_snapshot
    snapshot = _require_decision_snapshot(
        sh.root, sheet_key,
        allow_legacy_missing=allow_legacy_missing_decision_store,
    )
    if snapshot is None:
        print("!! 显式旧项目兼容：DecisionStore 整库缺席，产品不得标记为当前标定快照")

    # ③a 当前WP引导：build的单元源仍消费面元映射，首接不能删除本步骤；
    # 这里只建立当前原生输入的引导样式，绝不读取上一轮Lite。
    from .render import stylegen as _sg
    print("③a 面元样式引导（当前WP；build单元源）")
    mapping, report, pending = _sg.generate(
        sheet_key, _sg.Lib(), _sg.load_overrides(sheet_key), source="wp")
    _sg.write_outputs(sheet_key, mapping, report, pending)

    # ③b build：生成当前轮GML/Lite。
    from .convert import build as _build
    print("③ GeoSciML build")
    _saved = sys.argv
    sys.argv = ["g4c build", "--sheet", sheet_key]
    if allow_legacy_missing_decision_store:
        sys.argv.append("--allow-legacy-missing-decision-store")
    try:
        if _build.main() != 0:
            return 1
    finally:
        sys.argv = _saved

    # ④ WP只作build前引导；面元与断层最终样式均由本轮Lite定版。
    print("④ 面元样式生成（本轮lite语义源）")
    mapping, report, pending = _sg.generate(
        sheet_key, _sg.Lib(), _sg.load_overrides(sheet_key), source="lite")
    _sg.write_outputs(sheet_key, mapping, report, pending)

    from .render import stylegen_fault as _sgf
    out_f = _sgf.generate(sheet_key, _sgf.load_overrides(sheet_key))
    Path(sh.fault_styles_generated).write_text(
        json.dumps(out_f, ensure_ascii=False, indent=2), encoding="utf-8")

    # ⑤ verify
    from .convert import verify as _verify
    print("⑤ verify")
    _saved = sys.argv
    sys.argv = ["g4c verify", "--sheet", sheet_key]
    if allow_legacy_missing_decision_store:
        sys.argv.append("--allow-legacy-missing-decision-store")
    if accept_portrait:
        sys.argv.append("--accept-portrait")
    try:
        rc = _verify.main()
    finally:
        sys.argv = _saved

    # ⑥ 内容哈希纪元（即使 verify 有未决 FAIL 也如实归档；不把 FAIL 改成通过）
    from .convert.epoch import build_epoch_manifest, summary as _epoch_summary
    print("⑥ 内容哈希纪元（L0/L1/标定/codebook → GML/Lite/样式）")
    print(_epoch_summary(build_epoch_manifest(sheet_key)))
    return rc


def render_stage(sheet_key: str, *, dpi=200, no_pattern=False,
                 target_crs=None, source_crs=None, zone_width=6,
                 output_scale_denominator=None, scale_confirmed=False,
                 map_units_per_mm=None, geopdf=False, skip_stylegen=False,
                 epoch_manifest=None) -> int:
    """接口三：完成 GeoSciML 渲染（叠加层生产默认 + L1 镜像核验）。"""
    sh = get_sheet(sheet_key)
    print(f"=== g4c render：{sh.title}（GeoSciML 渲染）===")
    from .render import render as _render
    _saved = sys.argv
    sys.argv = ["g4c render", "--sheet", sheet_key, "--dpi", str(dpi)]
    if no_pattern:
        sys.argv.append("--no-pattern")
    if target_crs is not None:
        sys.argv.extend(["--target-crs", str(target_crs)])
    if source_crs is not None:
        sys.argv.extend(["--source-crs", str(source_crs)])
    if zone_width != 6:
        sys.argv.extend(["--zone-width", str(zone_width)])
    if output_scale_denominator is not None:
        sys.argv.extend(["--scale-denominator", str(output_scale_denominator)])
    if scale_confirmed:
        sys.argv.append("--confirm-scale")
    if geopdf:
        sys.argv.append("--geopdf")
    if skip_stylegen:
        sys.argv.append("--skip-stylegen")
    if epoch_manifest:
        sys.argv.extend(["--epoch-manifest", str(epoch_manifest)])
    if map_units_per_mm is not None:
        sys.argv.extend(["--map-units-per-mm", str(map_units_per_mm)])
    try:
        return _render.main()
    finally:
        sys.argv = _saved


def run_pipeline(sheet_key: str, *, skip_convert=False, skip_calibrate_stages=False,
                 skip_render=False, check_only=False, dpi=200,
                 no_pattern=False, accept_portrait=False,
                 target_crs=None, source_crs=None, zone_width=6,
                 output_scale_denominator=None, scale_confirmed=False,
                 map_units_per_mm=None, geopdf=False, skip_stylegen=False,
                 epoch_manifest=None,
                 allow_legacy_missing_decision_store=False) -> int:
    """全链 = 三接口顺序编排（向后兼容原 g4c pipeline 参数面）。"""
    rc = prepare(sheet_key, skip_convert=skip_convert,
                 skip_calibrate_stages=skip_calibrate_stages)
    if rc != 0:
        return rc
    rc = convert(sheet_key, accept_portrait=accept_portrait,
                 allow_legacy_missing_decision_store=allow_legacy_missing_decision_store)
    if rc != 0 or check_only:
        return rc
    if skip_render:
        print("⑥ 跳过（--skip-render）")
        return 0
    return render_stage(
        sheet_key, dpi=dpi, no_pattern=no_pattern,
        target_crs=target_crs, source_crs=source_crs, zone_width=zone_width,
        output_scale_denominator=output_scale_denominator,
        scale_confirmed=scale_confirmed, map_units_per_mm=map_units_per_mm,
        geopdf=geopdf, skip_stylegen=skip_stylegen,
        epoch_manifest=epoch_manifest)


def prepare_main() -> int:
    ap = argparse.ArgumentParser(prog="g4c prepare")
    ap.add_argument("--sheet", choices=[s.key for s in list_sheets()],
                    required=True)
    ap.add_argument("--skip-convert", action="store_true")
    ap.add_argument("--skip-calibrate-stages", action="store_true",
                    help="跳过标定阶段脚本（仅物化+codebook——基线/调试通道）")
    args = ap.parse_args()
    return prepare(args.sheet, skip_convert=args.skip_convert,
                   skip_calibrate_stages=args.skip_calibrate_stages)


def convert_main() -> int:
    ap = argparse.ArgumentParser(prog="g4c convert")
    ap.add_argument("--sheet", choices=[s.key for s in list_sheets()],
                    required=True)
    ap.add_argument("--accept-portrait", action="store_true",
                    help="首次画像接受：verify 落盘画像并 exit 0（消除 re-run）")
    ap.add_argument("--allow-legacy-missing-decision-store", action="store_true",
                    help="显式允许整库缺席的旧项目兼容；不得用于当前标定产品")
    args = ap.parse_args()
    return convert(args.sheet, accept_portrait=args.accept_portrait,
                   allow_legacy_missing_decision_store=args.allow_legacy_missing_decision_store)


def main() -> int:
    ap = argparse.ArgumentParser(prog="g4c pipeline")
    ap.add_argument("--sheet", choices=[s.key for s in list_sheets()],
                    required=True)
    ap.add_argument("--skip-convert", action="store_true")
    ap.add_argument("--skip-calibrate-stages", action="store_true",
                    help="跳过标定阶段脚本（仅物化+核验——基线/调试通道）")
    ap.add_argument("--skip-render", action="store_true")
    ap.add_argument("--check-only", action="store_true", help="止于 verify")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--no-pattern", action="store_true",
                    help="渲染禁花纹填充（纯色平铺加速）")
    ap.add_argument("--target-crs", default=None)
    ap.add_argument("--source-crs", default=None)
    ap.add_argument("--zone-width", type=int, choices=(3, 6), default=6)
    ap.add_argument("--scale-denominator", type=float, default=None)
    ap.add_argument("--confirm-scale", action="store_true")
    ap.add_argument("--geopdf", action="store_true",
                    help="正式全矢量 ISO32000 GeoPDF（须确认比例尺）")
    ap.add_argument("--skip-stylegen", action="store_true",
                    help="只读使用既有样式，禁止渲染前动态重生")
    ap.add_argument("--epoch-manifest", default=None)
    ap.add_argument("--map-units-per-mm", type=float, default=None)
    ap.add_argument("--accept-portrait", action="store_true",
                    help="首次画像接受：verify 落盘画像并 exit 0（消除 re-run）")
    ap.add_argument("--allow-legacy-missing-decision-store", action="store_true",
                    help="显式允许整库缺席的旧项目兼容；不得用于当前标定产品")
    args = ap.parse_args()
    return run_pipeline(args.sheet, skip_convert=args.skip_convert,
                        skip_calibrate_stages=args.skip_calibrate_stages,
                        skip_render=args.skip_render, check_only=args.check_only,
                        dpi=args.dpi, no_pattern=args.no_pattern,
                        accept_portrait=args.accept_portrait,
                        target_crs=args.target_crs, source_crs=args.source_crs,
                        zone_width=args.zone_width,
                        output_scale_denominator=args.scale_denominator,
                        scale_confirmed=args.confirm_scale,
                        map_units_per_mm=args.map_units_per_mm,
                        geopdf=args.geopdf, skip_stylegen=args.skip_stylegen,
                        epoch_manifest=args.epoch_manifest,
                        allow_legacy_missing_decision_store=args.allow_legacy_missing_decision_store)


if __name__ == "__main__":
    sys.exit(main())
