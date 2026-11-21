"""图幅预检（2026-09-29 用户裁定）：处理一个 MapGIS 图幅前，先检查 11 文件完整性。

- 完整性=存在 + 可读（pymapgis Reader 实际打开读要素数）；
- CORE 缺失 → 失败中止（fail-stop）；CONDITIONAL 缺失 → 声明登记继续；
- 图幅身份闸（2026-11-18 规范审计落地）：断裂层 PKIGJ 图名字段必须包含注册
  图幅号（《建造构造图空间数据库》图件基本概要信息之图名规定）——防跨幅数据
  误拷入；PKIGJ 未填写时无法判定，登记不失败；
- 返回 (ok, rows)；`g4c check --sheet K` 为其 CLI 面。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .scope import (CONDITIONAL_FILES, CORE_FILES, FAULT_FILE,
                    OFFICIAL_LAYER_NAMES, SCOPE_FILES)
from .sheets import get_sheet


@dataclass
class FileCheck:
    fname: str
    layer_name: str
    tier: str            # "CORE" | "CONDITIONAL"
    present: bool
    n_features: int | None  # 可读时为要素数
    note: str = ""


def _norm_map_title(v: str) -> str:
    """图名归一化：去空白、统一比号/冒号（PKIGJ 图名 vs 注册图幅号比对用）。"""
    return re.sub(r"\s+", "", str(v)).replace("∶", ":").replace("：", ":")


def pkigj_identity_verdict(pkigj_values, sheet_code: str) -> tuple[bool | None, str]:
    """图幅身份闸判定（None=无法判定/登记；True/False=一致/不符）。

    规范依据：《中国陆域1∶25万分幅建造构造图空间数据库》（左群超等 2018）
    图件基本概要信息——图件中文名模式「××幅1∶25 万建造构造图」，内嵌图幅号；
    断裂层每段携带 PKIGJ 图名常量，作为图幅身份的可核验载体。
    """
    vals = {_norm_map_title(v) for v in (pkigj_values or [])
            if str(v or "").strip()}
    code = str(sheet_code or "").strip()
    if not vals or not code:
        return None, "PKIGJ 未填写——图幅身份闸无法判定（登记，不失败）"
    bad = sorted(v for v in vals if code not in v)
    if bad:
        return False, (f"图幅身份不符：注册图幅号 {code} 不在图名 "
                       f"“{bad[0][:48]}”中——疑似跨幅数据拷贝")
    return True, f"图名一致（{len(vals)} 种取值均含 {code}）"


def check_scope_files(sheet_key: str, *, read: bool = True) -> tuple[bool, list[FileCheck]]:
    """11 文件完整性检查。read=True 时实际打开文件读要素数（完整性实证）。"""
    sh = get_sheet(sheet_key)
    rows: list[FileCheck] = []
    pkigj_values: list[str] = []
    for fname in sorted(SCOPE_FILES):
        tier = "CORE" if fname in CORE_FILES else "CONDITIONAL"
        p = sh.root / fname
        if not p.exists():
            rows.append(FileCheck(fname, OFFICIAL_LAYER_NAMES[fname], tier,
                                  False, None,
                                  "缺失——" + ("中止" if tier == "CORE"
                                              else "声明登记，继续")))
            continue
        n = None
        note = ""
        if read:
            try:
                import os
                from pymapgis import Reader
                cwd = os.getcwd()
                os.chdir(sh.root)
                try:
                    with Reader(fname) as r:
                        gdf = r.geodataframe
                        n = len(gdf)
                    if fname == FAULT_FILE and "PKIGJ" in getattr(
                            gdf, "columns", []):
                        pkigj_values = [
                            str(v) for v in gdf["PKIGJ"].dropna().tolist()]
                finally:
                    os.chdir(cwd)
            except Exception as e:  # 存在但不可读=不完整
                note = f"读取失败: {type(e).__name__}"
                rows.append(FileCheck(fname, OFFICIAL_LAYER_NAMES[fname], tier,
                                      False, None, note))
                continue
        rows.append(FileCheck(fname, OFFICIAL_LAYER_NAMES[fname], tier,
                              True, n, note))
    # 图幅身份闸（2026-11-18）：PKIGJ 图名 × 注册图幅号。无法判定=登记不失败；
    # 判定不符=CORE 级失败（防跨幅数据进入管线）。
    ident_ok, ident_note = pkigj_identity_verdict(pkigj_values, sh.code)
    rows.append(FileCheck("<图幅身份>", "PKIGJ 图名 × 注册图幅号",
                          "CORE" if ident_ok is False else "CONDITIONAL",
                          bool(ident_ok is not False), None, ident_note))
    ok = all(r.present for r in rows if r.tier == "CORE")
    return ok, rows


def format_report(sheet_key: str, rows: list[FileCheck]) -> str:
    sh = get_sheet(sheet_key)
    files = [r for r in rows if not r.fname.startswith("<")]
    ident = [r for r in rows if r.fname.startswith("<")]
    lines = [f"图幅预检（11 文件完整性）：{sh.title}（{sh.root}）", ""]
    for r in files:
        mark = "OK" if r.present else ("!!" if r.tier == "CORE" else "--")
        cnt = f"{r.n_features} 要素" if r.n_features is not None else ""
        lines.append(f"  [{mark}] {r.fname:16s} {r.layer_name:14s} "
                     f"{r.tier:11s} {cnt} {r.note}")
    for r in ident:
        mark = "OK" if r.present else "!!"
        lines.append(f"  [{mark}] {r.fname:16s} {r.layer_name:22s} {r.note}")
    n_ok = sum(1 for r in files if r.present)
    lines.append("")
    lines.append(f"在位 {n_ok}/11（CORE 缺 "
                 f"{sum(1 for r in files if r.tier == 'CORE' and not r.present)}，"
                 f"CONDITIONAL 缺 "
                 f"{sum(1 for r in files if r.tier == 'CONDITIONAL' and not r.present)}）")
    return "\n".join(lines)


def main() -> int:
    import argparse
    from .sheets import list_sheets
    ap = argparse.ArgumentParser(prog="g4c check")
    ap.add_argument("--sheet", choices=[s.key for s in list_sheets()],
                    required=True)
    ap.add_argument("--no-read", action="store_true", help="只查存在性不读文件")
    args = ap.parse_args()
    ok, rows = check_scope_files(args.sheet, read=not args.no_read)
    print(format_report(args.sheet, rows))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
