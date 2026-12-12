"""Authoritative native-CRS document, edit history and safe MapGIS saving."""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import CRS
from pymapgis import Reader, Writer
from shapely.geometry.base import BaseGeometry

from .commands import GeometryCommand, PropertiesCommand
from .display import json_safe, layer_display, lite_displays
from .errors import EditError, ProjectError, RevisionConflict, SaveError
from .project import (
    PROJECT_DIR,
    PROJECT_FILE,
    TRANSACTION_FILE,
    Project,
    _check_destination,
    _recover_transaction,
    atomic_write_json,
    native_layer_path,
    open_project,
    sha256_file,
    slib_binding,
    utc_now,
)
from .style import build_style


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        result = pd.isna(value)
        return bool(result) if isinstance(result, (bool, np.bool_)) else False
    except (TypeError, ValueError):
        return False


def _values_equal(left: Any, right: Any) -> bool:
    if _is_missing(left) and _is_missing(right):
        return True
    if isinstance(left, (int, float, np.number)) and isinstance(
        right, (int, float, np.number)
    ):
        return bool(np.isclose(float(left), float(right), rtol=1e-9, atol=1e-9))
    return left == right


def _coerce_value(series: pd.Series, value: Any, field: str) -> Any:
    dtype = series.dtype
    try:
        if pd.api.types.is_bool_dtype(dtype):
            if isinstance(value, str):
                lowered = value.strip().casefold()
                if lowered in {"true", "1", "yes", "是"}:
                    return True
                if lowered in {"false", "0", "no", "否"}:
                    return False
                raise ValueError("布尔值应为 true/false")
            if not isinstance(value, (bool, np.bool_)):
                raise ValueError("布尔值应为 true/false")
            return bool(value)
        if pd.api.types.is_integer_dtype(dtype):
            if isinstance(value, str):
                value = value.strip()
            number = float(value)
            if not math.isfinite(number) or not number.is_integer():
                raise ValueError("必须是整数")
            return int(number)
        if pd.api.types.is_float_dtype(dtype):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("数值必须有限")
            return number
        if pd.api.types.is_object_dtype(dtype) or pd.api.types.is_string_dtype(dtype):
            if value is None:
                return None
            if not isinstance(value, str):
                raise ValueError("必须是文本")
            return value
    except (TypeError, ValueError, OverflowError) as exc:
        raise EditError(f"字段 {field}：{exc}") from exc
    raise EditError(f"字段 {field} 的类型 {dtype} 首版只读")


@dataclass
class Layer:
    key: str
    name: str
    gdf: gpd.GeoDataFrame
    crs: CRS | None
    map_scale: float
    preserve_utm: bool
    feature_ids: list[str]

    @property
    def kind(self) -> str:
        return {".wp": "polygon", ".wl": "line", ".wt": "point"}[
            Path(self.name).suffix.lower()
        ]

    @property
    def edit_locked_reason(self) -> str:
        if Path(self.name).suffix.lower() != ".wt":
            return ""
        # Native auxiliary WT annotation sections are not reproduced by Writer.
        # Lock the whole mixed WT layer rather than risking loss of other rows.
        if "point_type" not in self.gdf.columns:
            return "WT 点类型未知；为避免原生注记丢失，首版只读"
        values = pd.to_numeric(self.gdf["point_type"], errors="coerce")
        if values.isna().any() or (values == 0).any():
            return "包含原生文本注记；为避免注记丢失，首版整层只读"
        return ""

    def position(self, feature_id: str) -> int:
        try:
            return self.feature_ids.index(feature_id)
        except ValueError as exc:
            raise EditError(f"{self.name} 中不存在要素 {feature_id}") from exc

    def field_editable(self, field: str) -> bool:
        if self.edit_locked_reason or field in {self.gdf.geometry.name, "G4C_ID"}:
            return False
        if field not in self.gdf.columns:
            return False
        if any(isinstance(value, (date, datetime, time)) for value in self.gdf[field].head(20)):
            return False
        return True

    def validate_native_text(self, field: str, value: Any) -> None:
        if not isinstance(value, str):
            return
        try:
            encoded = value.encode("gbk")
        except UnicodeEncodeError as exc:
            raise EditError(f"字段 {field} 含 MapGIS GBK 无法编码的字符") from exc
        fields = self.gdf.attrs.get("mapgis_field_meta", {}).get("fields", [])
        metadata = next((item for item in fields if item.get("name") == field), None)
        if metadata and len(encoded) > int(metadata.get("length", 0)):
            raise EditError(
                f"字段 {field} 的 GBK 文本为 {len(encoded)} 字节，"
                f"超过原生字段上限 {metadata['length']} 字节；请缩短文本"
            )

    def feature_editable(self, feature_id: str) -> bool:
        if self.edit_locked_reason:
            return False
        geometry = self.gdf.geometry.iloc[self.position(feature_id)]
        if geometry is None or geometry.is_empty or not geometry.is_valid:
            return False
        if geometry.geom_type in {"Point", "LineString"}:
            return True
        return geometry.geom_type == "Polygon" and len(geometry.interiors) == 0


