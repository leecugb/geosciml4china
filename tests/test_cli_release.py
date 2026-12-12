"""Public CLI, package-data and optional-desktop release contracts."""
from __future__ import annotations

import pytest
import subprocess
import sys
from pathlib import Path

from geosciml4china import cli
from geosciml4china._version import __version__


def test_root_version_and_strict_simple_commands(capsys):
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == __version__
    assert cli.main(["--version", "extra"]) == 2
    assert cli.main(["sheets", "--unknown"]) == 2
    assert cli.main(["data", "--unknown"]) == 2
    assert cli.main(["data", "--help"]) == 0
    assert "usage: g4c data" in capsys.readouterr().out


def test_data_command_validates_all_required_assets(monkeypatch, tmp_path):
    from geosciml4china import data
    assert cli.main(["data"]) == 0
    monkeypatch.setattr(data, "T_FINGERPRINT", tmp_path / "missing.json")
    assert cli.main(["data"]) == 1


def test_desktop_help_does_not_import_pyside(monkeypatch):
    from geosciml4china.desktop import app
    monkeypatch.setattr(app, "_configure_qt_runtime", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("Qt must not be configured for --help")
    ))
    with pytest.raises(SystemExit) as caught:
        app.main(["--help"])
    assert caught.value.code == 0


def test_semantic_materialize_import_does_not_force_agg():
    src = Path(__file__).resolve().parents[1] / "src"
    code = (
        "import sys; "
        f"sys.path.insert(0, {str(src)!r}); "
        "import matplotlib; matplotlib.use('svg'); "
        "import geosciml4china.semantics.materialize; "
        "assert matplotlib.get_backend().lower() == 'svg'"
    )
    subprocess.run([sys.executable, "-c", code], check=True,
                   capture_output=True, text=True)
