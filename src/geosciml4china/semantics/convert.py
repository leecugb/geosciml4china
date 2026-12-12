"""L0 转换层：MapGIS → GeoJSON（2026-09-23 架构重构）。

- `convert_sheet`：逐源文件转换（.WL/.WT/.WP → geojson/L0/<FILE>.geojson），
  几何+属性保真，特征附 `_src_file`/`_src_id`（0 基行号）——现有全部行索引
  寻址（aux_idx/seg_idx/file#idx/覆盖键）原样存活；
- `validate_l0`：回读比对门——要素数/属性值/几何 WKB(1e-12)/行序全等；
- `load_source_layer`：audit 脚本双源化入口——默认读 MapGIS（旧流程字节
  不变），环境变量 JWD_SOURCE=geojson 时读 L0 GeoJSON。

CRS 决定（像素一致性）：不重投影——渲染实务为度制等比 + LON_M/LAT_M 缩放；
GeoJSON 交付标 EPSG:4326，原始 BOUNDCRS WKT 记入 l0_manifest（GeoSciML
预案 §7#10 同口径）。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd

from pymapgis import Reader

EXTS = (".WL", ".WT", ".WP")


def _l0_dir(sheet_dir: str | Path) -> Path:
    return Path(sheet_dir) / "geojson" / "L0"


def _write_geojson(gdf, path: Path) -> None:
    """保真写出（15 位坐标精度 + crs 成员；旧 GDAL 无 RFC7946 选项时回落）。"""
    g = gdf.set_crs(4326, allow_override=True)
    try:
        g.to_file(path, driver="GeoJSON", RFC7946="NO", COORDINATE_PRECISION=15)
    except Exception:
        g.to_file(path, driver="GeoJSON")


def convert_sheet(sheet_dir: str | Path, files: list | None = None) -> dict:
    """逐源文件转换 → geojson/L0/ + l0_manifest.json。返回 manifest。"""
    sheet_dir = Path(sheet_dir)
    out_dir = _l0_dir(sheet_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (sheet_dir / "geojson" / "manifest").mkdir(parents=True, exist_ok=True)

    srcs = sorted(p for p in sheet_dir.iterdir()
                  if p.suffix.upper() in EXTS and p.is_file()
                  and not p.name.endswith("~"))
    if files:
        want = {f.upper() for f in files}
        srcs = [p for p in srcs if p.name.upper() in want]

    entries = {}
    for p in srcs:
        with Reader(str(p), read_graphic_params=True) as r:
            gdf = r.geodataframe
            crs_wkt = r.crs.to_wkt() if r.crs is not None else None
        gdf = gdf.copy()
        gdf["_src_file"] = p.name
        gdf["_src_id"] = range(len(gdf))
        out = out_dir / f"{p.name}.geojson"
        _write_geojson(gdf, out)
        entries[p.name] = {
            "n_features": len(gdf),
            "mapgis_mtime": datetime.fromtimestamp(
                p.stat().st_mtime, tz=timezone.utc).isoformat(),
            "mapgis_size": p.stat().st_size,
            "mapgis_crs_wkt": crs_wkt,
            "geojson": str(out.relative_to(sheet_dir)),
        }
        print(f"  {p.name}: {len(gdf)} 要素 → {out.name}")

    manifest = {"produced_at": datetime.now(timezone.utc).isoformat(),
                "sheet_dir": str(sheet_dir), "files": entries}
    mp = sheet_dir / "geojson" / "manifest" / "l0_manifest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                  encoding="utf-8")
    return manifest


def validate_l0(sheet_dir: str | Path) -> bool:
    """回读比对门：要素数/属性值/几何 WKB(1e-12)/行序全等。"""
    import numpy as np

    sheet_dir = Path(sheet_dir)
    mp = sheet_dir / "geojson" / "manifest" / "l0_manifest.json"
    manifest = json.loads(mp.read_text(encoding="utf-8"))
    ok = True
    for name, ent in manifest["files"].items():
        with Reader(str(sheet_dir / name), read_graphic_params=True) as r:
            g0 = r.geodataframe
        g1 = gpd.read_file(sheet_dir / ent["geojson"])
        issues = []
        if len(g0) != len(g1):
            issues.append(f"要素数 {len(g0)}≠{len(g1)}")
        else:
            # 属性全等（NaN 归一，_src_file/_src_id 除外）
            cols0 = [c for c in g0.columns if c != "geometry"]
            for c in cols0:
                if c not in g1.columns:
                    issues.append(f"缺列 {c}")
                    continue
                a, b = g0[c].to_numpy(dtype=object), g1[c].to_numpy(dtype=object)
                try:  # 数值列：容差比较（float32→64 表示差，equal_nan）
                    af = a.astype(float)
                    bf = b.astype(float)
                    neq_n = int((~np.isclose(af, bf, rtol=1e-6, atol=1e-12,
                                             equal_nan=True)).sum())
                except (TypeError, ValueError):  # 文本列：精确比较
                    neq = np.array([
                        (x != y) and not (x is None and (y is None or y != y))
                        and not (x != x and y != y) and str(x) != str(y)
                        for x, y in zip(a, b)])
                    neq_n = int(neq.sum())
                if neq_n:
                    issues.append(f"列 {c} {neq_n} 值不等")
            # 几何全等（equals_exact，容差 1e-12）
            neq_geom = 0
            for ga, gb in zip(g0.geometry, g1.geometry):
                if ga is None or gb is None:
                    if (ga is None) != (gb is None):
                        neq_geom += 1
                elif not ga.equals_exact(gb, 1e-12):
                    neq_geom += 1
            if neq_geom:
                issues.append(f"几何 {neq_geom} 个不等")
        if issues:
            ok = False
            print(f"  FAIL {name}: {'; '.join(issues)}")
        else:
            print(f"  PASS {name}: {len(g0)} 要素全等")
    print("L0 校验:", "通过" if ok else "失败")
    return ok


_GRAPHIC_COLS = {
    ".WT": ("point_type", "symbol_no", "height", "width", "spacing", "angle"),
    ".WL": ("linetype", "aux_linetype", "color", "width", "x_coef", "y_coef"),
    ".WP": ("fill_color", "pattern", "pattern_color"),
}


def load_source_layer(sheet_dir: str | Path, filename: str,
                      graphic: bool = True):
    """audit 脚本双源化入口：默认读 MapGIS（旧流程不变）；
    环境变量 JWD_SOURCE=geojson 时读 L0 GeoJSON（含 _src_file/_src_id 列）。
    graphic=False 时剔除图形参数列，与 Reader(read_graphic_params=False)
    输出严格对齐（L0 恒含图形参数列，故按调用方声明裁剪）。"""
    sheet_dir = Path(sheet_dir)
    if os.environ.get("JWD_SOURCE", "").lower() == "geojson":
        gdf = gpd.read_file(_l0_dir(sheet_dir) / f"{filename}.geojson")
        if not graphic:
            drop = [c for c in _GRAPHIC_COLS.get(
                Path(filename).suffix.upper(), ()) if c in gdf.columns]
            gdf = gdf.drop(columns=drop)
        return gdf
    with Reader(str(sheet_dir / filename), read_graphic_params=graphic) as r:
        return r.geodataframe
