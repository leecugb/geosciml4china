#!/usr/bin/env python
"""Build and inspect an allowlisted local archival release candidate."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = (
    "pyproject.toml", "README.md", "LICENSE", "NOTICE", "CITATION.cff",
    "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "MANIFEST.in",
)
REQUIRED_MEMBERS = (
    "geosciml4china/calibrate/tbt.py",
    "geosciml4china/calibrate/tfp.py",
    "geosciml4china/calibrate/codebook.py",
    "geosciml4china/calibrate/decisions.py",
    "geosciml4china/temporal.py",
    "geosciml4china/convert/verify.py",
    "geosciml4china/convert/lite/views.py",
    "geosciml4china/data/t_fingerprint.json",
    "geosciml4china/testing/synthetic_sheet.py",
    "docs/codebook_inheritance.md",
    "docs/geologic_unit_age_resolution.md",
    "docs/pipeline_logic_model.md",
    "examples/public_smoke.py",
    "docs/public_quickstart.md",
    "tools/replay_public.py",
)
FORBIDDEN = (
    "__pycache__", ".pytest_cache", "node_modules", "/build/",
    "conversation_transcript", "CLAUDE.md", "/native/", "/adjudications/",
)
PRIVATE_PATTERN = re.compile(
    r"JWD_session_20261124_self_support|D:[\\/]+JWD|D:[\\/]+geosciml4china|"
    r"[DE]:[\\/]+新疆115|C:[\\/]+Users[\\/]+Administrator|"
    r"C:[\\/]+Users[\\/]+ADMINI~1|E:[\\/]+JWD", re.IGNORECASE
)
TEXT_ARCHIVE_SUFFIXES = (
    ".py", ".md", ".json", ".toml", ".txt", ".csv", ".cjs",
    ".yml", ".yaml", ".cff", ".bib", ".in", ".svg",
)
PUBLICATION_PATTERN = re.compile(
    r"manuscript|Earth Science Informatics|ESI manuscript|Nature-reviewer|"
    r"Cross-review synthesis|REVIEW_RESOLUTION|online_resource_1|"
    r"review_packet|reviewer[123]|supplementary_material", re.IGNORECASE
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def selected_files(source: Path) -> list[Path]:
    files = [source / name for name in ROOT_FILES]
    package = source / "src" / "geosciml4china"
    files.extend(path for path in package.rglob("*") if path.is_file())
    for directory, suffixes in (
        ("tests", {".py", ".json", ".csv", ".cjs"}),
        ("examples", {".py", ".md", ".json"}),
        ("tools", {".py"}),
    ):
        files.extend(path for path in (source / directory).rglob("*")
                     if path.is_file() and path.suffix.lower() in suffixes)
    files.extend(path for path in (source / "docs").glob("*.md") if path.is_file())
    for name in ("frontend/package.json", "frontend/package-lock.json",
                 ".github/workflows/public-ci.yml"):
        path = source / name
        if path.is_file():
            files.append(path)
    allowed = []
    for path in sorted(set(files)):
        if path.is_symlink():
            raise ValueError(f"release source symlink is not allowed: {path}")
        relative = path.relative_to(source)
        text = relative.as_posix()
        if (path.suffix.lower() in (".wt", ".wl", ".wp", ".pyc")
                or any(part in ("__pycache__", ".pytest_cache", "node_modules")
                       for part in relative.parts)
                or text == "CLAUDE.md" or path.name == "_patterns_review.svg"):
            continue
        if (relative.as_posix() not in ROOT_FILES and path.suffix == ""
                and "desktop/web" not in text and "data/" not in text):
            continue
        allowed.append(path)
    for name in ROOT_FILES:
        if not (source / name).is_file():
            raise FileNotFoundError(source / name)
    return allowed


def stage_source(source: Path, staging: Path) -> dict[str, str]:
    files = selected_files(source)
    hashes = {}
    for path in files:
        relative = path.relative_to(source)
        target = staging / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        hashes[relative.as_posix()] = sha256(path)
    return hashes


def archive_members(path: Path) -> list[str]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            return archive.namelist()
    with tarfile.open(path, "r:gz") as archive:
        return archive.getnames()


def inspect_archive(path: Path) -> dict:
    members = archive_members(path)
    normalized = ["/" + member for member in members]
    missing = [required for required in REQUIRED_MEMBERS
               if not any(member.endswith(required) for member in members)]
    if path.suffix != ".whl":
        for required in ("README.md", "THIRD_PARTY_NOTICES.md",
                         "examples/public_smoke.py", "docs/public_quickstart.md"):
            if not any(member.endswith(required) for member in members):
                missing.append(required)
        if not any(member.endswith("/LICENSE") for member in members):
            missing.append("LICENSE")
    else:
        if not any(".dist-info/licenses/LICENSE" in member for member in members):
            missing.append("dist-info/licenses/LICENSE")
    forbidden = [member for member in normalized
                 if any(token in member for token in FORBIDDEN)
                 or member.lower().endswith((".wt", ".wl", ".wp"))]
    private = []
    publication = set()
    opener = zipfile.ZipFile if path.suffix == ".whl" else tarfile.open
    if path.suffix == ".whl":
        with opener(path) as archive:
            for info in archive.infolist():
                if info.filename.endswith("tools/prepare_release.py"):
                    continue  # scanner's own pattern definitions
                if info.filename.endswith("tests/test_release_archive_scan.py"):
                    continue  # scanner self-test fixtures, not native data
                if info.filename.endswith("tests/test_package_boundary.py"):
                    continue  # package-boundary self-test fixtures, not native data
                if PUBLICATION_PATTERN.search(info.filename):
                    publication.add(info.filename)
                if info.file_size <= 2_000_000 and info.filename.endswith(TEXT_ARCHIVE_SUFFIXES):
                    text = archive.read(info).decode("utf-8", "ignore")
                    if PRIVATE_PATTERN.search(text):
                        private.append(info.filename)
                    if PUBLICATION_PATTERN.search(text):
                        publication.add(info.filename)
    else:
        with opener(path, "r:gz") as archive:
            for info in archive.getmembers():
                if info.name.endswith("tools/prepare_release.py"):
                    continue  # scanner's own pattern definitions
                if info.name.endswith("tests/test_release_archive_scan.py"):
                    continue  # scanner self-test fixtures, not native data
                if info.name.endswith("tests/test_package_boundary.py"):
                    continue  # package-boundary self-test fixtures, not native data
                if PUBLICATION_PATTERN.search(info.name):
                    publication.add(info.name)
                if info.isfile() and info.size <= 2_000_000 and info.name.endswith(TEXT_ARCHIVE_SUFFIXES):
                    stream = archive.extractfile(info)
                    text = stream.read().decode("utf-8", "ignore") if stream else ""
                    if PRIVATE_PATTERN.search(text):
                        private.append(info.name)
                    if PUBLICATION_PATTERN.search(text):
                        publication.add(info.name)
    return {
        "path": str(path), "sha256": sha256(path), "members": len(members),
        "missing_required": missing, "forbidden_members": forbidden,
        "private_path_members": private,
        "publication_members": sorted(publication),
        "pass": not missing and not forbidden and not private and not publication,
    }


def run_tests(staging: Path, output: Path, source: Path) -> dict:
    junit = output / "public-pytest.xml"
    log = output / "public-pytest.txt"
    env = os.environ.copy()
    vendor = source.parent / "vendor" / "mapgis2shp" / "src"
    env["PYTHONPATH"] = str(staging / "src") + (
        os.pathsep + str(vendor) if vendor.is_dir() else "")
    env["PYTHONIOENCODING"] = "utf-8"
    command = [
        sys.executable, "-m", "pytest", "-q", "--ignore=tests/test_td_project_audit.py",
        f"--junitxml={junit}",
    ]
    with log.open("w", encoding="utf-8") as stream:
        result = subprocess.run(command, cwd=staging, env=env, stdout=stream,
                                stderr=subprocess.STDOUT, timeout=600)
    skipped = None
    if junit.is_file():
        import xml.etree.ElementTree as ET
        root = ET.parse(junit).getroot()
        skipped = sum(int(suite.attrib.get("skipped", 0)) for suite in root.iter("testsuite"))
    return {
        "command": command, "returncode": result.returncode,
        "skipped": skipped, "junit": str(junit), "log": str(log),
        "pass": result.returncode == 0 and skipped == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args()
    source = args.source.resolve()
    version_text = (source / "src/geosciml4china/_version.py").read_text(encoding="utf-8")
    version_match = re.search(r"__version__\s*=\s*[\"']([^\"']+)[\"']", version_text)
    if not version_match:
        raise ValueError("cannot determine source version from _version.py")
    release_version = version_match.group(1)
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"release output must be empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    staging = output / "staging"
    source_hashes = stage_source(source, staging)
    source_epoch = str(int(max(path.stat().st_mtime for path in selected_files(source))))
    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = source_epoch
    dist = output / "dist"
    command = [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(dist), str(staging)]
    with (output / "build.txt").open("w", encoding="utf-8") as stream:
        result = subprocess.run(command, env=env, stdout=stream,
                                stderr=subprocess.STDOUT, timeout=600)
    if result.returncode:
        print((output / "build.txt").read_text(encoding="utf-8"))
        return result.returncode
    archives = sorted(dist.iterdir())
    inspections = [inspect_archive(path) for path in archives]
    tests = {"pass": True, "skipped_by_option": True} if args.skip_tests else run_tests(
        staging, output, source)
    blockers = []
    notices = (source / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    if "review-required" in notices:
        blockers.append(
            "Third-party resources marked review-required need exact redistribution terms"
        )
    artifact_pass = bool(archives) and all(item["pass"] for item in inspections) and tests["pass"]
    distributions = sorted(
        (dist.metadata["Name"], dist.version)
        for dist in metadata.distributions() if dist.metadata.get("Name")
    )
    report = {
        "schema": "geosciml4china/release-acceptance/v1",
        "version": release_version,
        "artifact_verification": {"pass": artifact_pass},
        "public_distribution_clearance": {"pass": not blockers, "blockers": blockers},
        "status": "archival_candidate" if artifact_pass and not blockers else (
            "internal_candidate_public_distribution_blocked" if artifact_pass else "verification_failed"
        ),
        "build": {"command": command, "SOURCE_DATE_EPOCH": source_epoch,
                  "returncode": result.returncode},
        "environment": {
            "python": sys.version, "implementation": platform.python_implementation(),
            "platform": platform.platform(), "distributions": distributions,
        },
        "source_file_count": len(source_hashes),
        "source_allowlist_sha256": hashlib.sha256(json.dumps(
            source_hashes, sort_keys=True).encode("utf-8")).hexdigest(),
        "archives": inspections,
        "tests": tests,
        "external_publication": "not_attempted",
    }
    (output / "release_acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    sums = [f"{item['sha256']}  {Path(item['path']).name}" for item in inspections]
    (output / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="ascii")
    (output / "source_members.json").write_text(
        json.dumps(source_hashes, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "artifact_pass": artifact_pass, "public_clearance": not blockers,
        "status": report["status"], "output": str(output),
    }, indent=2))
    return 0 if artifact_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
