"""图幅预检：11项基础文件＋可选语义扩展层的完整性检查。

- 完整性=存在 + 可读（pymapgis Reader 实际打开读要素数）；
- CORE 缺失 → 失败中止（fail-stop）；CONDITIONAL 缺失 → 声明登记继续；
- 图幅身份闸：断裂层 PKIGJ 可含新图幅号、等价旧编号或注册图名别名；
  识别为其他图幅时中止；未填写或仅为无图幅标识的说明文字时登记不失败；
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


def _legacy_sheet_code(sheet_code: str) -> str:
    """New C(row)(column) code -> legacy 1:250000 sheet number.

    A 1:1M sheet has four rows and four columns at 1:250000, so C002003 is
    legacy 07 and C003003 is legacy 11.  Invalid/non-C codes have no alias.
    """
    match = re.fullmatch(r"([A-Z])(\d{2})C(\d{3})(\d{3})",
                         str(sheet_code or "").upper())
    if not match:
        return ""
    row, column = int(match.group(3)), int(match.group(4))
    if not (1 <= row <= 4 and 1 <= column <= 4):
        return ""
    return f"{match.group(1)}-{match.group(2)}-{(row - 1) * 4 + column:02d}"


def _sheet_title_aliases(sheet_title: str, sheet_code: str) -> set[str]:
    """Extract geographic aliases from a registered title, never from PKIGJ."""
    text = _norm_map_title(sheet_title).upper()
    text = re.sub(re.escape(str(sheet_code or "").upper()), "", text)
    text = re.sub(r"\([^)]*\)|（[^）]*）", "", text).split("——", 1)[0]
    if "新疆" in text:
        text = text.split("新疆", 1)[1]
    # Keep the geographic part before generic map/report wording.
    text = re.split(r"幅|1:|地质|建造|区域|报告", text, maxsplit=1)[0]
    alias = "".join(re.findall(r"[一-鿿]", text))
    aliases = {alias} if len(alias) >= 2 else set()
    if alias.endswith(("县", "市")) and len(alias) > 2:
        aliases.add(alias[:-1])
    return aliases


def pkigj_identity_verdict(pkigj_values, sheet_code: str,
                           sheet_title: str = "") -> tuple[bool | None, str]:
    """图幅身份闸判定（None=无法判定/登记；True/False=一致/不符）。

    Accept equivalent native identities: the new sheet code, its deterministic
    legacy number, or a geographic alias from the registered title.  A different
    identifiable map remains a hard cross-sheet failure.  Prose with no map
    identity is explicitly undecidable rather than false evidence of copying.
    """
    vals = {_norm_map_title(v).upper() for v in (pkigj_values or [])
            if str(v or "").strip()}
    code = str(sheet_code or "").strip().upper()
    if not vals or not code:
        return None, "PKIGJ 未填写——图幅身份闸无法判定（登记，不失败）"
    code_aliases = {code, _legacy_sheet_code(code)}
    code_aliases.discard("")
    title_aliases = _sheet_title_aliases(sheet_title, code)

    def matches(value: str) -> bool:
        if any(alias in value for alias in code_aliases):
            return True
        # A geographic name inside another-scale bibliography is not evidence
        # for the current sheet (e.g. 1:20万拜城帽 ≠ 1:25万拜城县).
        if any(marker in value for marker in ("；", "说明书", "专报")):
            return False
        has_scale = bool(re.search(r"1:\d+(?:万|\d{3,})", value))
        current_scale = bool(re.search(r"1:(?:25万|250000)", value))
        if has_scale and not current_scale:
            return False
        return any(alias in value for alias in title_aliases)

    bad = sorted(v for v in vals if not matches(v))
    if not bad:
        return True, f"图名一致（{len(vals)} 种取值匹配 {code}/旧编号/图名别名）"
    identifiable = any(
        re.search(r"[A-Z]\d{2}C\d{6}", value)
        or re.search(r"[A-Z]-\d{2}-\d{2}", value)
        or ("幅" in value
            and re.search(r"1:(?:25万|250000)", value)
            and not any(marker in value for marker in ("；", "说明书", "专报", "报告")))
        for value in bad)
    if identifiable:
        return False, (f"图幅身份不符：图名 “{bad[0][:48]}”与注册 {code} "
                       f"及其旧编号/图名别名均不一致——疑似跨幅数据拷贝")
    if len(bad) != len(vals):
        return True, (f"图幅身份已匹配 {code}/旧编号/图名别名；其余 {len(bad)} 种"
                      "取值为无图幅标识的历史来源说明（登记）")
    return None, "PKIGJ 不含可核验图幅号、旧编号或图名——身份无法判定（登记，不失败）"


def check_scope_files(sheet_key: str, *, read: bool = True) -> tuple[bool, list[FileCheck]]:
    """基础契约与可选扩展层完整性检查；read=True 时实际打开读要素数。"""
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
    ident_ok, ident_note = pkigj_identity_verdict(
        pkigj_values, sh.code, sh.title)
    rows.append(FileCheck("<图幅身份>", "PKIGJ 图名 × 注册图幅号",
                          "CORE" if ident_ok is False else "CONDITIONAL",
                          bool(ident_ok is not False), None, ident_note))
    ok = all(r.present for r in rows if r.tier == "CORE")
    return ok, rows


def format_report(sheet_key: str, rows: list[FileCheck]) -> str:
    sh = get_sheet(sheet_key)
    files = [r for r in rows if not r.fname.startswith("<")]
    ident = [r for r in rows if r.fname.startswith("<")]
    lines = [f"图幅预检（11项基础契约＋可选扩展层，共{len(files)}项）："
             f"{sh.title}（{sh.root}）", ""]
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
