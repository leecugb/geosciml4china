"""Deterministic sheet TOML loading and root-precedence contracts."""
from __future__ import annotations

import pytest

from geosciml4china import sheets


def test_toml_new_sheet_relative_root_uses_config_directory(monkeypatch, tmp_path):
    cfg = tmp_path / "config" / "geosciml4china.toml"
    cfg.parent.mkdir()
    cfg.write_text(
        '[sheets.releasecfg]\nroot="data/root"\ncode="PUBLIC-TEST"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(sheets, "_USER_CONFIG_CANDIDATES", (cfg,))
    sheet = sheets.get_sheet("releasecfg")
    assert sheet.root == (cfg.parent / "data/root").resolve()
    assert sheet.code == "PUBLIC-TEST"


def test_project_toml_overrides_home_and_env_overrides_toml(monkeypatch, tmp_path):
    home = tmp_path / "home.toml"
    project = tmp_path / "project.toml"
    for path, root in ((home, "home-root"), (project, "project-root")):
        path.write_text(
            f'[sheets.kurgan]\nroot="{root}"\n', encoding="utf-8"
        )
    monkeypatch.setattr(sheets, "_USER_CONFIG_CANDIDATES", (home, project))
    assert sheets.get_sheet("kurgan").root == (tmp_path / "project-root").resolve()
    override = tmp_path / "env-root"
    monkeypatch.setenv("G4C_ROOT_KURGAN", str(override))
    assert sheets.get_sheet("kurgan").root == override


def test_malformed_toml_fails_with_config_path(monkeypatch, tmp_path):
    cfg = tmp_path / "broken.toml"
    cfg.write_text("[sheets.kurgan\nroot=1", encoding="utf-8")
    monkeypatch.setattr(sheets, "_USER_CONFIG_CANDIDATES", (cfg,))
    with pytest.raises(ValueError, match="broken.toml"):
        sheets.get_sheet("kurgan")


def test_missing_python310_toml_parser_is_actionable(monkeypatch, tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[sheets.kurgan]\nroot="root"\n', encoding="utf-8")
    monkeypatch.setattr(sheets, "_USER_CONFIG_CANDIDATES", (cfg,))
    monkeypatch.setattr(sheets, "tomllib", None)
    with pytest.raises(RuntimeError, match="tomli"):
        sheets.get_sheet("kurgan")


def test_malformed_new_sheet_entry_fails_instead_of_disappearing(monkeypatch, tmp_path):
    cfg = tmp_path / "missing-code.toml"
    cfg.write_text('[sheets.invalidnew]\nroot="root"\n', encoding="utf-8")
    monkeypatch.setattr(sheets, "_USER_CONFIG_CANDIDATES", (cfg,))
    with pytest.raises(ValueError, match="code"):
        sheets.get_sheet("invalidnew")
