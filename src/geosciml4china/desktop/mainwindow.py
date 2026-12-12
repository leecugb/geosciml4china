"""Qt main window; domain state remains in :mod:`geosciml4china.desktop.document`."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDockWidget, QFileDialog, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .bridge import DesktopBridge
from .document import ProjectDocument
from .errors import DesktopError
from .jobs import PipelineJob
from .project import create_project, discover_slib
from .resources import validate_web_assets


class LocalMapPage(QWebEnginePage):
    """Local-only navigation and JavaScript console forwarding."""

    def __init__(self, index_url: QUrl, profile, bridge: DesktopBridge, parent=None):
        super().__init__(profile, parent)
        self.index_url = index_url
        self.bridge = bridge
        settings = self.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        settings.setAttribute(QWebEngineSettings.JavascriptCanAccessClipboard, False)
        settings.setAttribute(QWebEngineSettings.AllowRunningInsecureContent, False)

    def acceptNavigationRequest(self, url: QUrl, navigation_type, is_main_frame: bool) -> bool:
        allowed = (
            url.scheme() in {"qrc", "blob", "data"}
            if not is_main_frame
            else url == self.index_url or url.scheme() in {"qrc", "about", "blob", "data"}
        )
        if is_main_frame:
            self.bridge.logMessage.emit(f"本地导航：{url.toString()} · allowed={allowed}")
        return allowed

    def createWindow(self, window_type):
        return None

    def javaScriptConsoleMessage(self, level, message, line_number, source_id):
        if int(level) >= 1:
            self.bridge.logMessage.emit(
                f"WebEngine {source_id}:{line_number}: {message}"
            )


class MainWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.document: ProjectDocument | None = None
        self.snapshot: dict | None = None
        self.selected_record: dict | None = None
        self.layer_visibility: dict[str, bool] = {}
        self.job: PipelineJob | None = None
        self.web_ready = False
        self.render_error = ""
        self._warning_hashes = set()
        self._logged_style_state = None
        self.resize(1440, 900)
        self.setWindowTitle("G4C Desktop · MapGIS → GeoSciML")

        self.bridge = DesktopBridge(parent=self)
        self.bridge.documentChanged.connect(self._document_changed)
        self.bridge.featureSelected.connect(self._feature_selected)
        self.bridge.mapReadyChanged.connect(self._map_ready)
        self.bridge.statusMessage.connect(self.statusBar().showMessage)
        self.bridge.logMessage.connect(self.append_log)
        self.bridge.locked = False

        index = validate_web_assets()
        index_url = QUrl.fromLocalFile(str(index))
        self.web = QWebEngineView(self)
        profile = QWebEngineProfile(self.web)
        profile.setHttpCacheType(QWebEngineProfile.NoCache)
        self.page = LocalMapPage(index_url, profile, self.bridge, self.web)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("g4cBridge", self.bridge)
        self.page.setWebChannel(self.channel)
        self.web.setPage(self.page)
        self.web.loadFinished.connect(self._load_finished)
        self.page.loadStarted.connect(lambda: self.append_log("WebEngine loadStarted"))
        self.page.renderProcessTerminated.connect(self._render_process_terminated)
        self.setCentralWidget(self.web)

        self._create_layer_dock()
        self._create_property_dock()
        self._create_log_dock()
        from PySide6.QtCore import QLibraryInfo
        self.append_log(
            "Qt WebEngine 进程目录："
            + QLibraryInfo.path(QLibraryInfo.LibraryPath.LibraryExecutablesPath)
        )
        self._create_actions()
        self.web.load(index_url)
        self.statusBar().showMessage("本地地图正在启动；无需 Mapbox token")

    def _create_layer_dock(self):
        dock = QDockWidget("图层", self)
        self.layer_tree = QTreeWidget(dock)
        self.layer_tree.setHeaderLabels(["名称", "要素数"])
        self.layer_tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.layer_tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.layer_tree.itemChanged.connect(self._layer_checked)
        dock.setWidget(self.layer_tree)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)
        self.layer_dock = dock

    def _create_property_dock(self):
        dock = QDockWidget("属性 / 标签", self)
        panel = QWidget(dock)
        layout = QVBoxLayout(panel)
        self.property_title = QLabel("未选择要素", panel)
        self.property_title.setWordWrap(True)
        layout.addWidget(self.property_title)
        self.property_table = QTableWidget(0, 2, panel)
        self.property_table.setHorizontalHeaderLabels(["字段", "值"])
        self.property_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.property_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.property_table.verticalHeader().setVisible(False)
        self.property_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.property_table.itemChanged.connect(self._property_changed)
        layout.addWidget(self.property_table)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.apply_properties_button = QPushButton("应用属性修改", panel)
        self.apply_properties_button.setEnabled(False)
        self.apply_properties_button.clicked.connect(self.apply_properties)
        buttons.addWidget(self.apply_properties_button)
        layout.addLayout(buttons)
        dock.setWidget(panel)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.property_dock = dock

    def _create_log_dock(self):
        dock = QDockWidget("转换与验证日志", self)
        self.log = QPlainTextEdit(dock)
        self.log.setReadOnly(True)
        self.log.document().setMaximumBlockCount(5000)
        dock.setWidget(self.log)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        self.log_dock = dock
        self.log_dock.hide()

    def _action(self, text, slot=None, shortcut=None, checkable=False):
        action = QAction(text, self)
        action.setCheckable(checkable)
        if shortcut is not None:
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ApplicationShortcut)
        if slot is not None:
            action.triggered.connect(slot)
        return action

    def _create_actions(self):
        file_menu = self.menuBar().addMenu("文件(&F)")
        self.import_action = self._action("导入 MapGIS 目录…", self.import_project, QKeySequence.New)
        self.import_files_action = self._action("打开 MapGIS 文件（多选）…", self.import_mapgis_files, "Ctrl+Shift+O")
        self.open_action = self._action("打开工程…", self.open_project_dialog, QKeySequence.Open)
        self.save_action = self._action("保存工作副本", self.save_document, QKeySequence.Save)
        self.export_action = self._action("导出 MapGIS…", self.export_mapgis, "Ctrl+Shift+E")
        exit_action = self._action("退出", self.close, QKeySequence.Quit)
        for action in (self.import_action, self.import_files_action, self.open_action, self.save_action, self.export_action):
            file_menu.addAction(action)
        file_menu.addSeparator()
        file_menu.addAction(exit_action)

        edit_menu = self.menuBar().addMenu("编辑(&E)")
        self.undo_action = self._action("撤销", self.undo, QKeySequence.Undo)
        self.redo_action = self._action("重做", self.redo, QKeySequence.Redo)
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)

        tools_menu = self.menuBar().addMenu("工具(&T)")
        self.browse_action = self._action("浏览 / 选择", lambda: self.set_tool("browse"), "V", True)
        self.vertices_action = self._action("编辑节点", lambda: self.set_tool("vertices"), "N", True)
        group = QActionGroup(self)
        group.setExclusive(True)
        group.addAction(self.browse_action)
        group.addAction(self.vertices_action)
        self.browse_action.setChecked(True)
        tools_menu.addAction(self.browse_action)
        tools_menu.addAction(self.vertices_action)
        self.fit_action = self._action("适应全图", self.fit_map, "F")
        tools_menu.addAction(self.fit_action)
        self.slib_action = self._action("绑定 / 更换 SLIB 目录…", self.select_slib)
        tools_menu.addAction(self.slib_action)
        self.convert_action = self._action("重新构建 GeoSciML（prepare → convert）", self.run_conversion, "Ctrl+R")
        tools_menu.addAction(self.convert_action)

        view_menu = self.menuBar().addMenu("视图(&V)")
        view_menu.addAction(self.layer_dock.toggleViewAction())
        view_menu.addAction(self.property_dock.toggleViewAction())
        view_menu.addAction(self.log_dock.toggleViewAction())

        help_menu = self.menuBar().addMenu("帮助(&H)")
        help_menu.addAction(self._action("关于与功能边界", self.about))

        toolbar = self.addToolBar("编辑")
        toolbar.setMovable(False)
        for action in (
            self.save_action, self.undo_action, self.redo_action,
            self.browse_action, self.vertices_action, self.fit_action, self.convert_action,
        ):
            toolbar.addAction(action)
        self._update_action_state()

    def append_log(self, message: str) -> None:
        self.log.appendPlainText(message.rstrip())

    def _load_finished(self, ok: bool) -> None:
        self.append_log(f"WebEngine loadFinished={ok} url={self.page.url().toString()}")
        if not ok:
            self.render_error = f"WebEngine loadFinished=False url={self.page.url().toString()}"
            self.log_dock.show()
            self.statusBar().showMessage("本地 WebEngine 页面加载失败；请查看日志")
            self.append_log("本地 WebEngine 页面加载失败")

    def _render_process_terminated(self, status, code: int) -> None:
        self.render_error = f"WebEngine renderer crashed: status={status} exit_code={code}"
        self.log_dock.show()
        self.statusBar().showMessage(
            f"Qt WebEngine 渲染进程崩溃（exit_code={code}）；请检查 Qt 运行库"
        )
        self.append_log(f"WebEngine 渲染进程终止：status={status} exit_code={code}")

    def _map_ready(self, ready: bool) -> None:
        self.web_ready = ready
        if ready:
            self.statusBar().showMessage("本地 MapLibre 已就绪", 5000)
            self.bridge.publish()

    def _document_changed(self, raw: str) -> None:
        self.snapshot = json.loads(raw)
        self._populate_layers()
        self._update_action_state()
        project = self.snapshot.get("project")
        if project:
            self.setWindowTitle(
                f"{project['title']} · revision {project['revision']}"
                f"{' *' if project['dirty'] else ''} · G4C Desktop"
            )
            state = "语义产品过期" if project["productsStale"] else "语义产品当前"
            self.statusBar().showMessage(
                f"revision {project['revision']} · {'未保存' if project['dirty'] else '已保存'} · {state}"
            )
        native = self.snapshot.get("nativeStyle") or {}
        style_state = (
            self.snapshot.get("styleRevision"), native.get("mode"),
            native.get("fingerprint"), native.get("reason"),
        )
        if style_state != self._logged_style_state:
            self._logged_style_state = style_state
            if native.get("mode") == "slib":
                total = sum(layer.get("total", 0) for layer in native.get("layers", {}).values())
                degraded = sum(
                    layer.get("approx", 0) + layer.get("unsupported", 0)
                    for layer in native.get("layers", {}).values()
                )
                self.append_log(
                    f"SLIB 原生预览：{native.get('directory')}；通道={native.get('channel_order')}；"
                    f"要素={total}；降级={degraded}；图片={len(self.snapshot.get('images', {}))}"
                )
            else:
                self.append_log("简化预览：" + str(native.get("reason") or "未绑定 SLIB"))
        for warning in self.snapshot.get("warnings", []):
            digest = hash(warning)
            if digest not in self._warning_hashes:
                self._warning_hashes.add(digest)
                self.append_log("预览警告：" + warning)
        if self.document and self.selected_record and self.selected_record.get("layer"):
            try:
                record = self.document.feature_record(
                    self.selected_record["layer"], self.selected_record["feature_id"]
                )
                record["ok"] = True
                self._set_property_record(record)
            except DesktopError:
                self._set_property_record(None)

    def _populate_layers(self):
        if self.snapshot is None:
            return
        self.layer_tree.blockSignals(True)
        self.layer_tree.clear()
        roots = {
            False: QTreeWidgetItem(["MapGIS 工作副本", ""]),
            True: QTreeWidgetItem(["GeoSciML Lite（只读）", ""]),
        }
        for root in roots.values():
            root.setFlags(root.flags() & ~Qt.ItemIsSelectable)
            self.layer_tree.addTopLevelItem(root)
        for layer in self.snapshot.get("layers", []):
            semantic = bool(layer.get("semantic"))
            key = layer["key"]
            visible = self.layer_visibility.get(key, True)
            self.layer_visibility[key] = visible
            item = QTreeWidgetItem([layer["name"], str(layer["feature_count"])])
            item.setData(0, Qt.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(0, Qt.Checked if visible else Qt.Unchecked)
            item.setToolTip(0, layer["name"])
            if layer.get("read_only_reason"):
                item.setToolTip(0, layer["name"] + "\n" + layer["read_only_reason"])
            roots[semantic].addChild(item)
        for root in roots.values():
            root.setExpanded(True)
            root.setHidden(root.childCount() == 0)
        self.layer_tree.blockSignals(False)

    def _layer_checked(self, item: QTreeWidgetItem, column: int) -> None:
        key = item.data(0, Qt.UserRole)
        if not key:
            return
        visible = item.checkState(0) == Qt.Checked
        self.layer_visibility[key] = visible
        self.bridge.visibilityChanged.emit(key, visible)

    def _feature_selected(self, raw: str) -> None:
        record = json.loads(raw)
        self._set_property_record(record or None)

    def _set_property_record(self, record: dict | None) -> None:
        self.selected_record = record
        self.property_table.blockSignals(True)
        self.property_table.setRowCount(0)
        if not record:
            self.property_title.setText("未选择要素")
            self.apply_properties_button.setEnabled(False)
            self.property_table.blockSignals(False)
            return
        self.property_title.setText(
            f"{record.get('layer_name')}\n{record.get('feature_id')}"
            + (f"\n{record['read_only_reason']}" if record.get("read_only_reason") else "")
        )
        fields = record.get("fields", [])
        self.property_table.setRowCount(len(fields))
        any_editable = False
        for row, field in enumerate(fields):
            name = QTableWidgetItem(field["name"])
            name.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            value = field.get("value")
            if isinstance(value, (dict, list)):
                text = json.dumps(value, ensure_ascii=False)
            elif value is None:
                text = ""
            elif isinstance(value, bool):
                text = "true" if value else "false"
            else:
                text = str(value)
            value_item = QTableWidgetItem(text)
            value_item.setData(Qt.UserRole, field)
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            if field.get("editable") and record.get("layer") and not self.bridge.locked:
                flags |= Qt.ItemIsEditable
                any_editable = True
            value_item.setFlags(flags)
            value_item.setToolTip(f"{field['dtype']} · {'可编辑' if flags & Qt.ItemIsEditable else '只读'}")
            self.property_table.setItem(row, 0, name)
            self.property_table.setItem(row, 1, value_item)
        self.apply_properties_button.setEnabled(any_editable)
        self.property_table.blockSignals(False)

    def _property_changed(self, item):
        if item.column() == 1 and self.selected_record:
            self.apply_properties_button.setEnabled(
                bool(self.selected_record.get("layer")) and not self.bridge.locked
            )

    def apply_properties(self) -> None:
        if not self.document or not self.selected_record or not self.selected_record.get("layer"):
            return
        changes = {}
        for row in range(self.property_table.rowCount()):
            item = self.property_table.item(row, 1)
            field = item.data(Qt.UserRole)
            if field.get("editable"):
                changes[field["name"]] = item.text()
        if not changes:
            return
        raw = self.bridge.applyProperties(
            self.selected_record["layer"], self.selected_record["feature_id"],
            self.document.revision, json.dumps(changes, ensure_ascii=False),
        )
        result = json.loads(raw)
        if not result.get("ok"):
            QMessageBox.warning(self, "属性修改被拒绝", result.get("error", "未知错误"))
        else:
            self.statusBar().showMessage("属性事务已提交；旧语义产品已标为过期", 5000)

    def set_document(self, document: ProjectDocument) -> None:
        self.document = document
        self.selected_record = None
        self.layer_visibility.clear()
        self._set_property_record(None)
        self.bridge.set_document(document)
        self.append_log(
            f"打开工程：{document.project.root}；revision={document.revision}；"
            f"图层={len(document.layers)}"
        )

    def _guard_unsaved(self) -> bool:
        if not self.document or not self.document.dirty:
            return True
        choice = QMessageBox.warning(
            self, "未保存修改", "当前 MapGIS 工作副本有未保存修改。",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if choice == QMessageBox.Cancel:
            return False
        if choice == QMessageBox.Save:
            return self.save_document()
        return True

    def import_project(self) -> bool:
        if not self._guard_unsaved():
            return False
        source = QFileDialog.getExistingDirectory(self, "选择原始 MapGIS 图幅目录（只读）")
        return self._import_source(source, Path(source).name) if source else False

    def import_mapgis_files(self) -> bool:
        if not self._guard_unsaved():
            return False
        files, _ = QFileDialog.getOpenFileNames(
            self, "打开 MapGIS 矢量文件（可多选，须同目录）", "",
            "MapGIS 矢量 (*.wt *.wl *.wp);;MapGIS 点 (*.wt);;MapGIS 线 (*.wl);;MapGIS 面 (*.wp)",
        )
        if not files:
            return False
        return self._import_source(files, Path(files[0]).parent.name)

    def _import_source(self, source, default_code: str) -> bool:
        destination = QFileDialog.getExistingDirectory(
            self, "选择空目录作为工程工作副本（可在对话框中新建文件夹）"
        )
        if not destination:
            return False
        code, ok = QInputDialog.getText(
            self, "图幅信息", "图幅号 / 数据代码：", text=default_code
        )
        if not ok:
            return False
        source_root = Path(source) if isinstance(source, (str, Path)) else Path(source[0]).parent
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            project = create_project(source, destination, code=code)
            document = ProjectDocument(project)
            detected = discover_slib(source_root)
            if detected is not None:
                document.set_slib(detected)
            self.set_document(document)
            if detected is None:
                choice = QMessageBox.question(
                    self, "SLIB 原生预览", "是否选择 MapGIS SLIB 目录？取消则使用简化预览。",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
                )
                if choice == QMessageBox.Yes:
                    self.select_slib()
            return True
        except Exception as exc:
            QMessageBox.critical(self, "导入失败", str(exc))
            return False
        finally:
            QApplication.restoreOverrideCursor()

    def select_slib(self) -> bool:
        if not self.document or self.bridge.locked:
            return False
        current = self.document.project.metadata.get("slib") or {}
        directory = QFileDialog.getExistingDirectory(
            self, "选择 SLIB 目录", current.get("directory") or ""
        )
        if not directory:
            return False
        order, ok = QInputDialog.getItem(
            self, "ColorLib 通道", "颜色通道（仅在有真值依据时选择 YMCK）：",
            ["KCMY", "YMCK"],
            0 if current.get("channel_order", "KCMY") == "KCMY" else 1,
            False,
        )
        if not ok:
            return False
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            old_revision = self.document.revision
            old_dirty = self.document.dirty
            self.document.set_slib(directory, order)
            assert self.document.revision == old_revision
            assert self.document.dirty == old_dirty
            self.bridge.publish()
            self.statusBar().showMessage("SLIB 原生样式已应用；原生数据 revision 未改变", 6000)
            return True
        except Exception as exc:
            QMessageBox.critical(self, "SLIB 绑定失败", str(exc))
            return False
        finally:
            QApplication.restoreOverrideCursor()

    def open_project_dialog(self) -> bool:
        if not self._guard_unsaved():
            return False
        root = QFileDialog.getExistingDirectory(self, "打开 G4C 工程目录")
        return self.open_project_path(root) if root else False

    def open_project_path(self, root: str) -> bool:
        try:
            self.set_document(ProjectDocument.open(root))
            return True
        except Exception as exc:
            QMessageBox.critical(self, "打开工程失败", str(exc))
            return False

    def save_document(self) -> bool:
        if not self.document:
            return False
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.document.save()
            self.bridge.publish()
            self.append_log(f"保存成功：revision={self.document.revision}")
            self.statusBar().showMessage("MapGIS 工作副本已保存并回读校验", 5000)
            return True
        except Exception as exc:
            self.append_log("保存失败：" + str(exc))
            QMessageBox.critical(self, "保存失败", str(exc))
            return False
        finally:
            QApplication.restoreOverrideCursor()

    def export_mapgis(self) -> bool:
        if not self.document:
            return False
        if self.document.dirty:
            choice = QMessageBox.question(
                self, "先保存", "导出前必须保存当前修改。现在保存？",
                QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Save,
            )
            if choice != QMessageBox.Save or not self.save_document():
                return False
        destination = QFileDialog.getExistingDirectory(self, "选择空目录导出 MapGIS")
        if not destination:
            return False
        try:
            path = self.document.export_mapgis(destination)
            QMessageBox.information(
                self, "导出完成",
                f"已导出到：{path}\n\nReader 回读/文件哈希已验证；真实 MapGIS 原生应用打开、保存验收未执行。",
            )
            return True
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return False

    def undo(self) -> None:
        if self.document:
            result = json.loads(self.bridge.undo(self.document.revision))
            if not result.get("ok"):
                self.statusBar().showMessage(result.get("error", "撤销失败"), 5000)

    def redo(self) -> None:
        if self.document:
            result = json.loads(self.bridge.redo(self.document.revision))
            if not result.get("ok"):
                self.statusBar().showMessage(result.get("error", "重做失败"), 5000)

    def set_tool(self, tool: str) -> None:
        self.bridge.setTool(tool)
        self.statusBar().showMessage(
            "节点模式：拖动节点；单击蓝色中点插入；Alt+单击节点删除。Esc 取消选择。"
            if tool == "vertices" else "浏览 / 选择", 5000,
        )

    def fit_map(self) -> None:
        self.bridge.fitMapRequested.emit()

    def run_conversion(self) -> bool:
        if not self.document or self.job:
            return False
        if not self.document.can_convert:
            QMessageBox.warning(self, "不能自动转换", self.document.conversion_unavailable_reason)
            return False
        if self.document.dirty:
            choice = QMessageBox.question(
                self, "先保存", "转换读取磁盘工作副本。请先保存修改。",
                QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Save,
            )
            if choice != QMessageBox.Save or not self.save_document():
                return False
        self.log_dock.show()
        self.append_log(f"启动独立转换进程：revision={self.document.revision}")
        self.job = PipelineJob(self.document.project.root, self.document.revision, self)
        self.job.output.connect(self.append_log)
        self.job.failed.connect(self.append_log)
        self.job.finished.connect(self._pipeline_finished)
        self.bridge.locked = True
        self._update_action_state()
        self._set_property_record(self.selected_record)
        self.job.start()
        return True

    def _pipeline_finished(self, receipt: dict) -> None:
        self.bridge.locked = False
        job = self.job
        self.job = None
        if job is not None:
            job.deleteLater()
        if self.document:
            try:
                self.document.project.reload_metadata()
            except Exception as exc:
                self.append_log("任务后工程状态校验失败：" + str(exc))
        success = receipt.get("exit_code") == 0 and receipt.get("status") == "current"
        self.append_log("任务回执：" + json.dumps(receipt, ensure_ascii=False))
        self.bridge.publish()
        self._set_property_record(self.selected_record)
        if success:
            self.statusBar().showMessage(
                "GeoSciML 构建与运行验证完成；这不等同于独立地质准确率验证", 8000
            )
        else:
            QMessageBox.warning(
                self, "转换未完成",
                receipt.get("error") or f"子进程退出码 {receipt.get('exit_code')}；详见日志。",
            )

    def _update_action_state(self) -> None:
        if not hasattr(self, "save_action"):
            return
        document = self.document
        locked = self.bridge.locked
        self.import_action.setEnabled(not locked)
        self.import_files_action.setEnabled(not locked)
        self.open_action.setEnabled(not locked)
        self.save_action.setEnabled(bool(document and document.dirty and not locked))
        self.export_action.setEnabled(bool(document and not locked))
        self.undo_action.setEnabled(bool(document and document.can_undo and not locked))
        self.redo_action.setEnabled(bool(document and document.can_redo and not locked))
        self.vertices_action.setEnabled(bool(document and not locked))
        self.slib_action.setEnabled(bool(document and not locked))
        self.convert_action.setEnabled(bool(document and document.can_convert and not locked and not self.job))
        if self.job:
            self.convert_action.setText("GeoSciML 转换运行中…")
        else:
            self.convert_action.setText("重新构建 GeoSciML（prepare → convert）")

    def about(self) -> None:
        QMessageBox.about(
            self, "G4C Desktop",
            "MapGIS 工作副本 → GeoSciML 4.1\n\n"
            "PySide6 + MapLibre GL JS；本地离线地图，无 Mapbox token。\n"
            "支持直接多选 WT/WL/WP，并按绑定的 SLIB 渲染颜色、简单线型、花纹和 Subgraph 图标。\n"
            "编辑参考 OSM iD 交互，但不使用 OSM API、图模型或在线提交。\n\n"
            "首版保持要素行数和行序，只编辑现有 Point/LineString/简单 Polygon；"
            "Multi*、带洞面、文本 WT、拓扑和 split/merge 只读。\n"
            "地图为交互近似预览，正式出图仍使用现有 GeoPDF 流程。",
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.job:
            choice = QMessageBox.question(
                self, "任务正在运行", "退出将终止转换子进程。继续？",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if choice != QMessageBox.Yes:
                event.ignore()
                return
            job = self.job
            job.cancel()
            if job.process is not None:
                job.process.waitForFinished(5000)
        if self._guard_unsaved():
            event.accept()
        else:
            event.ignore()
