"""Isolated prepare -> convert entry point used by the desktop QProcess."""
from __future__ import annotations

import argparse
import os
import traceback
from pathlib import Path

from .project import (
    PROJECT_DIR, atomic_write_json, open_project, utc_now,
)


def run(project_root: str | Path, expected_revision: int, *, validate_only=False) -> int:
    started = utc_now()
    receipt_path = Path(project_root).resolve() / PROJECT_DIR / "last-run.json"
    receipt = {
        "status": "running",
        "started_at": started,
        "expected_revision": int(expected_revision),
        "prepare_returncode": None,
        "convert_returncode": None,
    }
    atomic_write_json(receipt_path, receipt)
    try:
        project = open_project(project_root)
        for name in list(os.environ):
            if name.upper().startswith("G4C_ROOT_"):
                os.environ.pop(name, None)
        root_override = f"G4C_ROOT_{project.sheet_key.upper()}"
        os.environ[root_override] = str(project.root)
        project.register()
        from geosciml4china.sheets import get_sheet
        resolved_root = get_sheet(project.sheet_key).root.resolve()
        if resolved_root != project.root:
            raise ValueError(
                f"桌面工程根解析不一致：{resolved_root} != {project.root}；拒绝写入"
            )
        if project.revision != int(expected_revision):
            raise ValueError(
                f"工程 revision 已从 {expected_revision} 变为 {project.revision}，拒绝运行旧任务"
            )
        from geosciml4china.semantics.profile import PROFILES
        if project.sheet_key not in PROFILES:
            raise ValueError(
                f"图幅 {project.sheet_key} 没有已注册语义剖面；"
                "请先完成图幅接入，不能用格式转换冒充地质语义转换"
            )
        project.validate_working_hashes()
        if validate_only:
            receipt["status"] = "validated"
            receipt["finished_at"] = utc_now()
            atomic_write_json(receipt_path, receipt)
            return 0

        from geosciml4china.pipeline import convert, prepare
        print(f"[desktop] prepare revision={expected_revision}", flush=True)
        prepare_rc = int(prepare(project.sheet_key))
        receipt["prepare_returncode"] = prepare_rc
        convert_rc = None
        if prepare_rc == 0:
            print(f"[desktop] convert revision={expected_revision}", flush=True)
            convert_rc = int(convert(project.sheet_key))
            receipt["convert_returncode"] = convert_rc
        rc = prepare_rc if prepare_rc != 0 else int(convert_rc or 0)

        # Re-open and validate after the pipeline.  Native hashes and revision
        # must still identify the exact snapshot that was built.
        latest = open_project(project_root)
        if latest.revision != int(expected_revision):
            raise ValueError("管线运行期间工程 revision 改变，结果不得发布")
        latest.validate_working_hashes()
        metadata = latest.metadata
        metadata["products_status"] = "current" if rc == 0 else "failed"
        metadata["last_pipeline_returncode"] = rc
        if rc == 0:
            metadata["built_revision"] = int(expected_revision)
        latest.write_metadata(metadata)
        out = latest.root / "output" / "geosciml"
        receipt.update({
            "status": "current" if rc == 0 else "failed",
            "finished_at": utc_now(),
            "gml": str(latest.sheet().gml_out),
            "report": str(out / "reconciliation_report.md"),
            "lite_files": [path.name for path in (out / "lite").glob("*.geojson")],
        })
        atomic_write_json(receipt_path, receipt)
        return rc
    except Exception as exc:
        print(f"[desktop] 转换任务失败：{exc}", flush=True)
        traceback.print_exc()
        receipt.update({
            "status": "failed", "finished_at": utc_now(), "error": str(exc),
        })
        atomic_write_json(receipt_path, receipt)
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m geosciml4china.desktop.runner")
    parser.add_argument("--project", required=True)
    parser.add_argument("--revision", required=True, type=int)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    return run(args.project, args.revision, validate_only=args.validate_only)


if __name__ == "__main__":
    raise SystemExit(main())
