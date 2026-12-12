"""Whitelist-only QWebChannel bridge between the native document and map."""
from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from .document import ProjectDocument
from .errors import DesktopError
from .style import build_style


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class DesktopBridge(QObject):
    documentChanged = Signal(str)
    featureSelected = Signal(str)
    editStateChanged = Signal(str)
    mapReadyChanged = Signal(bool)
    toolChanged = Signal(str)
    visibilityChanged = Signal(str, bool)
    fitMapRequested = Signal()
    statusMessage = Signal(str)
    logMessage = Signal(str)

    def __init__(self, document: ProjectDocument | None = None, parent=None):
        super().__init__(parent)
        self.document = document
        self.map_ready = False
        self.locked = False

    def set_document(self, document: ProjectDocument | None) -> None:
        self.document = document
        self.publish()

    def _empty_snapshot(self) -> dict:
        return {
            "apiVersion": 1, "project": None, "layers": [],
            "style": build_style([], include_data=False),
            "images": {}, "nativeStyle": {"mode": "fallback", "layers": {}},
            "styleRevision": 0,
            "liteFiles": [], "warnings": [],
        }

    def snapshot(self) -> dict:
        return self.document.snapshot() if self.document is not None else self._empty_snapshot()

    def publish(self) -> None:
        snapshot = self.snapshot()
        self.documentChanged.emit(_json(snapshot))
        if self.document is not None:
            self.editStateChanged.emit(_json(snapshot["project"]))

    def _result(self, callback, *args) -> str:
        if self.document is None:
            return _json({"ok": False, "error": "尚未打开工程"})
        if self.locked:
            return _json({"ok": False, "error": "GeoSciML 转换运行中，编辑暂时锁定"})
        try:
            if isinstance(callback, str):
                callback = getattr(self.document, callback)
            changed = callback(*args)
            if changed:
                self.publish()
            return _json({
                "ok": True, "changed": bool(changed),
                "revision": self.document.revision,
                "dirty": self.document.dirty,
            })
        except DesktopError as exc:
            return _json({"ok": False, "error": str(exc), "revision": self.document.revision})
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            return _json({"ok": False, "error": f"命令格式无效：{exc}"})

    @Slot(result=str)
    def getSnapshot(self) -> str:
        return _json(self.snapshot())

    @Slot(str, str, int, str, result=str)
    def applyGeometry(self, layer: str, feature_id: str, revision: int, geometry: str) -> str:
        try:
            parsed = json.loads(geometry)
        except json.JSONDecodeError as exc:
            return _json({"ok": False, "error": f"GeoJSON 无效：{exc}"})
        return self._result("update_geometry", layer, feature_id, parsed, revision)

    @Slot(str, str, int, str, result=str)
    def applyProperties(self, layer: str, feature_id: str, revision: int, changes: str) -> str:
        try:
            parsed = json.loads(changes)
        except json.JSONDecodeError as exc:
            return _json({"ok": False, "error": f"属性 JSON 无效：{exc}"})
        return self._result("update_properties", layer, feature_id, parsed, revision)

    @Slot(int, result=str)
    def undo(self, revision: int) -> str:
        return self._result("undo", revision)

    @Slot(int, result=str)
    def redo(self, revision: int) -> str:
        return self._result("redo", revision)

    @Slot(str, str, result=str)
    def selectFeature(self, layer: str, feature_id: str) -> str:
        if self.document is None:
            return _json({"ok": False, "error": "尚未打开工程"})
        try:
            record = self.document.feature_record(layer, feature_id)
            record["ok"] = True
            payload = _json(record)
            self.featureSelected.emit(payload)
            return payload
        except DesktopError as exc:
            return _json({"ok": False, "error": str(exc)})

    @Slot(str, result=str)
    def selectSemanticFeature(self, properties: str) -> str:
        try:
            values = json.loads(properties)
            record = {
                "ok": True,
                "layer": None,
                "layer_name": values.pop("_g4c_layer", "GeoSciML Lite"),
                "feature_id": values.get("G4C_ID"),
                "geometry_editable": False,
                "read_only_reason": "GeoSciML Lite 是派生只读产品",
                "revision": self.document.revision if self.document else None,
                "fields": [
                    {"name": key, "value": value, "dtype": "json", "editable": False}
                    for key, value in values.items()
                ],
            }
            payload = _json(record)
            self.featureSelected.emit(payload)
            return payload
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            return _json({"ok": False, "error": f"语义属性无效：{exc}"})

    @Slot(bool, str)
    def setMapReady(self, ready: bool, message: str = "") -> None:
        self.map_ready = bool(ready)
        self.mapReadyChanged.emit(self.map_ready)
        if message:
            self.statusMessage.emit(message)

    @Slot(str)
    def reportMapError(self, message: str) -> None:
        self.logMessage.emit(message)

    @Slot(str)
    def setTool(self, tool: str) -> None:
        if tool not in {"browse", "vertices"}:
            return
        self.toolChanged.emit(tool)

    @Slot()
    def clearSelection(self) -> None:
        self.featureSelected.emit("{}")
