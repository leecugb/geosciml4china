# -*- coding: utf-8 -*-
"""自支持地质语义判别·统一置信度框架（C = S × I × F）。

2026-09-25 用户指令：「在这个核心原则下，标定过程要设计置信度评价」；
2026-09-27 用户裁定参数（S/I/带阈值采纳草案，迁移影子先行）。

三大教训的机制化：
- 码面直读断言 = 低置信（英吉沙推测断层漏判根源）→ code_read 0.30；
- 伪互证按根假设等价类降权（走滑旋向案）→ I 按独立根假设类计档；
- 用户裁定 = 置信封顶免疫（adjudicated → C=1.00 不可降级）。

置信带：≥0.9 verified 自动接受（直渲/直转）/ 0.6–0.9 consistent 渲染+标记 /
0.3–0.6 suspect 审查队列 / ≤0.3 conflict 冲突册交人工（永不自动改码）/
unassessed（无假设可评：未覆盖/0-check/无宿主——缺口走候选单通道，不入冲突册）。

反例未决护栏（counterexample_open → C≤0.5，确认偏误护栏）触发总表（D6）：
- gzbd 界线：分歧/多规则分歧/存疑·矛盾（推测界线）；
- 产状：族嫌疑（超宿主族允许集未裁决）；
- gzeeb 断层三维：dip_az 反置嫌疑（viol 另走 F=0）；
- aux 归属：positional=low / place_dev>30° / orphan；
- 化石：孤立 >10km；
- 归组/stylegen：无（排除对=裁定；pending=审查队列承载）。
不触发（易混）：未覆盖、0-check（无假设≠反例）。

F=0 硬违反清单（D7，清单外 verdict 永不直落冲突册）：
- gzbd：分歧类/制图误差；产状：违反 R1'/R2'/R4' + dq_issue；
- gzeeb：viol 非空；化石：viol 非空（含未知码）；
- aux/归组/stylegen：无 F=0（异常走登记册）。

结构性决策（2026-09-27 随计划呈批）：
- D1 verified 带只认先验/裁定（非裁定最高 C=0.85×1×1=0.85 不可达 0.9）；
- D2 增设 unassessed 带；D3 纯查表/注册表断言 I=1.0；
- D4 制图误差行 C=1.0（剔除裁定可信）+status=excluded 控渲染；
- D5 aux high/low 不映射档位，映射为反例未决布尔（原列保留为证据列）。

铁律：新增标定一律经 evaluate()；禁止脚本内自创置信尺度（P4 lint 强制）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Iterable

# ---- 已裁定参数（2026-09-27；改参数=改本文件头，全域联动） --------------------
S_TIER = {"adjudicated": 1.00,   # 用户裁定（封顶免疫，不可降级）
          "verified":    0.85,   # verified 先验（志书/码表/色库/注册表）
          "multi":       0.75,   # 自有数据多通道
          "single":      0.55,   # 自有数据单通道
          "code_read":   0.30}   # 码面直读（无独立证据）
I_TIER = {"multi_root":  1.0,    # ≥2 独立根假设类
          "intra_class": 0.8,    # 单类内部互证
          "single":      0.6}    # 单通道
I_CAP_COUNTEREXAMPLE = 0.5       # 反例未决封顶（确认偏误护栏）
BAND_VERIFIED, BAND_CONSISTENT, BAND_SUSPECT = 0.9, 0.6, 0.3
BANDS = ("verified", "consistent", "suspect", "conflict", "unassessed", "pending")


def band_of(c: float, *, f: float = 1.0, evaluated: bool = True) -> str:
    """f==0 → conflict（硬违反直落）；evaluated=False → unassessed；
    阈值：≥0.9 verified / ≥0.6 consistent / >0.3 suspect / ≤0.3 conflict。"""
    if not evaluated:
        return "unassessed"
    if f == 0.0:
        return "conflict"
    if c >= BAND_VERIFIED:
        return "verified"
    if c >= BAND_CONSISTENT:
        return "consistent"
    if c > BAND_SUSPECT:
        return "suspect"
    return "conflict"


def fit_from_residual(res: float, tol: float) -> float:
    """F = 1 − min(1, res/tol)；tol<=0 退化为硬门（res>0 → 0.0）。

    res/tol 必须同单位（产状域 host_dist_m 列名米实度——同单位计算不受影响，
    列名单位隐患另行登记，不改旧列以保回归）。"""
    if tol <= 0:
        return 0.0 if res > 0 else 1.0
    return 1.0 - min(1.0, res / tol)


@dataclass(frozen=True)
class ConfBreakdown:
    S: float
    I: float
    F: float
    C: float
    band: str
    source_tier: str
    independence: str
    counterexample_open: bool = False
    adjudicated: bool = False
    evaluated: bool = True        # False=无假设可评（未覆盖/0-check）→ unassessed
    fit_note: str = ""            # "res=12.3 tol=200" 人读残差说明
    reasons: tuple = field(default_factory=tuple)  # 证据链（人读，进 JSON）

    def as_json(self) -> str:
        """定序键紧凑 JSON（diff 稳定）。"""
        keys = ("S", "I", "F", "C", "band", "source_tier", "independence",
                "counterexample_open", "adjudicated", "evaluated", "fit_note",
                "reasons")
        d = {k: getattr(self, k) for k in keys}
        d["reasons"] = list(d["reasons"])
        return json.dumps(d, ensure_ascii=False, separators=(",", ":"),
                          sort_keys=False)


def evaluate(source_tier: str, independence: str = "single", fit: float = 1.0,
             *, counterexample_open: bool = False, adjudicated: bool = False,
             evaluated: bool = True, reasons: Iterable[str] = (),
             fit_note: str = "") -> ConfBreakdown:
    """统一评价：C = S × I × F。

    ① adjudicated=True → C 钉死 1.00（封顶免疫，I/F 记 1.0 仅供展示）；
    ② evaluated=False → band=unassessed（C 仍算出供排序，不入冲突册）；
    ③ F==0.0（硬违反）→ C=0.0 → conflict（直落冲突册）；
    ④ counterexample_open=True → C=min(C, 0.5)（反例未决封顶）。
    """
    if adjudicated:
        return ConfBreakdown(S=1.0, I=1.0, F=1.0, C=1.0, band="verified",
                             source_tier="adjudicated", independence=independence,
                             counterexample_open=counterexample_open,
                             adjudicated=True, evaluated=evaluated,
                             fit_note=fit_note, reasons=tuple(reasons))
    if source_tier not in S_TIER:
        raise ValueError(f"未知来源档 {source_tier!r}（可选 {list(S_TIER)}）")
    if independence not in I_TIER:
        raise ValueError(f"未知独立性档 {independence!r}（可选 {list(I_TIER)}）")
    s = S_TIER[source_tier]
    i = I_TIER[independence]
    f = max(0.0, min(1.0, float(fit)))
    c = s * i * f
    if f == 0.0:
        c = 0.0
    if counterexample_open:
        c = min(c, I_CAP_COUNTEREXAMPLE)
    return ConfBreakdown(S=s, I=i, F=f, C=round(c, 4),
                         band=band_of(c, f=f, evaluated=evaluated),
                         source_tier=source_tier, independence=independence,
                         counterexample_open=counterexample_open,
                         adjudicated=False, evaluated=evaluated,
                         fit_note=fit_note, reasons=tuple(reasons))


def emit_columns(row: dict, bd: ConfBreakdown, *, shadow: bool = True) -> dict:
    """把分解写入行字典三列；shadow=True（影子期）写 confidence_u 系，
    不动旧 confidence 列；切换期 shadow=False 写 confidence 系。"""
    pre = "confidence_u" if shadow else "confidence"
    row[pre] = bd.C
    row["conf_breakdown" if not shadow else "conf_breakdown_u"] = bd.as_json()
    row["conf_band" if not shadow else "conf_band_u"] = bd.band
    return row


def check_classes(checks: str, class_map: dict) -> set:
    """'；'分隔的 checks 字符串按前缀归入根假设类 → 类名集合（I 的输入）。

    class_map: {类名: (前缀, ...)}，如 {"KIN": ("GZELD=", "aux", "钩"),
    "STRAT": ("地层重复", "老盖新")}。走滑案护栏：aux/GZELD/钩旋向同归 KIN
    ——同源通道合并为一票，伪互证不升级。"""
    out = set()
    for item in str(checks or "").split("；"):
        item = item.strip()
        if not item:
            continue
        for cls, prefixes in class_map.items():
            if any(item.startswith(p) for p in prefixes):
                out.add(cls)
                break
    return out


def independence_of(n_root_classes: int) -> str:
    """根类数 → I 档：≥2 → multi_root；=1 → intra_class；0 → single。"""
    if n_root_classes >= 2:
        return "multi_root"
    if n_root_classes == 1:
        return "intra_class"
    return "single"


# ---------------------------------------------------------------------------
# 钉板自测（钉死裁定参数语义；入核验链）
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # ① 裁定封顶免疫
    b = evaluate("code_read", "single", 0.0, adjudicated=True)
    assert b.C == 1.0 and b.band == "verified", b
    # ② 反例未决 cap：多源满证也被压到 0.5
    b = evaluate("multi", "multi_root", 1.0, counterexample_open=True)
    assert b.C == 0.5 and b.band == "suspect", b
    # ③ 硬违反直落冲突册
    b = evaluate("verified", "multi_root", 0.0)
    assert b.C == 0.0 and b.band == "conflict", b
    # ④ 带边界恰值
    assert band_of(0.9) == "verified" and band_of(0.6) == "consistent"
    assert band_of(0.3) == "conflict" and band_of(0.6 - 1e-9) == "suspect"
    # ⑤ unassessed
    b = evaluate("code_read", "single", 1.0, evaluated=False)
    assert b.band == "unassessed", b
    # ⑥ 残差换算
    assert fit_from_residual(0, 200) == 1.0
    assert fit_from_residual(200, 200) == 0.0
    assert fit_from_residual(400, 200) == 0.0
    assert fit_from_residual(1, 0) == 0.0 and fit_from_residual(0, 0) == 1.0
    # ⑦ 典型档位（裁定参数表复算）
    assert evaluate("verified", "multi_root", 1.0).C == 0.85    # 非裁定封顶
    assert evaluate("multi", "multi_root", 1.0).C == 0.75
    assert evaluate("single", "single", 1.0).C == 0.33
    assert evaluate("code_read", "single", 1.0).C == 0.18
    # ⑧ 根类归并
    cm = {"KIN": ("GZELD=", "aux", "钩"), "STRAT": ("地层重复", "老盖新")}
    assert check_classes("GZELD=左行；aux 互证；地层重复", cm) == {"KIN", "STRAT"}
    assert independence_of(2) == "multi_root"
    # ⑨ 列发射影子/切换
    row = {}
    emit_columns(row, b, shadow=True)
    assert "confidence_u" in row and "confidence" not in row
    print("confidence.py 钉板自测全过（9 组）")
