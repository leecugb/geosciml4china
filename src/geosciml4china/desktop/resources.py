"""Local WebEngine resources and integrity checks."""
from __future__ import annotations

import json
from pathlib import Path

from .errors import ProjectError
from .project import sha256_file


def web_root() -> Path:
    return Path(__file__).resolve().parent / "web"


def validate_web_assets() -> Path:
    root = web_root()
    index = root / "index.html"
    if not index.is_file():
        raise ProjectError(f"桌面页面缺失：{index}")
    manifest_path = root / "vendor" / "assets.json"
    if not manifest_path.is_file():
        raise ProjectError(
            "本地 MapLibre 资源尚未安装。开发环境请从 source/frontend 的 "
            "npm lockfile 安装 maplibre-gl，并运行 source/tools/copy_maplibre_assets.py；"
            "应用不会回退到 CDN"
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name, expected in manifest.get("files", {}).items():
        path = root / "vendor" / name
        if not path.is_file() or sha256_file(path) != expected:
            raise ProjectError(f"本地地图资源完整性校验失败：{name}")
    for name in ("app.js", "app.css", "editing.js", "bootstrap.mjs"):
        if not (root / name).is_file():
            raise ProjectError(f"桌面资源缺失：{name}")
    return index
