"""L1 标定编排器（2026-09-23 架构重构）。

单命令替代两幅预检链：`calibrate_semantics(sheet_dir)`
1. 按 sheet_profile 的 l1_stages 跑子进程（JWD_SOURCE=geojson，回显过滤，
   失败即中止——与现行 preflight 同则）；
2. materialize_sheet 同步生成语义 GeoJSON（L1）；
3. verify_stages 核验；
4. l1_manifest.json 登记版本与阶段记录。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from geosciml4china.semantics.materialize import SEMANTICS_VERSION, materialize_sheet
from geosciml4china.semantics.profile import read_profile

_KEY = ("归组", "审计", "verdict", "标定", "判别", "剔除", "违规", "悬引",
        "越界", "异常", "Error", "错误", "输出", "===", "✓", "✗")


def _run_stage(script_line: str, sheet_dir: Path, env) -> dict:
    t0 = time.time()
    parts = script_line.split()
    p = subprocess.run([sys.executable, "-X", "utf8", *parts],
                       cwd=sheet_dir, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    for ln in out.splitlines():
        if any(k in ln for k in _KEY):
            print(f"    {ln}")
    return {"script": script_line, "exit": p.returncode,
            "duration_s": round(time.time() - t0, 1)}


def calibrate_semantics(sheet_dir: str | Path,
                        skip_stages: bool = False,
                        skip_verify: bool = False) -> bool:
    sheet_dir = Path(sheet_dir)
    prof = read_profile(sheet_dir)
    env = dict(os.environ, JWD_SOURCE="geojson")
    recs = []

    if not skip_stages:
        print(f"=== L1 标定阶段（{prof['sheet']}）===")
        for st in prof["l1_stages"]:
            print(f"  ▶ {st}")
            r = _run_stage(st, sheet_dir, env)
            recs.append(r)
            if r["exit"] != 0:
                print(f"!! 阶段失败：{st}（exit {r['exit']}），中止")
                return False

    print("=== L1 物化（语义 GeoJSON 同步生成）===")
    manifest = materialize_sheet(sheet_dir)

    if not skip_verify:
        print("=== 核验阶段 ===")
        for st in prof["verify_stages"]:
            print(f"  ▶ {st}")
            r = _run_stage(st, sheet_dir, env)
            recs.append(r)
            if r["exit"] != 0:
                print(f"!! 核验失败：{st}（exit {r['exit']}），中止")
                return False

    mp = sheet_dir / "geojson" / "manifest" / "l1_manifest.json"
    man = json.loads(mp.read_text(encoding="utf-8"))
    man["stages"] = recs
    man["finished_at"] = datetime.now(timezone.utc).isoformat()
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=1),
                  encoding="utf-8")
    print(f"L1 完成（semantics_version {SEMANTICS_VERSION}）→ {mp}")
    return True
