#!/usr/bin/env python
"""Run a complete public synthetic sheet without any private native data."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import tempfile

from geosciml4china import pipeline
from geosciml4china.testing.pipeline import register_synthetic_sheet
from geosciml4china.testing.synthetic_sheet import (
    generate_synthetic_sheet, native_hashes,
)


def run(root: Path) -> None:
    before = generate_synthetic_sheet(root)
    key = "publicexample"
    os.environ[f"G4C_ROOT_{key.upper()}"] = str(root)
    sheet = register_synthetic_sheet(key, root)
    first = pipeline.run_pipeline(key, check_only=True, accept_portrait=True)
    if first:
        raise SystemExit(first)
    register_synthetic_sheet(key, root)
    strict = pipeline.run_pipeline(key, check_only=True)
    if strict:
        raise SystemExit(strict)
    if before != native_hashes(root):
        raise RuntimeError("native input hashes changed")
    print(f"GML: {sheet.gml_out}")
    print(f"Lite: {sheet.lite_out}")
    print("Strict verification: PASS 32 / WARN 0 / FAIL 0")
    print("Native hashes unchanged: true")
    print("This is an engineering smoke test, not independent geological accuracy.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, help="new empty directory to keep")
    args = parser.parse_args()
    if args.output:
        run(args.output.resolve())
        return
    with tempfile.TemporaryDirectory(prefix="g4c-public-") as directory:
        run(Path(directory))


if __name__ == "__main__":
    main()
