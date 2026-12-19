"""Direct build/verify entry points share the explicit DecisionStore gate."""
from __future__ import annotations

import sys

import pytest

from geosciml4china.convert import build, decisions, pending, verify


def test_build_missing_store_fails_before_pending_output(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["g4c-build","--sheet", "kurgan",
                                      "--only", "pending"])
    monkeypatch.setattr(build.config, "init_sheet", lambda key: None)
    monkeypatch.setattr(build, "_stale_inputs", lambda: [])
    monkeypatch.setattr(decisions, "require_store", lambda *args, **kwargs: None)
    monkeypatch.setattr(pending, "write", lambda path: pytest.fail("pending must not run"))
    # A real missing store raises; simulate that contract at the public boundary.
    def missing(*args, **kwargs):
        raise FileNotFoundError("DecisionStore missing")
    monkeypatch.setattr(decisions, "require_store", missing)
    assert build.main() == 2
    assert "DecisionStore" in capsys.readouterr().out


def test_build_legacy_missing_store_requires_explicit_flag(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "g4c-build", "--sheet", "kurgan", "--only", "pending",
        "--allow-legacy-missing-decision-store"])
    monkeypatch.setattr(build.config, "init_sheet", lambda key: None)
    monkeypatch.setattr(build, "_stale_inputs", lambda: [])
    seen = {}
    monkeypatch.setattr(decisions, "require_store",
                        lambda *args, **kwargs: seen.update(kwargs) or None)
    monkeypatch.setattr(pending, "write", lambda path: None)
    assert build.main() == 0
    assert seen["allow_legacy_missing"] is True
    assert "显式旧项目兼容" in capsys.readouterr().out


def test_verify_missing_store_fails_before_validation(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["g4c-verify","--sheet", "kurgan"])
    monkeypatch.setattr(verify.config, "init_sheet", lambda key: None)
    def missing(*args, **kwargs):
        raise FileNotFoundError("DecisionStore missing")
    monkeypatch.setattr(decisions, "require_store", missing)
    monkeypatch.setattr(verify.validate, "validate",
                        lambda path: pytest.fail("XSD validation must not run"))
    assert verify.main() == 2


def test_verify_forwards_explicit_legacy_flag(monkeypatch):
    monkeypatch.setattr(sys, "argv", [
        "g4c-verify", "--sheet", "kurgan",
        "--allow-legacy-missing-decision-store"])
    monkeypatch.setattr(verify.config, "init_sheet", lambda key: None)
    seen = {}
    monkeypatch.setattr(decisions, "require_store",
                        lambda *args, **kwargs: seen.update(kwargs) or None)
    monkeypatch.setattr(verify.validate, "validate",
                        lambda path: (_ for _ in ()).throw(RuntimeError("stop after gate")))
    with pytest.raises(RuntimeError, match="stop after gate"):
        verify.main()
    assert seen["allow_legacy_missing"] is True
