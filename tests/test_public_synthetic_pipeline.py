"""Self-contained public native fixture and two-root full-pipeline replay."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

from pymapgis import Reader
from geosciml4china.testing.synthetic_sheet import (
    LAYER_NAMES, generate_synthetic_sheet, native_hashes,
)


def test_public_writer_reader_roundtrip_all_11_layers(tmp_path):
    before = generate_synthetic_sheet(tmp_path)
    assert set(before) == set(LAYER_NAMES)
    for name in LAYER_NAMES:
        with Reader(str(tmp_path / name), read_graphic_params=True) as reader:
            assert len(reader.geodataframe) == 1
    assert native_hashes(tmp_path) == before


def test_public_two_root_pipeline_replay(tmp_path):
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / "replay"
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    subprocess.run([
        sys.executable, str(root / "tools" / "replay_public.py"),
        "--output", str(output),
    ], check=True, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    report = json.loads((output / "public_replay.json").read_text(encoding="utf-8"))
    assert report["pass"], report["checks"]
    assert all(report["checks"].values())
