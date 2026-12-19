"""CLI 入口：g4c render --sheet kurgan（或 python -m geosciml4china.render.render）

渲染纪律（方案 R 系）：
- 强制 set_svg_pattern_registry_path（R11，花纹单元）；
- 渲染前断言 pdf_writer._fault_type_overrides == {}（R2 全局态污染）；
- --check-only 先于渲染通过（R6 静默跳过防线）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# pymapgis 完整地质栈导入懒化（2026-10-04 CI 泛化：PyPI mapgis2shp 仅含
# 极简读取器——rendering 子包未发布；导入移入 main()，模块 import 安全）
from ..sheets import get_sheet, list_sheets
from ..convert import config
from .codemap import DEFAULT_SVG_REGISTRY
from .frame import RenderFrame
from .map_builder import build_geosciml_map
from .mirror import check_consistency


def _render_profile(key: str) -> dict:
    """注册表图幅 → 渲染参数集（配色=stylegen 语义生成件，单源）。"""
    sh = get_sheet(key)
    return dict(lite_dir=str(sh.lite_out),
                l1_dir=str(sh.geojson_l1),
                root=str(sh.root),
                source_scale_denominator=sh.SCALE_DENOMINATOR,
                render_target_crs=sh.render_target_crs,
                gml=str(sh.gml_out),
                color_mapping=str(sh.style_generated),
                fault_styles=str(sh.fault_styles_generated),
                epoch_manifest=str(sh.epoch_manifest),
                out=str(sh.render_out),
                expect_counts=sh.lite_expect_counts)

_ATTITUDE_COLORS = {
    "202001": (40, 40, 40), "202005": (40, 40, 40), "202004": (0, 150, 0),
    "202011": (220, 0, 0), "202007": (220, 0, 0),
    "面理产状": (220, 0, 0), "片麻理产状": (150, 20, 160),
    "地层产状": (40, 40, 40), "片理产状": (40, 40, 40),
    "倒转层理": (0, 150, 0),
    "褶皱枢纽产状": (40, 40, 40),
}


def render_map_with_overlays(m, out, color_mapping_path, fault_styles_path,
                             overlay_fns=(), bare=True):
    """保留 ax 的薄装配（2026-09-28 起派发循环单源化：pdf_writer.draw_map_layers；
    叠加层绘制原语 100% 复用；字体/aspect/context/bare 逐位对齐）。"""
    from matplotlib.backends.backend_pdf import PdfPages
    from geosciml4china.render.pdf_writer import (
        _render_evidence_summary, draw_map_layers, load_color_mapping,
        load_fault_styles)
    from .certified import _configure_matplotlib

    plt = _configure_matplotlib()

    mapping = load_color_mapping(color_mapping_path)
    fault_styles = load_fault_styles(fault_styles_path)
    fig, ax = plt.subplots(1, 1, figsize=m.figsize)
    ax.set_aspect("equal")
    ax.set_facecolor("white")

    render_evidence = {}
    draw_map_layers(
        ax, m, mapping, fault_styles, bare=bare,
        render_evidence=render_evidence,
    )  # 唯一派发循环
    for fn in overlay_fns:
        fn(ax)
    if m.bbox:
        ax.set_xlim(m.bbox[0], m.bbox[2])
        ax.set_ylim(m.bbox[1], m.bbox[3])
    if bare:
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(str(out)) as pdf:
        pdf.savefig(fig, dpi=m.dpi)
    fig.savefig(out.with_suffix(".png"), dpi=m.dpi)
    plt.close(fig)
    evidence_payload = dict(render_evidence)
    evidence_payload["summary"] = _render_evidence_summary(render_evidence)
    out.with_suffix(".render-evidence.json").write_text(
        json.dumps(evidence_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if evidence_payload["summary"]["attitude_dip_invalid"]:
        print(f"!! 产状倾角非法/超域 {evidence_payload['summary']['attitude_dip_invalid']} 点："
              "保留产状符号、不绘制倾角数字，详见 .render-evidence.json")
    if evidence_payload["summary"]["missing_semantic_styles"]:
        print(f"!! 已决语义缺样式 {evidence_payload['summary']['missing_semantic_styles']} 条："
              "未猜测线形、未绘制，详见 .render-evidence.json")
    return out


def _regen_styles(sheet: str) -> None:
    """F3 样式动态重生（2026-09-28）：stylegen（面元）与 stylegen_fault（断层）
    的生成件缺失或陈旧于输入（lite 视图/DZ-T 色库/overrides/词表映射）时
    自动再生成——「GeoSciML 语义 + dzt0179_color_library → style → 渲染」
    原则工程化。--skip-stylegen 可跳过。"""
    from . import stylegen as _sg
    from . import stylegen_fault as _sgf

    inputs_poly = [_sg.LIB_PATH, Path(_sg.__file__)]
    inputs_fault = [Path(_sgf.__file__)]
    cfgp, cfgf = _sg.SHEETS[sheet], _sgf.SHEETS[sheet]
    lite_dir = Path(cfgp["lite_dir"])
    inputs_poly += [lite_dir / "geologic_unit_view.geojson", cfgp["overrides"]]
    inputs_fault += [lite_dir / "shear_displacement_structure_view.geojson",
                     cfgf["overrides"]]

    def _stale(out: Path, ins: list[Path]) -> bool:
        if not out.exists():
            return True
        om = out.stat().st_mtime
        return any(p.exists() and p.stat().st_mtime > om for p in ins)

    if _stale(Path(cfgp["out"]), inputs_poly):
        ov = _sg.load_overrides(sheet)
        mapping, report, pending = _sg.generate(sheet, overrides=ov)
        _sg.write_outputs(sheet, mapping, report, pending)
        print(f"F3 样式重生（面元）: {cfgp['out'].name}（单元 {len(report)}，"
              f"pending {len(pending)}）")
    if _stale(Path(cfgf["out"]), inputs_fault):
        out = _sgf.generate(sheet, _sgf.load_overrides(sheet))
        Path(cfgf["out"]).write_text(json.dumps(out, ensure_ascii=False,
                                                indent=2), encoding="utf-8")
        print(f"F3 样式重生（断层）: {cfgf['out'].name}"
              f"（码 {len(out['fault_types'])}）")


def _project_overlay_gdf(frame: RenderFrame, gdf):
    """Project one GML-overlay support layer without unwrapping to a list."""
    if frame.is_identity:
        return gdf
    projected, _, _ = frame.project_layers([gdf])
    return projected[0]


def _write_frame_sidecar(out, frame: RenderFrame, geosciml_inputs=None) -> None:
    """Write target CRS/scale and GeoSciML-input provenance beside each output."""
    path = Path(out).with_suffix(".render-frame.json")
    payload = frame.provenance()
    if geosciml_inputs is not None:
        payload["geosciml_inputs"] = geosciml_inputs
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    if (frame.output_scale_denominator is not None
            and frame.output_scale_denominator != frame.source_scale_denominator):
        print(f"出图比例尺与源图不同: source=1:{frame.source_scale_denominator:g} "
              f"output=1:{frame.output_scale_denominator:g}")


def main() -> int:
    from geosciml4china.render.pattern_engine import set_svg_pattern_registry_path
    ap = argparse.ArgumentParser(prog="geosciml_render.render")
    ap.add_argument("lite_dir", nargs="?", default=None)
    ap.add_argument("-o", "--output", default=None)
    ap.add_argument("--sheet", choices=[s.key for s in list_sheets()],
                    default="kurgan")
    ap.add_argument("--bare", action="store_true", default=True)
    ap.add_argument("--no-bare", dest="bare", action="store_false")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--target-crs", default=None,
                    help="渲染目标 CRS（如 EPSG:32643 或 auto；默认保持 Lite 坐标）")
    ap.add_argument("--source-crs", default=None,
                    help="源 CRS 显式覆盖；默认读 L0 manifest 或 Lite EPSG:4326 标签")
    ap.add_argument("--zone-width", type=int, choices=(3, 6), default=6)
    ap.add_argument("--scale-denominator", type=float, default=None,
                    help="本次出图比例尺分母；必须与 --confirm-scale 同用")
    ap.add_argument("--confirm-scale", action="store_true",
                    help="确认 --scale-denominator 为本次实际出图比例尺")
    ap.add_argument("--geopdf", action="store_true",
                    help="正式全矢量 ISO32000 GeoPDF；要求投影 CRS 与已确认比例尺")
    ap.add_argument("--skip-stylegen", action="store_true",
                    help="跳过样式动态重生，只读使用已有样式文件")
    ap.add_argument("--map-units-per-mm", type=float, default=None,
                    help="工程坐标系显式单位换算（每纸面毫米对应地图单位）")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--full-extent", action="store_true",
                    help="全要素包络裁剪（不剔孤立远点——正典行为）")
    ap.add_argument("--no-l1-check", action="store_true",
                    help="跳过 L1 一致性断言（GeoSciML 自足模式）")
    ap.add_argument("--l1-dir", default=None)
    ap.add_argument("--color-mapping", default=None)
    ap.add_argument("--fault-styles", default=None)
    ap.add_argument("--epoch-manifest", default=None,
                    help="GeoSciML 内容哈希纪元；--geopdf 强制核验")
    ap.add_argument("--svg-registry", default=DEFAULT_SVG_REGISTRY)
    ap.add_argument("--gml", default=None,
                    help="叠加 GML 语义叠加层（走滑钩线/断层产状测量点/编图矛盾）")
    ap.add_argument("--no-overlay", dest="no_overlay", action="store_true",
                    help="关闭叠加层（纯 lite 底图）")
    ap.add_argument("--no-pattern", action="store_true",
                    help="禁花纹填充（纯色平铺——200dpi 全幅提速约 6×，"
                         "2026-10-03 业务流优化；pattern_engine 单源开关）")
    args = ap.parse_args()

    # 叠加层生产默认（2026-09-29 教训：褶皱修复轮重渲染漏带 --gml 致新幅
    # 测量点层丢失被用户发现）：未显式给 --gml 且该幅 GML 存在→自动叠加；
    # --no-overlay 显式关闭。历史生产调用均显式带 --gml→行为不变。
    # 词表消费（褶皱 fold_class 等）须按幅——入口确定性 init_sheet
    from ..convert import config as _cfg
    _cfg.init_sheet(args.sheet)
    prof = _render_profile(args.sheet)
    if bool(args.confirm_scale) != (args.scale_denominator is not None):
        print("出图比例尺须成对提供 --scale-denominator N 与 --confirm-scale；"
              "未确认时仅支持 --check-only 或标记为 preview 的输出")
        return 2
    if args.geopdf and not args.confirm_scale:
        print("--geopdf 正式输出要求 --scale-denominator N --confirm-scale")
        return 2
    if args.geopdf and not args.bare:
        print("--geopdf 正式输出当前要求裸图全图幅；请勿使用 --no-bare")
        return 2
    target_crs = args.target_crs or prof["render_target_crs"]
    if target_crs is None and args.target_crs is None:
        print("目标 CRS: 保持 Lite 坐标（legacy identity）")
    elif args.target_crs is None:
        print(f"目标 CRS 提示（图幅配置）: {target_crs}")
    frame = RenderFrame.resolve(
        target_crs=target_crs,
        source_crs=args.source_crs,
        source_root=prof["root"],
        source_scale_denominator=prof["source_scale_denominator"],
        output_scale_denominator=args.scale_denominator,
        scale_confirmed=args.confirm_scale,
        zone_width=args.zone_width,
    )
    if args.check_only:
        print(json.dumps({"render_frame": frame.provenance()},
                         ensure_ascii=False, indent=2))
    if args.no_overlay:
        args.gml = None
    elif not args.gml and Path(prof["gml"]).exists():
        args.gml = prof["gml"]
    lite_dir = args.lite_dir or prof["lite_dir"]
    l1_dir = args.l1_dir or prof["l1_dir"]
    color_mapping = args.color_mapping or prof["color_mapping"]
    fault_styles = args.fault_styles or prof["fault_styles"]
    epoch_info = None
    epoch_path = args.epoch_manifest or prof["epoch_manifest"]

    def _epoch_guard():
        from ..convert.epoch import verify_epoch_for_certification
        return verify_epoch_for_certification(
            epoch_path, prof["root"], gml_path=args.gml or prof["gml"],
            color_mapping_path=color_mapping, fault_styles_path=fault_styles,
            lite_dir=lite_dir)

    if args.geopdf and args.check_only:
        try:
            epoch_info = _epoch_guard()
            print(f"GeoSciML epoch: {epoch_info['epoch_id'][:16]} verified")
        except (OSError, ValueError) as exc:
            print(f"GeoSciML epoch 核验失败: {exc}")
            return 2

    set_svg_pattern_registry_path(args.svg_registry)
    if args.no_pattern:
        from geosciml4china.render.pattern_engine import set_pattern_enabled
        set_pattern_enabled(False)
        print("花纹填充: 禁用（纯色平铺加速通道）")

    # L1 一致性断言：L1 目录存在且未显式跳过时执行（镜像核验通道）；
    # 无 L1 时引擎以 GeoSciML 工件自足运行（2026-09-28 全面解耦：
    # 生产渲染不依赖 MapGIS 语义解析产物）
    from pathlib import Path as _P
    _l1_present = (not args.no_l1_check) and l1_dir and _P(l1_dir).exists()
    if _l1_present:
        ok, lines = check_consistency(lite_dir, l1_dir, color_mapping,
                                      expect_counts=prof["expect_counts"])
        for ln in lines:
            print(ln)
        if not ok:
            print("!! 前置一致性断言失败，中止（R6）")
            return 1
    else:
        print("L1 一致性断言跳过（GeoSciML 自足模式 / --no-l1-check）")
    if args.check_only:
        print("check-only 通过")
        return 0

    from geosciml4china.render import pdf_writer as _pw
    assert getattr(_pw, "_fault_type_overrides", {}) in ({}, None), (
        "全局态污染：_fault_type_overrides 非空（R2）")

    # F3（2026-09-28）：样式动态重生——style 文件缺失或陈旧于输入
    # （lite 视图/色库/overrides 裁定层/词表映射）时自动再生成
    # 正式只读复用正典产品时可用 --skip-stylegen 禁止任何样式重写。
    if args.geopdf:
        print("正式 GeoPDF: 只读消费 epoch 当前样式，不执行样式重生")
    elif args.skip_stylegen:
        print("样式动态重生: 跳过（--skip-stylegen；只读使用既有样式）")
    else:
        _regen_styles(args.sheet)

    if args.geopdf:
        try:
            epoch_info = _epoch_guard()
            print(f"GeoSciML epoch: {epoch_info['epoch_id'][:16]} verified")
        except (OSError, ValueError) as exc:
            print(f"GeoSciML epoch 核验失败: {exc}")
            return 2

    m, report = build_geosciml_map(
        lite_dir, dpi=args.dpi, color_mapping_path=color_mapping,
        title=config.SHEET_TITLE,
        crop_outliers=not args.full_extent,
        frame=frame,
        map_units_per_mm=args.map_units_per_mm)
    frame = m.render_frame
    for view, rep in report["layers"].items():
        print(f"  适配 {view}: loaded={rep['loaded']} adapted={rep['count']}"
              + (f" unmapped={rep['unmapped']}" if rep.get("unmapped") else "")
              + (f" bad_geom={rep['bad_geom']}" if rep.get("bad_geom") else "")
              + (f" bad_dip={rep['bad_dip']}" if rep.get("bad_dip") else "")
              + (f" missing_dip={rep['missing_dip']}" if rep.get("missing_dip") else ""))
        for item in (rep.get("bad_dip_details") or [])[:5]:
            print(f"    !! 非法产状倾角 {item['obs_id']}: {item['observedValue']!r}"
                  f"（{item['reason']}；保留符号不注记数字）")
    out = args.output or prof["out"]

    overlay_fns = []
    if args.gml:
        # 叠加路径：GeoSciML GML movementSense/编图矛盾/断层产状测量点。
        from . import adapters, gml_overlay, sources as _src
        entries = gml_overlay.read_gml_overlays(args.gml)
        feats_s = _src.load_lite_features(
            lite_dir, "shear_displacement_structure_view")
        gdf_s, _ = adapters.adapt_shear_structures(feats_s)
        gdf_s = _project_overlay_gdf(frame, gdf_s)
        lon_m = frame.metres_per_unit_x
        lat_m = frame.metres_per_unit_y

        def _ov(ax):
            mpp = frame.meters_per_px
            # 正/逆运动语义标注停用；走滑旋向钩线保留。
            b = gml_overlay.render_movement_sense_overlay(
                ax, entries, gdf_s, lon_m=lon_m, lat_m=lat_m,
                meters_per_px=mpp, draw_marks=False)
            print("走滑钩线叠加:", {k: (len(v) if isinstance(v, list) else v)
                                    for k, v in b.items()})
            c = gml_overlay.render_contradiction_overlay(ax, entries, gdf_s)
            print("编图矛盾叠加:", {k: (len(v) if isinstance(v, list) else v)
                                    for k, v in c.items()})
            from . import fault_measure
            mpts = fault_measure.load_measure_points(lite_dir, frame=frame)
            st = fault_measure.draw_fault_measure_points(
                ax, mpts, gdf_s, lon_m=lon_m, lat_m=lat_m, meters_per_px=mpp)
            print("测量点符号:", st)

        overlay_fns = [_ov]

    geosciml_inputs = {
        "semantic_pipeline": "geosciml4china GeoSciML Lite + optional GML overlays",
        "native_mapgis_renderer": False,
        "epoch": epoch_info,
        "lite_dir": str(Path(lite_dir).resolve()),
        "lite_views": {
            view: str((Path(lite_dir) / f"{view}.geojson").resolve())
            for view in report["layers"]
        },
        "gml_overlay": str(Path(args.gml).resolve()) if args.gml else None,
        "overlay_views": ({
            "fault_attitude_point_view": str((
                Path(lite_dir) / "fault_attitude_point_view.geojson").resolve())
        } if args.gml else {}),
        "color_mapping": str(Path(color_mapping).resolve()),
        "fault_styles": str(Path(fault_styles).resolve()),
        "adaptation": report["layers"],
    }

    if args.geopdf:
        print(f"=== GeoSciML 严格比例尺全矢量 GeoPDF（{len(m.layers)} 图层，"
              f"GML overlays={bool(args.gml)}，dpi={args.dpi}）→ {out}")
        from .certified import render_certified_geopdf
        render_certified_geopdf(
            m, out, color_mapping, fault_styles,
            overlay_fns=overlay_fns, bare=args.bare, epoch_info=epoch_info)
    elif args.gml:
        print(f"=== GeoSciML 渲染+GML 叠加预览（{len(m.layers)} 图层，"
              f"dpi={args.dpi}）→ {out}")
        render_map_with_overlays(m, out, color_mapping,
                                 fault_styles, overlay_fns=overlay_fns,
                                 bare=args.bare)
    else:
        print(f"=== GeoSciML 渲染预览（{len(m.layers)} 图层，dpi={args.dpi}）→ {out}")
        from geosciml4china.render import render_map_to_pdf
        render_map_to_pdf(m, out, color_mapping_path=color_mapping,
                          fault_styles_path=fault_styles, bare=args.bare)
    _write_frame_sidecar(out, frame, geosciml_inputs=geosciml_inputs)
    print("done:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
