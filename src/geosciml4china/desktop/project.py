"""MapGIS-backed desktop projects.

The native source directory is an immutable import source.  The project root is
also a geosciml4china sheet root, so the existing prepare/convert pipeline can
run without a second geological interpretation implementation.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from pymapgis import Reader

from geosciml4china.sheets import Sheet, get_sheet, list_sheets, register_sheet

from .errors import ProjectError

FORMAT_VERSION = 1
PROJECT_DIR = ".g4c"
PROJECT_FILE = "project.json"
TRANSACTION_FILE = "save-transaction.json"
NATIVE_SUFFIXES = {".wt", ".wl", ".wp"}
SLIB_REQUIRED = ("Subgraph.lib", "LINESTY.lib", "Fillgrph.lib", "Colorlib.lib")
SLIB_OPTIONAL = ("Pcolor.lib",)


def slib_binding(directory: str | Path, channel_order: str = "KCMY") -> dict:
    """Describe an explicit SLIB binding without modifying the library."""
    directory = Path(directory).resolve()
    channel_order = channel_order.upper()
    if channel_order not in {"KCMY", "YMCK"}:
        raise ProjectError("ColorLib 通道只能是 KCMY 或显式 YMCK")
    files = {}
    for name in SLIB_REQUIRED + SLIB_OPTIONAL:
        path = directory / name
        if not path.is_file():
            if name in SLIB_REQUIRED:
                raise ProjectError(f"SLIB 缺少必需库：{path}")
            continue
        files[name] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    return {
        "directory": str(directory),
        "channel_order": channel_order,
        "fill_library": "auto",
        "files": files,
    }


def validate_slib_binding(config: dict) -> None:
    """Fail closed on relocation or content drift until the user rebinds."""
    directory = Path(config.get("directory", ""))
    if not directory.is_absolute():
        raise ProjectError("SLIB 绑定必须使用已解析目录")
    for name, expected in config.get("files", {}).items():
        path = directory / name
        if not path.is_file():
            raise ProjectError(f"SLIB 文件不存在，请重新绑定：{path}")
        if path.stat().st_size != expected.get("bytes") or sha256_file(path) != expected.get("sha256"):
            raise ProjectError(f"SLIB 内容已变化，请显式重新绑定：{path}")
    if not set(SLIB_REQUIRED).issubset(config.get("files", {})):
        raise ProjectError("SLIB 绑定的必需库清单不完整")


def discover_slib(source_root: str | Path) -> Path | None:
    source_root = Path(source_root)
    for candidate in (source_root / "SLIB", source_root / "slib"):
        if candidate.is_dir() and all((candidate / name).is_file() for name in SLIB_REQUIRED):
            return candidate
    return None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_write_json(path: str | Path, value: dict) -> None:
    """Write JSON beside its destination and atomically replace the old file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _native_files(source: str | Path | Iterable[str | Path]):
    if isinstance(source, (str, os.PathLike)):
        path = Path(source)
        if path.is_dir():
            files = sorted(
                item for item in path.iterdir()
                if item.is_file() and item.suffix.lower() in NATIVE_SUFFIXES
            )
            return path, files
        return path.parent, [path]
    files = [Path(item) for item in source]
    if not files:
        raise ProjectError("未选择 MapGIS WT/WL/WP 文件")
    parents = {item.resolve().parent for item in files}
    if len(parents) != 1:
        raise ProjectError("首版要求所有 MapGIS 图层位于同一源目录")
    return files[0].parent, files


def _is_utm_north(crs) -> bool:
    if crs is None:
        return False
    try:
        values = crs.to_dict()
        if values.get("proj") == "utm":
            return "south" not in values
        return (
            values.get("proj") == "tmerc"
            and abs(float(values.get("k", 0)) - 0.9996) < 1e-9
            and float(values.get("y_0", 0)) == 0
        )
    except (TypeError, ValueError):
        return False


def _check_destination(destination: Path, source_root: Path) -> None:
    source_resolved = source_root.resolve()
    destination_resolved = destination.resolve()
    if (
        source_resolved == destination_resolved
        or source_resolved in destination_resolved.parents
        or destination_resolved in source_resolved.parents
    ):
        raise ProjectError("工程目录不得与源目录相同或相互嵌套")
    if destination.exists() and any(destination.iterdir()):
        raise ProjectError("目标工程目录必须为空，不能覆盖已有文件")


def _copy_sidecars(source_root: Path, destination: Path) -> None:
    data = source_root / "data"
    if data.is_dir():
        shutil.copytree(data, destination / "data")
    for pattern in ("*.json", "*.csv"):
        for path in source_root.glob(pattern):
            if path.is_file():
                shutil.copy2(path, destination / path.name)


