"""g4c 统一命令行入口。

管线三接口（2026-10-06 用户裁定，正交可独立执行）：

    g4c probe --root D:/my-sheet --key mykey --register   # 零注入普查+注册
    g4c prepare --sheet mykey            # 接口一：完整性检验+地质语义标定
                                         #   → 生成 codebook（用户可改 JSON）
    g4c convert --sheet mykey            # 接口二：按 codebook 转换 GeoSciML
                                         #   （stylegen→build→verify）
    g4c render  --sheet mykey            # 接口三：GeoSciML 渲染+镜像核验
    g4c pipeline --sheet mykey           # 全链 = 三接口顺序编排

子命令（转发现有一切 main()，参数面零变化）：

- ``g4c probe --root P --key K [--register]``   零注入普查；--register 运行时注册
- ``g4c sheets``                                列出已注册图幅（root 解析后）
- ``g4c check --sheet K``                       图幅预检（11项基础契约＋可选扩展层）
- ``g4c data``                                  列出包数据路径与存在性
- ``g4c prepare --sheet K``                     接口一（--skip-convert/
                                                --skip-calibrate-stages）
- ``g4c convert --sheet K``                     接口二（--accept-portrait）
- ``g4c pipeline --sheet K``                    全链（--skip-convert/
                                                --skip-calibrate-stages/
                                                --skip-render/--check-only/
                                                --accept-portrait/--no-pattern/--dpi N）
- 标定域（可按域单独执行）：
    calibrate-gzbd / entities / lineaux / ductile-tbt / auxchain / calibrate-gzeeb /
    calibrate-fault-contact-activity / calibrate-attitudes /
    calibrate-fossils / calibrate-folds / calibrate-inferred-faults
    （均 ``--sheet K``；另 report-gaps 输出缺口报告+单要素配图）
- ``g4c codebook --sheet K``                   重新生成 codebook（编码-地质语义
                                                映射表 JSON = codebook）
- 转换与渲染：
    ``g4c stylegen --sheet K``     面元样式生成（render.stylegen）
    ``g4c stylegen-fault --sheet K``  断层样式生成（render.stylegen_fault）
    ``g4c build --sheet K``        L1 → GeoSciML GML+Lite（convert.build）
    ``g4c verify --sheet K``       XSD+30 业务断言（convert.verify；
                                   --write-portrait/--accept-portrait）
    ``g4c census --sheet K``       图形证据普查（低频编码覆盖率）
    ``g4c epoch --sheet K``        签发内容哈希纪元（convert.epoch）
    ``g4c render --sheet K``       渲染 + C1-C7 镜像核验（--no-overlay/
                                   --check-only/--full-extent/--no-pattern）

管线序：**stylegen → build → verify**（render 前 F3 样式重生自动兜底）。
"""
from __future__ import annotations

import argparse
import sys


def _delegate(fn, prog: str, argv: list[str]) -> int:
    old = sys.argv
    sys.argv = [prog, *argv]
    try:
        r = fn()
        return int(r or 0)
    finally:
        sys.argv = old


def _sheets() -> int:
    from .sheets import list_sheets
    for sh in list_sheets():
        ok = "OK" if sh.root.exists() else "!! root 不存在"
        print(f"{sh.key:12s} {sh.code}  root={sh.root}  {ok}")
        print(f"             {sh.title}")
    return 0


def _data() -> int:
    from . import data as d
    records = d.validate_required_assets(raise_on_error=False)
    for record in records:
        status = "OK" if record["ok"] else "!!"
        print(f"{record['name']:28s} {status}  {record['path']}  {record['detail']}")
    return 1 if any(not record["ok"] for record in records) else 0


_DELEGATES = {
    "pipeline": ("geosciml4china.pipeline", "main"),
    "prepare": ("geosciml4china.pipeline", "prepare_main"),
    "convert": ("geosciml4china.pipeline", "convert_main"),
    "calibrate-gzbd": ("geosciml4china.calibrate.gzbd", "main"),
    "entities": ("geosciml4china.calibrate.entities", "main"),
    "lineaux": ("geosciml4china.calibrate.lineaux", "main"),
    "ductile-tbt": ("geosciml4china.calibrate.tbt", "main"),
    "auxchain": ("geosciml4china.calibrate.auxchain", "main"),
    "calibrate-gzeeb": ("geosciml4china.calibrate.gzeeb", "main"),
    "calibrate-attitudes": ("geosciml4china.calibrate.attitudes", "main"),
    "calibrate-fossils": ("geosciml4china.calibrate.fossils", "main"),
    "calibrate-folds": ("geosciml4china.calibrate.folds", "main"),
    "report-gaps": ("geosciml4china.render.gap_report", "main"),
    "calibrate-inferred-faults":
        ("geosciml4china.calibrate.inferred_faults", "main"),
    "calibrate-fault-contact-activity":
        ("geosciml4china.calibrate.fault_contact_activity", "main"),
    "stylegen": ("geosciml4china.render.stylegen", "main"),
    "stylegen-fault": ("geosciml4china.render.stylegen_fault", "main"),
    "build": ("geosciml4china.convert.build", "main"),
    "verify": ("geosciml4china.convert.verify", "main"),
    "render": ("geosciml4china.render.render", "main"),
    "probe": ("geosciml4china.probe", "main"),
    "codebook": ("geosciml4china.calibrate.codebook", "main"),
    "confidence": ("geosciml4china.calibrate.confidence", "main"),
    "census": ("geosciml4china.calibrate.census", "main"),
    "epoch": ("geosciml4china.convert.epoch", "main"),
}


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments or arguments[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if arguments[0] == "--version":
        if len(arguments) != 1:
            print("g4c --version 不接受额外参数", file=sys.stderr)
            return 2
        from ._version import __version__
        print(__version__)
        return 0
    cmd, rest = arguments[0], arguments[1:]
    if cmd in ("sheets", "data"):
        parser = argparse.ArgumentParser(prog=f"g4c {cmd}")
        try:
            parser.parse_args(rest)
        except SystemExit as exc:
            return int(exc.code or 0)
        return _sheets() if cmd == "sheets" else _data()
    if cmd == "check":
        from . import preflight
        return _delegate(preflight.main, "g4c check", rest)
    ent = _DELEGATES.get(cmd)
    if ent is None:
        print(f"未知子命令 {cmd!r}（可选：sheets/data/{'/'.join(_DELEGATES)}）",
              file=sys.stderr)
        return 2
    import importlib
    fn = getattr(importlib.import_module(ent[0]), ent[1])
    return _delegate(fn, f"g4c {cmd}", rest)


if __name__ == "__main__":
    sys.exit(main())
