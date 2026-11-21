# -*- coding: utf-8 -*-
"""convert 消费侧 codebook 装载（2026-10-06 用户裁定：后续转换 GeoSciML
建立在 codebook JSON 上）。

build.py 语义通道以 codebook 为裁定基础。接触域（2026-11-20最新裁定）由
decisive 图形库证据标定 codebook 并主判；自支持与早先人工仅核验、发现和
标识矛盾。其他域保留人工注册表优先；两域回退均为 code_prior/global_prior
> 拟合/MLE > L1 段级。

  · faultType：GZEEB 码 → 上述梯解析（无人工裁定时 decisive 图形证据
    可超越 MLE 码义；相左即出 GML 张力注记）；
  · contactType：GZBD 码 → 同梯解析；岩相接触段级豁免保留
    （2026-10-15 裁定：段级挣得语义优先，decisive 图形相左仅登记注记）；
    codebook 覆盖对一切非豁免段生效（含分歧未裁定段——码级语义继承
    为既定裁定，不以 verdict 为门）；
  · foliation：GZBBGA 码 → 同梯解析；
  · movementSense：GZELD 码 → codebook 语义（钩线旋向仍居先）。
codebook 缺席（PyPI 极简/未跑校准环境）→ 返回 None，build 回退现行
L1 与可用图形证据通道（向后兼容，字节稳定）。
"""
from __future__ import annotations

from pathlib import Path

from ..calibrate import codebook as _cb_mod
from . import config

_cache: dict = {}


def load():
    """当前图幅的 codebook（config.init_sheet 之后调用）；缺席→None。

    mtime 感知缓存（2026-10-06 td e2e 教训：用户编辑 codebook 后同进程
    重跑 build 必须读到新文件——旧缓存会让编辑静默失效）。
    """
    key = getattr(config, "SHEET_KEY", None)
    if not key:
        return None
    p = _cb_mod.codebook_path(Path(config.SHEET_ROOT), key)
    mt = p.stat().st_mtime if p.exists() else None
    hit = _cache.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    cb = _cb_mod.load_codebook(Path(config.SHEET_ROOT), key)
    _cache[key] = (mt, cb)
    return cb


def sem_of(cb, family: str, code) -> str:
    """codebook 语义解析（注册表 > 用户编辑 > code_prior/校准推导）；
    缺席→''。"""
    return _cb_mod.semantic_of(cb, family, code)


def sem_with_graphic(cb, family: str, code, graphic=None, fallback: str = "",
                     *, resolve_code_semantic: bool = True,
                     feature_human_semantic: str = "") -> str:
    """接触域图形主判、早先人工/自支持核验；其他域人工注册表优先。"""
    return _cb_mod.semantic_with_graphic(
        cb, family, code, graphic, fallback,
        resolve_code_semantic=resolve_code_semantic,
        feature_human_semantic=feature_human_semantic)
