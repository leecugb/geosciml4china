"""Application entry point and real WebEngine smoke-test driver."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def _configure_qt_runtime(candidates: list[Path] | None = None) -> None:
    """Make Conda Qt DLLs visible to QtWebEngineProcess in this process only."""
    if os.name != "nt":
        return
    if candidates is None:
        candidates = [Path(sys.prefix) / "Library" / "bin"]
    for directory in candidates:
        if not directory.is_dir() or not (directory / "Qt6Core.dll").is_file():
            continue
        try:
            os.add_dll_directory(str(directory))
        except (OSError, AttributeError):
            pass
        current = os.environ.get("PATH", "").split(os.pathsep)
        if str(directory).casefold() not in {item.casefold() for item in current}:
            os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="g4c-desktop")
    parser.add_argument("--project", help="open an existing .g4c project root")
    parser.add_argument("--slib", help="explicitly bind a MapGIS SLIB directory")
    parser.add_argument("--channel-order", choices=("KCMY", "YMCK"), default="KCMY")
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--smoke-output", type=Path)
    parser.add_argument("--smoke-timeout-ms", type=int, default=45000)
    args = parser.parse_args(argv)
    if args.smoke_test and not args.project:
        parser.error("--smoke-test requires --project")
    if args.slib and not args.project:
        parser.error("--slib requires --project")
    try:
        _configure_qt_runtime()
        from PySide6.QtCore import QTimer, Qt
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("PySide6"):
            print("G4C Desktop 需要可选依赖，请安装 geosciml4china[desktop]", file=sys.stderr)
            return 2
        raise
    _configure_qt_runtime([Path(sys.prefix) / "Library" / "lib" / "qt6" / "bin"])

    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    application = QApplication([sys.argv[0]])
    application.setApplicationName("G4C Desktop")
    application.setOrganizationName("geosciml4china")
    from .mainwindow import MainWindow
    try:
        window = MainWindow()
    except Exception as exc:
        if args.smoke_test:
            print(json.dumps({"ready": False, "error": str(exc)}, ensure_ascii=False), flush=True)
        else:
            QMessageBox.critical(None, "G4C Desktop 启动失败", str(exc))
        return 2
    window.show()
    if args.smoke_test:
        print("smoke: native window created", flush=True)
    if args.project:
        if args.smoke_test:
            from .document import ProjectDocument
            try:
                window.set_document(ProjectDocument.open(args.project))
            except Exception as exc:
                print(json.dumps({"ready": False, "error": str(exc)}, ensure_ascii=False), flush=True)
                return 2
        elif not window.open_project_path(args.project):
            return 2
    if args.slib:
        try:
            window.document.set_slib(args.slib, args.channel_order)
            window.bridge.publish()
        except Exception as exc:
            if args.smoke_test:
                print(json.dumps({"ready": False, "error": str(exc)}, ensure_ascii=False), flush=True)
            else:
                QMessageBox.critical(window, "SLIB 绑定失败", str(exc))
            return 2
    if args.smoke_test:
        print("smoke: project opened", flush=True)

    if args.smoke_test:
        started = time.monotonic()
        timer = QTimer(window)
        timer.setInterval(250)
        watchdog = QTimer(window)
        watchdog.setSingleShot(True)
        busy = {"value": False}
        last_inspection = {"value": None}
        completed = {"value": False}

        def finish(code: int, payload: dict) -> None:
            if completed["value"]:
                return
            completed["value"] = True
            timer.stop()
            watchdog.stop()
            payload.setdefault("log", window.log.toPlainText()[-4000:])
            print(json.dumps(payload, ensure_ascii=False), flush=True)
            if args.smoke_output:
                args.smoke_output.parent.mkdir(parents=True, exist_ok=True)
                if not window.grab().save(str(args.smoke_output)):
                    application.exit(3)
                    return
            application.exit(code)

        def drive(result: dict) -> None:
            timer.stop()
            watchdog.start(7000)

            def target_ready(raw) -> None:
                try:
                    target = json.loads(raw) if isinstance(raw, str) else raw
                except json.JSONDecodeError:
                    target = None
                if not target:
                    finish(4, {"ready": False, "error": "no editable feature target", **result})
                    return
                from PySide6.QtCore import QPoint
                from PySide6.QtTest import QTest
                widget = window.web.focusProxy() or window.web
                QTest.mouseClick(
                    widget, Qt.LeftButton, Qt.NoModifier,
                    QPoint(int(round(target["x"])), int(round(target["y"]))),
                )

                def verify_selection() -> None:
                    if not window.selected_record or window.property_table.rowCount() < 1:
                        finish(4, {"ready": False, "error": "map click did not select a feature", **result})
                        return
                    if not window.selected_record.get("geometry_editable"):
                        finish(4, {"ready": False, "error": "selected smoke target is not editable", **result})
                        return
                    window.vertices_action.trigger()
                    result["selectedLayer"] = window.selected_record.get("layer")
                    result["propertyFields"] = window.property_table.rowCount()

                    def verify_tool(raw) -> None:
                        try:
                            interaction = json.loads(raw) if isinstance(raw, str) else raw
                        except json.JSONDecodeError:
                            interaction = None
                        result["interaction"] = interaction
                        if not interaction or interaction.get("tool") != "vertices":
                            finish(4, {"ready": False, "error": "vertex action did not reach JS", **result})
                            return
                        QTimer.singleShot(500, lambda: finish(0, result))

                    window.page.runJavaScript(
                        "JSON.stringify({tool: g4cApp.state.tool, "
                        "selected: g4cApp.state.selected, canvas: !!document.querySelector('canvas')})",
                        verify_tool,
                    )

                QTimer.singleShot(600, verify_selection)

            window.page.runJavaScript(
                "JSON.stringify((function () { const s = g4cApp.state; "
                "for (const layer of s.snapshot.layers) { if (layer.semantic || layer.kind !== 'point') continue; "
                "for (const f of layer.geojson.features) { "
                "if (!f.properties._g4c_editable) continue; "
                "const g = f.geometry; const c = g.type === 'Point' ? g.coordinates : "
                "g.type === 'LineString' ? g.coordinates[0] : g.coordinates[0][0]; "
                "const p = s.map.project(c); return {x: p.x, y: p.y, layer: layer.key, id: f.properties.G4C_ID}; "
                "} } return null; })())",
                target_ready,
            )

        def check() -> None:
            if window.render_error:
                finish(2, {"ready": False, "error": window.render_error})
                return
            if (time.monotonic() - started) * 1000 > args.smoke_timeout_ms:
                finish(2, {
                    "ready": False, "error": "WebEngine smoke timeout",
                    "web_ready": window.web_ready,
                    "last_inspection": last_inspection["value"],
                })
                return
            if busy["value"]:
                return
            busy["value"] = True

            def inspected(result) -> None:
                busy["value"] = False
                if isinstance(result, str):
                    try:
                        result = json.loads(result)
                    except json.JSONDecodeError:
                        pass
                last_inspection["value"] = result
                if isinstance(result, dict) and result.get("ready"):
                    result["project"] = str(Path(args.project).resolve())
                    drive(result)

            window.page.runJavaScript(
                "JSON.stringify({ready: window.g4cApp ? g4cApp.getReady() : false, "
                "layers: window.g4cApp && g4cApp.state.snapshot ? "
                "g4cApp.state.snapshot.layers.length : 0, "
                "revision: window.g4cApp && g4cApp.state.snapshot && "
                "g4cApp.state.snapshot.project ? g4cApp.state.snapshot.project.revision : null, "
                "nativeMode: window.g4cApp && g4cApp.state.snapshot ? "
                "g4cApp.state.snapshot.nativeStyle.mode : null, "
                "images: window.g4cApp && g4cApp.state.snapshot ? "
                "Object.keys(g4cApp.state.snapshot.images || {}).length : 0, "
                "styleRevision: window.g4cApp && g4cApp.state.snapshot ? "
                "g4cApp.state.snapshot.styleRevision : null, "
                "canvas: !!document.querySelector('canvas')})",
                inspected,
            )

        watchdog.timeout.connect(lambda: finish(2, {"ready": False, "error": "GUI interaction timeout"}))
        timer.timeout.connect(check)
        timer.start()
        print("smoke: entering Qt event loop", flush=True)
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