class ProjectDocument:
    """One open project with a single authoritative undo/redo history."""

    def __init__(self, project: Project):
        self.project = project
        self.layers: dict[str, Layer] = {}
        self.revision = project.revision
        self.history: list[GeometryCommand | PropertiesCommand] = []
        self.undo_index = 0
        self._saved_tokens: dict[str, tuple[str, ...]] = {}
        self.native_style = None
        self.native_style_error = ""
        self._load_layers()
        self._load_native_style()

    def _load_native_style(self) -> None:
        config = self.project.metadata.get("slib")
        if not config:
            return
        try:
            from .native_style import NativeStyleService
            self.native_style = NativeStyleService(config)
        except Exception as exc:
            self.native_style = None
            self.native_style_error = str(exc)

    def set_slib(self, directory: str | Path, channel_order: str = "KCMY") -> None:
        """Atomically rebind presentation resources without changing data revision."""
        from .native_style import NativeStyleService
        config = slib_binding(directory, channel_order)
        service = NativeStyleService(config)
        metadata = copy.deepcopy(self.project.metadata)
        metadata["slib"] = config
        metadata["style_revision"] = int(metadata.get("style_revision", 0)) + 1
        metadata["updated_at"] = utc_now()
        self.project.write_metadata(metadata)
        self.native_style = service
        self.native_style_error = ""

    @classmethod
    def open(cls, root: str | Path) -> "ProjectDocument":
        return cls(open_project(root))

    def _load_layers(self) -> None:
        for index, (name, metadata) in enumerate(self.project.metadata["layers"].items()):
            path = native_layer_path(self.project.root, name)
            try:
                with Reader(str(path), make_valid=False, read_graphic_params=True) as reader:
                    gdf = reader.geodataframe.copy()
                    crs = reader.crs or gdf.crs
                    map_scale = float(reader.coordinate_scale_factor or 1.0) * 1000.0
            except Exception as exc:
                raise EditError(f"无法加载 {name}：{exc}") from exc
            gdf = gdf.reset_index(drop=True)
            expected_ids = [str(item) for item in metadata.get("feature_ids", [])]
            if "G4C_ID" in gdf.columns:
                raw_ids = gdf["G4C_ID"].tolist()
                if any(_is_missing(item) for item in raw_ids):
                    raise EditError(f"{name} 存在空 G4C_ID")
                ids = [str(item) for item in raw_ids]
                if expected_ids and ids != expected_ids:
                    raise EditError(f"{name} 的 G4C_ID 与工程清单不一致")
            else:
                ids = expected_ids
                gdf["G4C_ID"] = pd.Series(ids, dtype="object")
            if len(ids) != len(gdf) or len(set(ids)) != len(ids) or not all(ids):
                raise EditError(f"{name} 的稳定要素 ID 缺失、重复或数量不等")
            layer = Layer(
                key=f"L{index:03d}", name=name, gdf=gdf, crs=crs,
                map_scale=map_scale, preserve_utm=bool(metadata.get("preserve_utm")),
                feature_ids=ids,
            )
            self.layers[layer.key] = layer
            self._saved_tokens[layer.key] = ()

    @property
    def dirty(self) -> bool:
        return any(
            self._token(key) != self._saved_tokens.get(key, ())
            for key in self.layers
        )

    @property
    def can_undo(self) -> bool:
        return self.undo_index > 0

    @property
    def can_redo(self) -> bool:
        return self.undo_index < len(self.history)

    @property
    def products_stale(self) -> bool:
        built = self.project.metadata.get("built_revision")
        return built is None or int(built) != self.revision

    @property
    def can_convert(self) -> bool:
        from geosciml4china.semantics.profile import PROFILES
        return self.project.sheet_key in PROFILES

    @property
    def conversion_unavailable_reason(self) -> str:
        if self.can_convert:
            return ""
        return (
            f"图幅 {self.project.sheet_key} 尚未注册 semantics.profile.PROFILES "
            "语义剖面；可导入、编辑和导出 MapGIS，但不能自动运行 GeoSciML 转换"
        )

    def _token(self, layer: str) -> tuple[str, ...]:
        return tuple(
            command.command_id for command in self.history[:self.undo_index]
            if command.layer == layer
        )

    def _check_revision(self, base_revision: int) -> None:
        if int(base_revision) != self.revision:
            raise RevisionConflict(
                f"编辑基于 revision {base_revision}，当前为 {self.revision}；"
                "请刷新地图后重试"
            )

    def _layer(self, key: str) -> Layer:
        try:
            return self.layers[key]
        except KeyError as exc:
            raise EditError(f"未知图层 {key}") from exc

    def _set_geometry(self, layer_key: str, feature_id: str, geometry: BaseGeometry) -> None:
        layer = self._layer(layer_key)
        label = layer.gdf.index[layer.position(feature_id)]
        layer.gdf.at[label, layer.gdf.geometry.name] = geometry

    def _set_properties(self, layer_key: str, feature_id: str, values: dict) -> None:
        layer = self._layer(layer_key)
        label = layer.gdf.index[layer.position(feature_id)]
        for field, value in values.items():
            layer.gdf.at[label, field] = value

    def update_geometry(
        self, layer_key: str, feature_id: str, geojson_geometry: dict,
        base_revision: int,
    ) -> bool:
        self._check_revision(base_revision)
        layer = self._layer(layer_key)
        if layer.edit_locked_reason:
            raise EditError(layer.edit_locked_reason)
        if not layer.feature_editable(feature_id):
            raise EditError("该几何类型、带洞面、无效几何或文本要素首版只读")
        from .display import geometry_to_native
        after = geometry_to_native(geojson_geometry, layer.crs)
        position = layer.position(feature_id)
        before = layer.gdf.geometry.iloc[position]
        if after.geom_type != before.geom_type:
            raise EditError(f"几何类型必须保持为 {before.geom_type}")
        if after.is_empty or not after.is_valid:
            raise EditError("编辑后的几何为空或无效")
        if after.geom_type == "Polygon" and len(after.interiors) != 0:
            raise EditError("首版不支持带洞面编辑")
        if before.equals_exact(after, 0.0):
            return False
        command = GeometryCommand(layer_key, feature_id, before, after)
        self._commit(command)
        return True

    def update_properties(
        self, layer_key: str, feature_id: str, changes: dict[str, Any],
        base_revision: int,
    ) -> bool:
        self._check_revision(base_revision)
        if not isinstance(changes, dict) or not changes:
            raise EditError("属性修改不能为空")
        layer = self._layer(layer_key)
        if layer.edit_locked_reason:
            raise EditError(layer.edit_locked_reason)
        position = layer.position(feature_id)
        label = layer.gdf.index[position]
        before: dict[str, Any] = {}
        after: dict[str, Any] = {}
        for field, raw in changes.items():
            if field in {layer.gdf.geometry.name, "G4C_ID"} or field.startswith("_g4c_"):
                raise EditError(f"字段 {field} 是内部只读字段")
            if field not in layer.gdf.columns:
                raise EditError(f"不允许新增字段：{field}")
            if not layer.field_editable(field):
                raise EditError(f"字段 {field} 的原生日期/类型首版只读")
            old = layer.gdf.at[label, field]
            value = _coerce_value(layer.gdf[field], raw, field)
            layer.validate_native_text(field, value)
            if not _values_equal(old, value):
                before[field] = copy.deepcopy(old)
                after[field] = value
        if not after:
            return False
        self._commit(PropertiesCommand(layer_key, feature_id, before, after))
        return True

    def _commit(self, command) -> None:
        command.apply(self)
        if self.undo_index < len(self.history):
            del self.history[self.undo_index:]
        self.history.append(command)
        self.undo_index += 1
        self.revision += 1

    def undo(self, base_revision: int) -> bool:
        self._check_revision(base_revision)
        if not self.can_undo:
            return False
        self.undo_index -= 1
        self.history[self.undo_index].undo(self)
        self.revision += 1
        return True

    def redo(self, base_revision: int) -> bool:
        self._check_revision(base_revision)
        if not self.can_redo:
            return False
        command = self.history[self.undo_index]
        command.apply(self)
        self.undo_index += 1
        self.revision += 1
        return True

    def feature_record(self, layer_key: str, feature_id: str) -> dict:
        layer = self._layer(layer_key)
        row = layer.gdf.iloc[layer.position(feature_id)]
        fields = []
        for field in layer.gdf.columns:
            if field == layer.gdf.geometry.name:
                continue
            fields.append({
                "name": field,
                "value": json_safe(row[field]),
                "dtype": str(layer.gdf.dtypes[field]),
                "editable": layer.field_editable(field),
            })
        return {
            "layer": layer_key,
            "layer_name": layer.name,
            "feature_id": feature_id,
            "geometry_type": row.geometry.geom_type if row.geometry is not None else None,
            "geometry_editable": layer.feature_editable(feature_id),
            "read_only_reason": layer.edit_locked_reason,
            "revision": self.revision,
            "fields": fields,
        }

    def snapshot(self) -> dict:
        displays = []
        warnings = []
        if self.native_style_error:
            warnings.append("SLIB 未应用：" + self.native_style_error)
        if self.native_style is not None:
            self.native_style.begin_snapshot()
        for layer in self.layers.values():
            try:
                display = layer_display(layer, native_style=self.native_style)
                displays.append(display)
                warnings.extend(f"{layer.name}: {item}" for item in display["warnings"])
            except EditError as exc:
                warnings.append(str(exc))
        if self.native_style is not None:
            images, native_report = self.native_style.finish_snapshot()
        else:
            images = {}
            native_report = {
                "mode": "fallback",
                "reason": self.native_style_error or "未绑定 SLIB；使用简化调色板",
                "layers": {},
            }
        lite_files = []
        if not self.products_stale:
            try:
                semantic, lite_files = lite_displays(self.project)
                displays.extend(semantic)
            except Exception as exc:
                warnings.append(f"Lite 产品未进入地图：{exc}")
        kind_order = {"polygon": 0, "line": 1, "point": 2}
        displays.sort(key=lambda item: (
            bool(item.get("semantic")), kind_order.get(item["kind"], 3), item["name"]
        ))
        map_style = build_style(displays, include_data=False)
        return {
            "apiVersion": 1,
            "project": {
                "id": self.project.project_id,
                "title": self.project.title,
                "code": self.project.metadata.get("code"),
                "sheet_key": self.project.sheet_key,
                "revision": self.revision,
                "dirty": self.dirty,
                "canUndo": self.can_undo,
                "canRedo": self.can_redo,
                "productsStale": self.products_stale,
                "productsStatus": (
                    "stale" if self.products_stale
                    else self.project.metadata.get("products_status", "current")
                ),
                "canConvert": self.can_convert,
                "conversionUnavailableReason": self.conversion_unavailable_reason,
                "crsVersion": self.project.metadata.get("crs_version"),
            },
            "layers": displays,
            "style": map_style,
            "images": images,
            "nativeStyle": native_report,
            "styleRevision": int(self.project.metadata.get("style_revision", 0)),
            "liteFiles": lite_files,
            "warnings": warnings,
        }

    def _validate_readback(self, path: Path, layer: Layer) -> None:
        with Reader(str(path), make_valid=False, read_graphic_params=True) as reader:
            check = reader.geodataframe
        if len(check) != len(layer.gdf):
            raise SaveError(f"{layer.name} 回读要素数不一致")
        if "G4C_ID" not in check.columns or [str(v) for v in check["G4C_ID"]] != layer.feature_ids:
            raise SaveError(f"{layer.name} 回读 G4C_ID 或行序不一致")
        for position in range(len(check)):
            expected = layer.gdf.geometry.iloc[position]
            actual = check.geometry.iloc[position]
            if expected is None or actual is None:
                if expected is not actual:
                    raise SaveError(f"{layer.name} 回读空几何位置不一致")
            elif not expected.equals_exact(actual, 1e-7):
                raise SaveError(f"{layer.name} 第 {position} 行几何回读不一致")
        for field in layer.gdf.columns:
            if field == layer.gdf.geometry.name:
                continue
            if field not in check.columns:
                raise SaveError(f"{layer.name} 回读缺少字段 {field}")
            for position, (expected, actual) in enumerate(zip(layer.gdf[field], check[field])):
                if not _values_equal(expected, actual):
                    raise SaveError(
                        f"{layer.name} 第 {position} 行字段 {field} 回读不一致"
                    )

    def save(self) -> None:
        dirty_layers = [
            layer for layer in self.layers.values()
            if self._token(layer.key) != self._saved_tokens.get(layer.key, ())
        ]
        if not dirty_layers:
            return
        transaction_id = uuid.uuid4().hex
        journal_path = self.project.root / PROJECT_DIR / TRANSACTION_FILE
        backup_relative = str(Path(PROJECT_DIR) / "backups" / transaction_id)
        backup = self.project.root / backup_relative
        backup.mkdir(parents=True, exist_ok=False)
        temporary: list[Path] = []
        staged: dict[str, Path] = {}
        old_metadata = copy.deepcopy(self.project.metadata)
        try:
            atomic_write_json(backup / PROJECT_FILE, old_metadata)
            for layer in dirty_layers:
                target = native_layer_path(self.project.root, layer.name)
                temporary_path = target.with_name(
                    f".{target.stem}.{transaction_id}.tmp{target.suffix.upper()}"
                )
                temporary.append(temporary_path)
                Writer(
                    layer.gdf.copy(), make_valid=False, on_empty="error",
                    map_scale=layer.map_scale, preserve_utm=layer.preserve_utm,
                    snap_tolerance=0.0, graphic_params=True,
                ).to_file(str(temporary_path))
                self._validate_readback(temporary_path, layer)
                staged[layer.key] = temporary_path
            journal = {
                "version": 1,
                "state": "prepared",
                "target_revision": self.revision,
                "backup_dir": backup_relative,
                "layers": [layer.name for layer in dirty_layers],
                "temporary": [path.name for path in temporary],
            }
            atomic_write_json(journal_path, journal)
            for layer in dirty_layers:
                shutil.copy2(native_layer_path(self.project.root, layer.name), backup / layer.name)
            journal["state"] = "committing"
            atomic_write_json(journal_path, journal)
            for layer in dirty_layers:
                os.replace(staged[layer.key], native_layer_path(self.project.root, layer.name))
            new_metadata = copy.deepcopy(old_metadata)
            new_metadata["revision"] = self.revision
            new_metadata["updated_at"] = utc_now()
            built = new_metadata.get("built_revision")
            new_metadata["products_status"] = (
                "current" if built is not None and int(built) == self.revision else "stale"
            )
            for layer in self.layers.values():
                info = new_metadata["layers"][layer.name]
                info["feature_ids"] = list(layer.feature_ids)
                info["feature_count"] = len(layer.gdf)
                if layer.key in staged:
                    info["working_sha256"] = sha256_file(native_layer_path(self.project.root, layer.name))
                    info["map_scale"] = layer.map_scale
                    info["crs_wkt"] = layer.crs.to_wkt() if layer.crs is not None else None
            self.project.write_metadata(new_metadata)
            journal["state"] = "committed"
            atomic_write_json(journal_path, journal)
            self._saved_tokens = {key: self._token(key) for key in self.layers}
        except Exception as exc:
            journal_exists = journal_path.exists()
            if journal_exists:
                try:
                    journal = json.loads(journal_path.read_text(encoding="utf-8"))
                    if journal.get("state") == "committing":
                        _recover_transaction(self.project.root)
                        self.project.metadata = old_metadata
                except Exception as recovery_exc:
                    raise SaveError(
                        f"保存失败且自动恢复失败：{exc}；恢复错误：{recovery_exc}。"
                        "请勿删除 .g4c 备份，重新打开工程以继续恢复"
                    ) from exc
            for path in temporary:
                if path.exists():
                    path.unlink()
            if journal_exists and journal_path.exists():
                journal_path.unlink()
            if isinstance(exc, SaveError):
                raise
            raise SaveError(f"保存 MapGIS 工作副本失败：{exc}") from exc
        finally:
            for path in temporary:
                if path.exists():
                    path.unlink()
        if journal_path.exists():
            journal_path.unlink()
        if backup.exists():
            shutil.rmtree(backup)

    def export_mapgis(self, destination: str | Path) -> Path:
        if self.dirty:
            raise SaveError("存在未保存修改，请先保存工程再导出")
        destination = Path(destination).resolve()
        source_root = Path(self.project.metadata["source_root"]).resolve()
        try:
            _check_destination(destination, source_root)
            _check_destination(destination, self.project.root)
        except ProjectError as exc:
            raise SaveError(f"导出目录违反隔离约束：{exc}") from exc
        destination.mkdir(parents=True, exist_ok=True)
        manifest = {
            "format_version": 1,
            "project_id": self.project.project_id,
            "revision": self.revision,
            "exported_at": utc_now(),
            "native_application_acceptance": "not_tested",
            "slib": self.project.metadata.get("slib"),
            "files": [],
        }
        for name, info in self.project.metadata["layers"].items():
            source = native_layer_path(self.project.root, name)
            target = destination / source.name
            if target.exists():
                raise SaveError(f"拒绝覆盖导出文件：{target}")
            shutil.copy2(source, target)
            digest = sha256_file(target)
            if digest != info["working_sha256"]:
                raise SaveError(f"导出校验失败：{name}")
            manifest["files"].append({"file": name, "sha256": digest})
        atomic_write_json(destination / "g4c_export_manifest.json", manifest)
        return destination