def _journal_path(root: Path, relative: str, *, allow_root: bool = False) -> Path:
    if not isinstance(relative, str) or not relative:
        raise ProjectError("保存事务日志包含空路径")
    path = (root / relative).resolve()
    if path == root:
        if allow_root:
            return path
        raise ProjectError("保存事务日志不得指向工程根本身")
    if root.resolve() not in path.parents:
        raise ProjectError(f"保存事务日志路径越界：{relative!r}")
    return path


def native_layer_path(root: Path, name: str) -> Path:
    """Resolve one native layer inside *root*, rejecting metadata path escapes."""
    root = Path(root).resolve()
    if not isinstance(name, str) or not name:
        raise ProjectError("工程图层名不能为空")
    if any(token in name for token in ("/", "\\", "\x00", ":")):
        raise ProjectError(f"工程图层路径越界或不是单层文件名：{name!r}")
    if Path(name).name != name or Path(name).is_absolute():
        raise ProjectError(f"工程图层路径越界：{name!r}")
    if Path(name).suffix.lower() not in NATIVE_SUFFIXES:
        raise ProjectError(f"工程图层不是允许的 WT/WL/WP 文件：{name!r}")
    candidate = root / name
    if candidate.is_symlink():
        raise ProjectError(f"工程原生图层不得使用符号链接：{name!r}")
    resolved = candidate.resolve()
    if resolved == root or root not in resolved.parents:
        raise ProjectError(f"工程图层路径越界：{name!r}")
    return resolved


def _validate_manifest_layer_paths(root: Path, metadata: dict) -> None:
    for name in (metadata.get("layers") or {}):
        native_layer_path(root, name)


def _recover_transaction(root: Path) -> None:
    journal_path = root / PROJECT_DIR / TRANSACTION_FILE
    if not journal_path.exists():
        return
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    state = journal.get("state")
    backup = _journal_path(root, journal.get("backup_dir"))
    backup_relative = backup.relative_to(root.resolve())
    if backup_relative.parts[:2] != (PROJECT_DIR, "backups") or len(backup_relative.parts) != 3:
        raise ProjectError("保存事务日志的备份目录不在 .g4c/backups/<id> 内")
    if state == "committing":
        for relative in journal.get("layers", []):
            target = native_layer_path(root, relative)
            saved = _journal_path(root, str(Path(journal["backup_dir"]) / target.name))
            if not saved.is_file():
                raise ProjectError(f"保存恢复失败：缺少备份 {saved}")
            temporary = target.with_name(f".{target.name}.recovery.tmp{target.suffix}")
            shutil.copy2(saved, temporary)
            os.replace(temporary, target)
        old_metadata = backup / PROJECT_FILE
        if old_metadata.is_file():
            temporary = root / PROJECT_DIR / f".{PROJECT_FILE}.recovery.tmp"
            shutil.copy2(old_metadata, temporary)
            os.replace(temporary, root / PROJECT_DIR / PROJECT_FILE)
    elif state not in {"prepared", "committed"}:
        raise ProjectError(f"无法识别保存事务状态：{state!r}")
    for relative in journal.get("temporary", []):
        if Path(relative).name != relative or Path(relative).suffix.lower() not in NATIVE_SUFFIXES:
            raise ProjectError(f"保存事务日志包含非法临时路径：{relative!r}")
        path = _journal_path(root, relative)
        if path.exists():
            path.unlink()
    journal_path.unlink()
    if state == "committed" and backup.is_dir():
        shutil.rmtree(backup)


def _validate_hashes(root: Path, metadata: dict) -> None:
    _validate_manifest_layer_paths(root, metadata)
    for name, layer in metadata.get("layers", {}).items():
        path = native_layer_path(root, name)
        if not path.is_file():
            raise ProjectError(f"工程图层缺失：{name}")
        expected = layer.get("working_sha256")
        if expected and sha256_file(path) != expected:
            raise ProjectError(
                f"工程图层在应用外被修改或保存事务未完成：{name}；"
                "为避免错用语义行号，请恢复备份或重新导入"
            )


class Project:
    """A single native-CRS MapGIS working-copy project."""

    def __init__(self, root: str | Path, metadata: dict):
        self.root = Path(root).resolve()
        self.metadata = metadata

    @property
    def project_id(self) -> str:
        return self.metadata["project_id"]

    @property
    def sheet_key(self) -> str:
        return self.metadata["sheet_key"]

    @property
    def title(self) -> str:
        return self.metadata["title"]

    @property
    def revision(self) -> int:
        return int(self.metadata.get("revision", 0))

    @property
    def products_stale(self) -> bool:
        built = self.metadata.get("built_revision")
        return built is None or int(built) != self.revision

    def sheet(self) -> Sheet:
        base_key = self.metadata.get("base_sheet_key")
        if base_key:
            base = get_sheet(base_key)
            return replace(base, key=self.sheet_key, root=self.root)
        return Sheet(
            key=self.sheet_key,
            code=self.metadata.get("code") or self.title,
            title=self.title,
            root=self.root,
        )

    def register(self) -> Sheet:
        sheet = self.sheet()
        register_sheet(sheet)
        return sheet

    def write_metadata(self, metadata: dict | None = None) -> None:
        if metadata is not None:
            self.metadata = metadata
        atomic_write_json(self.root / PROJECT_DIR / PROJECT_FILE, self.metadata)

    def reload_metadata(self) -> None:
        path = self.root / PROJECT_DIR / PROJECT_FILE
        metadata = json.loads(path.read_text(encoding="utf-8"))
        _validate_hashes(self.root, metadata)
        self.metadata = metadata

    def validate_working_hashes(self) -> None:
        _validate_hashes(self.root, self.metadata)


