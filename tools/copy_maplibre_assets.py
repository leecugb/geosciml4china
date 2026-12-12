"""Copy reviewed MapLibre dist assets without executing dependency scripts."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

EXPECTED_VERSION = "6.20.0"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path, help="untrusted npm maplibre-gl package")
    parser.add_argument("destination", type=Path, help="application web/vendor directory")
    args = parser.parse_args()
    package = args.package.resolve()
    destination = args.destination.resolve()
    metadata = json.loads((package / "package.json").read_text(encoding="utf-8"))
    if metadata.get("name") != "maplibre-gl" or metadata.get("version") != EXPECTED_VERSION:
        raise SystemExit(f"unexpected MapLibre package identity: {metadata.get('name')} {metadata.get('version')}")
    license_path = next(
        (path for path in (package / "LICENSE", package / "LICENSE.txt", package / "LICENSE.md") if path.is_file()),
        None,
    )
    if license_path is None:
        raise SystemExit("MapLibre license file is missing")
    destination.mkdir(parents=True, exist_ok=True)
    manifest = {"name": "maplibre-gl", "version": EXPECTED_VERSION, "files": {}}
    assets = (
        package / "dist" / "maplibre-gl.mjs",
        package / "dist" / "maplibre-gl-worker.mjs",
        package / "dist" / "maplibre-gl-shared.mjs",
        package / "dist" / "maplibre-gl.css",
        license_path,
    )
    for source in assets:
        if not source.is_file() or not source.resolve().is_relative_to(package):
            raise SystemExit(f"missing or unsafe asset: {source}")
        target_name = "maplibre-gl.LICENSE" if source == license_path else source.name
        target = destination / target_name
        shutil.copy2(source, target)
        manifest["files"][target_name] = sha256(target)
    (destination / "assets.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
