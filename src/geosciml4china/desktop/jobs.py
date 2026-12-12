"""Qt process adapter for the isolated desktop pipeline runner."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from .project import PROJECT_DIR


class PipelineJob(QObject):
    output = Signal(str)
    finished = Signal(dict)
    failed = Signal(str)

    def __init__(self, project_root: str | Path, revision: int, parent=None):
        super().__init__(parent)
        self.project_root = Path(project_root).resolve()
        self.revision = int(revision)
        self.process: QProcess | None = None
        self._reported = False

    @property
    def is_running(self) -> bool:
        return self.process is not None and self.process.state() != QProcess.NotRunning

    def start(self) -> None:
        if self.is_running:
            raise RuntimeError("转换任务已经运行")
        process = QProcess(self)
        self.process = process
        process.setProgram(sys.executable)
        process.setArguments([
            "-m", "geosciml4china.desktop.runner",
            "--project", str(self.project_root),
            "--revision", str(self.revision),
        ])
        process.setWorkingDirectory(str(self.project_root))
        environment = QProcessEnvironment.systemEnvironment()
        for name in os.environ:
            if name.upper().startswith("G4C_ROOT_"):
                environment.remove(name)
        environment.insert("PYTHONIOENCODING", "utf-8")
        environment.insert("PYTHONUNBUFFERED", "1")
        process.setProcessEnvironment(environment)
        process.setProcessChannelMode(QProcess.SeparateChannels)
        process.readyReadStandardOutput.connect(self._read_stdout)
        process.readyReadStandardError.connect(self._read_stderr)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._error)
        process.start()

    def _read_stdout(self) -> None:
        if self.process is not None:
            self.output.emit(bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace"))

    def _read_stderr(self) -> None:
        if self.process is not None:
            self.output.emit(bytes(self.process.readAllStandardError()).decode("utf-8", "replace"))

    def _finished(self, exit_code: int, exit_status) -> None:
        self._read_stdout()
        self._read_stderr()
        path = self.project_root / PROJECT_DIR / "last-run.json"
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            receipt = {"status": "failed", "error": "子进程未生成任务回执"}
        receipt["exit_code"] = int(exit_code)
        receipt["exit_status"] = str(exit_status)
        self._reported = True
        self.finished.emit(receipt)

    def _error(self, error) -> None:
        message = self.process.errorString() if self.process is not None else str(error)
        self.failed.emit(f"转换子进程错误：{message}")
        if error == QProcess.FailedToStart and not self._reported:
            self._reported = True
            self.finished.emit({
                "status": "failed", "exit_code": -1,
                "error": f"转换子进程无法启动：{message}",
            })

    def cancel(self) -> None:
        if not self.is_running:
            return
        self.process.terminate()
        QTimer.singleShot(3000, self._kill_if_running)

    def _kill_if_running(self) -> None:
        if self.is_running:
            self.process.kill()