def create_project(
    source: str | Path | Iterable[str | Path],
    destination: str | Path,
    *,
    code: str = "",
    title: str = "",
) -> Project:
    """Import native files and declared sidecars into an empty project root."""
    source_root, files = _native_files(source)
    destination = Path(destination).resolve()
    _check_destination(destination, source_root)
    files = [path.resolve() for path in files]
    if not files:
        raise ProjectError("源目录没有 .WT/.WL/.WP 文件")
    for path in files:
        if not path.is_file() or path.suffix.lower() not in NATIVE_SUFFIXES:
            raise ProjectError(f"不是有效的 MapGIS 矢量文件：{path}")
        if len({item.name.casefold() for item in files}) != len(files):
            raise ProjectError("源图层文件名存在大小写冲突")

    destination.mkdir(parents=True, exist_ok=True)
    (destination / PROJECT_DIR).mkdir(exist_ok=True)
    code = code.strip() or source_root.name
    title = title.strip() or code
    layers: dict[str, dict] = {}
    source_entries = []
    for source_path in files:
        target = destination / source_path.name
        shutil.copy2(source_path, target)
        source_hash = sha256_file(source_path)
        if sha256_file(target) != source_hash:
            raise ProjectError(f"工作副本复制校验失败：{source_path.name}")
        try:
            with Reader(str(target), make_valid=False, read_graphic_params=True) as reader:
                count = len(reader.geodataframe)
                crs = reader.crs or reader.geodataframe.crs
                scale_factor = float(reader.coordinate_scale_factor or 1.0)
                crs_wkt = crs.to_wkt() if crs is not None else None
        except Exception as exc:
            raise ProjectError(f"无法读取 {source_path.name}：{exc}") from exc
        layers[source_path.name] = {
            "source_path": str(source_path),
            "source_sha256": source_hash,
            "working_sha256": source_hash,
            "feature_count": count,
            "feature_ids": [uuid.uuid4().hex for _ in range(count)],
            "crs_wkt": crs_wkt,
            "map_scale": scale_factor * 1000.0,
            "preserve_utm": _is_utm_north(crs),
        }
        source_entries.append({
            "file": source_path.name,
            "path": str(source_path),
            "sha256": source_hash,
        })
    _copy_sidecars(source_root, destination)

    project_id = uuid.uuid4().hex
    base_sheet_key = None
    for candidate in list_sheets():
        if candidate.code.casefold() == code.casefold():
            base_sheet_key = candidate.key
            break
    sheet_key = base_sheet_key or f"desktop_{project_id[:10]}"
    crs_material = "\n".join(sorted({
        layer["crs_wkt"] or "" for layer in layers.values()
    }))
    metadata = {
        "format_version": FORMAT_VERSION,
        "project_id": project_id,
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "title": title,
        "code": code,
        "source_root": str(source_root.resolve()),
        "source_files": source_entries,
        "sheet_key": sheet_key,
        "base_sheet_key": base_sheet_key,
        "revision": 0,
        "built_revision": None,
        "products_status": "not_built",
        "style_revision": 0,
        "slib": None,
        "crs_version": hashlib.sha256(crs_material.encode("utf-8")).hexdigest(),
        "layers": layers,
    }
    project = Project(destination, metadata)
    project.write_metadata()
    project.register()
    return project


def open_project(root: str | Path, *, validate_hashes: bool = True) -> Project:
    root = Path(root).resolve()
    _recover_transaction(root)
    path = root / PROJECT_DIR / PROJECT_FILE
    if not path.is_file():
        raise ProjectError(f"不是 G4C 桌面工程：缺少 {path}")
    metadata = json.loads(path.read_text(encoding="utf-8"))
    if metadata.get("format_version") != FORMAT_VERSION:
        raise ProjectError(
            f"不支持的工程格式版本：{metadata.get('format_version')!r}"
        )
    _validate_manifest_layer_paths(root, metadata)
    if validate_hashes:
        _validate_hashes(root, metadata)
    project = Project(root, metadata)
    project.register()
    return project
