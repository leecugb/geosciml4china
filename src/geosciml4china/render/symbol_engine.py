"""地质符号引擎：产状符号、断层符号、褶皱符号等的绘制。

所有绘制函数接受 matplotlib axes 和坐标值（地图单位），
符号尺寸通过 scale 参数自适应地图范围。
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np


def _compute_scale(ax: Any) -> float:
    """根据 axes 的 xlim/ylim 计算自适应缩放因子。"""
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    w = abs(xlim[1] - xlim[0])
    h = abs(ylim[1] - ylim[0])
    return w, h


def _adaptive_size(ax: Any, fraction: float = 0.005) -> float:
    """返回地图单位下的自适应符号尺寸。"""
    w, h = _compute_scale(ax)
    return w * fraction


def _rgb(color: Sequence[int] | Sequence[float]) -> tuple[float, float, float]:
    """RGB 0-255 → 0-1 归一化。"""
    if all(v <= 1.0 for v in color):
        return tuple(color)
    return tuple(v / 255 for v in color)


# ---------------------------------------------------------------------------
# 产状符号
# ---------------------------------------------------------------------------

def draw_attitude(
    ax: Any,
    x: float,
    y: float,
    strike: float,
    dip: float,
    fontsize: float = 5.0,
    color: Sequence[int] = (0, 0, 0),
    size_frac: float = 0.004,
) -> None:
    """在 (x, y) 处绘制产状符号（走向线 + 倾向短刺 + 倾角注记）。

    Parameters
    ----------
    strike : 走向角（度，正北为0，顺时针）
    dip    : 倾角（度，0-90）
    """
    w, _ = _compute_scale(ax)
    L = w * size_frac  # 走向线半长
    strike_rad = math.radians(strike)
    dx = L * math.sin(strike_rad)
    dy = L * math.cos(strike_rad)

    c = _rgb(color)
    # 走向线
    ax.plot([x - dx, x + dx], [y - dy, y + dy],
            color=c, linewidth=0.4, zorder=20, solid_capstyle="butt")
    # 倾向短刺（走向+90°方向）
    dip_rad = math.radians(strike + 90)
    sx = L * 0.5 * math.sin(dip_rad)
    sy = L * 0.5 * math.cos(dip_rad)
    ax.plot([x, x + sx], [y, y + sy],
            color=c, linewidth=0.4, zorder=20, solid_capstyle="butt")
    # 倾角注记
    if dip > 0:
        ax.text(
            x + sx + L * 0.1, y + sy + L * 0.1, str(int(dip)),
            fontsize=fontsize, ha="left", va="bottom", zorder=21,
            color=c,
        )


def draw_dip_only(
    ax: Any,
    x: float,
    y: float,
    dip: float,
    color: Sequence[int] = (220, 20, 20),
    fontsize: float = 4.5,
    size_frac: float = 0.003,
) -> None:
    """仅绘制断层倾角标注（短刺 + 数字，无走向线）。"""
    w, _ = _compute_scale(ax)
    L = w * size_frac
    c = _rgb(color)
    # 垂直短刺
    ax.plot([x, x], [y, y + L], color=c, linewidth=0.3, zorder=18)
    ax.text(x + L * 0.15, y + L, str(int(dip)),
            fontsize=fontsize, ha="left", va="bottom", zorder=19, color=c)


# ---------------------------------------------------------------------------
# 断层线及装饰
# ---------------------------------------------------------------------------

def draw_fault_line(
    ax: Any,
    coords: list[tuple[float, float]] | np.ndarray,
    color: Sequence[int] = (220, 20, 20),
    width: float = 0.6,
    style: str = "solid",
    zorder: int = 15,
    dash_pattern: tuple[float, ...] | None = None,
) -> None:
    """绘制断层线。dash_pattern 给出时覆盖 style（(on, off)，单位为线宽倍数）。"""
    c = _rgb(color)
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    if dash_pattern:
        ls = (0, tuple(dash_pattern))
    else:
        ls = {"solid": "-", "dashed": "--", "dashdot": "-.", "dotted": ":"}.get(style, "-")
    ax.plot(xs, ys, color=c, linewidth=width, linestyle=ls,
            zorder=zorder, solid_capstyle="round")


def draw_normal_fault_ticks(
    ax: Any,
    coords: list[tuple[float, float]],
    side: str = "left",
    tick_length_frac: float = 0.003,
    angle: float = 45,
    spacing_frac: float = 0.008,
    color: Sequence[int] = (220, 20, 20),
) -> None:
    """正断层锯齿标记（短线垂直于断层线，呈T形）。"""
    c = _rgb(color)
    w, _ = _compute_scale(ax)
    tick_len = w * tick_length_frac
    spacing = w * spacing_frac

    pts = np.array(coords)
    # 沿线累积距离
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]

    d = spacing / 2
    while d < total_len:
        # 找到 d 对应的位置和切线
        idx = np.searchsorted(cum, d) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        tangent = (pts[idx + 1] - pts[idx]) / seg_len
        # 法线
        if side == "left":
            normal = np.array([-tangent[1], tangent[0]])
        else:
            normal = np.array([tangent[1], -tangent[0]])
        # T形刻度
        tick_end = p + normal * tick_len
        ax.plot([p[0], tick_end[0]], [p[1], tick_end[1]],
                color=c, linewidth=0.4, zorder=16)
        d += spacing


def draw_double_ticks(
    ax: Any,
    coords: list[tuple[float, float]],
    side: str = "left",
    tick_length_frac: float = 0.003,
    pair_gap_frac: float = 0.0012,
    spacing_frac: float = 0.008,
    color: Sequence[int] = (220, 20, 20),
    linewidth: float = 0.4,
    zorder: int = 16,
) -> None:
    """双短线标记（逆断层下盘侧）：法线方向两条平行短刻线。"""
    c = _rgb(color)
    w, _ = _compute_scale(ax)
    tick_len = w * tick_length_frac
    pair_gap = w * pair_gap_frac
    spacing = w * spacing_frac

    pts = np.array(coords)
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]

    d = spacing / 2
    while d < total_len:
        idx = int(np.searchsorted(cum, d)) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        tangent = (pts[idx + 1] - pts[idx]) / seg_len
        if side == "left":
            normal = np.array([-tangent[1], tangent[0]])
        else:
            normal = np.array([tangent[1], -tangent[0]])
        for s in (-1, 1):
            pc = p + tangent * (pair_gap / 2) * s
            pe = pc + normal * tick_len
            ax.plot([pc[0], pe[0]], [pc[1], pe[1]],
                    color=c, linewidth=linewidth, zorder=zorder,
                    solid_capstyle="butt")
        d += spacing


def draw_short_arrows_normal(
    ax: Any,
    coords: list[tuple[float, float]],
    side: str = "left",
    arrow_length_frac: float = 0.0035,
    spacing_frac: float = 0.008,
    color: Sequence[int] = (220, 20, 20),
    zorder: int = 16,
) -> None:
    """短箭头标记（逆断层上盘侧）：自断层线指向该侧法线方向的小箭头。"""
    c = _rgb(color)
    w, _ = _compute_scale(ax)
    arrow_len = w * arrow_length_frac
    spacing = w * spacing_frac

    pts = np.array(coords)
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]

    d = spacing / 2
    while d < total_len:
        idx = int(np.searchsorted(cum, d)) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        tangent = (pts[idx + 1] - pts[idx]) / seg_len
        if side == "left":
            normal = np.array([-tangent[1], tangent[0]])
        else:
            normal = np.array([tangent[1], -tangent[0]])
        start = p + normal * (arrow_len * 0.15)
        end = p + normal * arrow_len
        ax.annotate(
            "", xy=(end[0], end[1]), xytext=(start[0], start[1]),
            arrowprops=dict(arrowstyle="-|>", color=c, lw=0.5,
                            shrinkA=0, shrinkB=0),
            zorder=zorder,
        )
        d += spacing


def draw_reverse_fault_teeth(
    ax: Any,
    coords: list[tuple[float, float]],
    side: str = "left",
    tooth_length_frac: float = 0.004,
    spacing_frac: float = 0.008,
    color: Sequence[int] = (220, 20, 20),
    filled: bool = True,
    line_lw_pt: float | None = None,
) -> None:
    """逆断层/推覆体边界三角齿标记。

    2026-09-07 用户定：正三角形面（高 = 半边×√3），
    底边界与断层线上边界相接（沿齿侧法向偏移半线宽，line_lw_pt 给定时）。
    """
    c = _rgb(color)
    w, _ = _compute_scale(ax)
    tooth_len = w * tooth_length_frac
    spacing = w * spacing_frac

    # 正三角形参数 + 半线宽偏移（数据度单位）
    base_half = tooth_len * 0.4
    height = base_half * math.sqrt(3.0)
    off = 0.0
    if line_lw_pt:
        ax_w_in = (ax.figure.get_size_inches()[0] * ax.get_position().width)
        if ax_w_in > 0:
            off = (line_lw_pt / 72.0) / ax_w_in * w / 2.0

    pts = np.array(coords)
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]

    d = spacing / 2
    while d < total_len:
        idx = np.searchsorted(cum, d) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        tangent = (pts[idx] - pts[idx + 1]) / seg_len
        if side == "left":
            normal = np.array([-tangent[1], tangent[0]])
        else:
            normal = np.array([tangent[1], -tangent[0]])

        # 正三角形：底边界接断层线上边界（基点偏移半线宽）
        pb = p + normal * off
        base_l = pb + tangent * base_half
        base_r = pb - tangent * base_half
        tip = pb + normal * height
        triangle = np.array([base_l, tip, base_r, base_l])
        if filled:
            ax.fill(triangle[:, 0], triangle[:, 1], color=c, zorder=16)
        else:
            ax.plot(triangle[:, 0], triangle[:, 1], color=c, linewidth=0.3, zorder=16)
        d += spacing


def draw_thrust_fault_barbs(
    ax: Any,
    coords: list[tuple[float, float]],
    side: str = "left",
    barb_length_frac: float = 0.005,
    spacing_frac: float = 0.01,
    color: Sequence[int] = (180, 0, 0),
    barb_count: int = 2,
) -> None:
    """推覆断层多排锯齿标记。"""
    for i in range(barb_count):
        offset = i * spacing_frac * 0.8
        draw_reverse_fault_teeth(
            ax, coords, side=side,
            tooth_length_frac=barb_length_frac * (1 - i * 0.2),
            spacing_frac=spacing_frac,
            color=color, filled=True,
        )


def draw_strike_slip_arrows(
    ax: Any,
    coords: list[tuple[float, float]],
    sense: str | None = None,
    arrow_length_frac: float = 0.004,
    spacing_frac: float = 0.015,
    offset_frac: float = 0.002,
    color: Sequence[int] = (220, 20, 20),
) -> None:
    """走滑断层箭头标记。

    sense="dextral"（右旋）/"sinistral"（左旋）时，在线两侧按相对错动方向
    画偏移箭头：右旋——左侧块体箭头沿 +t、右侧沿 -t；左旋反之。
    sense=None 时退化为沿线交替方向的装饰箭头（旧行为）。
    """
    c = _rgb(color)
    w, _ = _compute_scale(ax)
    arrow_len = w * arrow_length_frac
    spacing = w * spacing_frac
    offset = w * offset_frac

    pts = np.array(coords)
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]

    d = spacing / 2
    flip = False
    while d < total_len:
        idx = int(np.searchsorted(cum, d)) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        tangent = (pts[idx + 1] - pts[idx]) / seg_len
        normal_l = np.array([-tangent[1], tangent[0]])  # 左侧法线

        if sense in ("dextral", "sinistral"):
            # 交替两侧布点；右旋：左侧 +t、右侧 -t；左旋镜像
            on_left = not flip
            flip = not flip
            side_sign = 1.0 if on_left else -1.0
            base = p + normal_l * offset * side_sign
            if sense == "dextral":
                direction = 1.0 if on_left else -1.0
            else:
                direction = -1.0 if on_left else 1.0
        else:
            # 旧行为：线上交替方向
            base = p
            direction = 1.0 if flip else -1.0
            flip = not flip

        arrow_end = base + tangent * arrow_len * direction
        ax.annotate(
            "", xy=(arrow_end[0], arrow_end[1]), xytext=(base[0], base[1]),
            arrowprops=dict(arrowstyle="->", color=c, lw=0.5),
            zorder=16,
        )
        d += spacing


def draw_shear_zone_hatching(
    ax: Any,
    coords: list[tuple[float, float]],
    spacing_frac: float = 0.006,
    angle: float = 45,
    color: Sequence[int] = (200, 80, 0),
) -> None:
    """韧性剪切带斜线填充标记。"""
    c = _rgb(color)
    w, _ = _compute_scale(ax)
    spacing = w * spacing_frac
    hatch_len = w * 0.003

    pts = np.array(coords)
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]

    angle_rad = math.radians(angle)
    dx = hatch_len * math.cos(angle_rad)
    dy = hatch_len * math.sin(angle_rad)

    d = spacing / 2
    while d < total_len:
        idx = np.searchsorted(cum, d) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        ax.plot([p[0] - dx, p[0] + dx], [p[1] - dy, p[1] + dy],
                color=c, linewidth=0.3, zorder=16)
        d += spacing


# ---------------------------------------------------------------------------
# 褶皱符号
# ---------------------------------------------------------------------------

def draw_anticlinal_axis(
    ax: Any,
    coords: list[tuple[float, float]],
    color: Sequence[int] = (80, 80, 80),
    width: float = 0.5,
    size_frac: float = 0.003,
) -> None:
    """背斜轴：实线 + 箭头向外指。"""
    c = _rgb(color)
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    ax.plot(xs, ys, color=c, linewidth=width, zorder=14)

    w, _ = _compute_scale(ax)
    arrow_len = w * size_frac
    pts = np.array(coords)
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]
    spacing = w * 0.04

    d = spacing / 2
    while d < total_len:
        idx = np.searchsorted(cum, d) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        tangent = (pts[idx + 1] - pts[idx]) / seg_len
        # 两侧箭头
        for normal_dir in [1, -1]:
            normal = np.array([-tangent[1], tangent[0]]) * normal_dir
            tip = p + normal * arrow_len
            ax.annotate("", xy=(tip[0], tip[1]), xytext=(p[0], p[1]),
                        arrowprops=dict(arrowstyle="->", color=c, lw=0.4),
                        zorder=15)
        d += spacing


def draw_synclinal_axis(
    ax: Any,
    coords: list[tuple[float, float]],
    color: Sequence[int] = (80, 80, 80),
    width: float = 0.5,
    size_frac: float = 0.003,
) -> None:
    """向斜轴：实线 + 箭头向内指。"""
    c = _rgb(color)
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    ax.plot(xs, ys, color=c, linewidth=width, zorder=14)

    w, _ = _compute_scale(ax)
    arrow_len = w * size_frac
    pts = np.array(coords)
    diffs = np.diff(pts, axis=0)
    seg_lens = np.sqrt((diffs ** 2).sum(axis=1))
    cum = np.concatenate([[0], np.cumsum(seg_lens)])
    total_len = cum[-1]
    spacing = w * 0.04

    d = spacing / 2
    while d < total_len:
        idx = np.searchsorted(cum, d) - 1
        idx = max(0, min(idx, len(pts) - 2))
        seg_len = seg_lens[idx]
        if seg_len < 1e-10:
            d += spacing
            continue
        t = (d - cum[idx]) / seg_len
        p = pts[idx] * (1 - t) + pts[idx + 1] * t
        tangent = (pts[idx + 1] - pts[idx]) / seg_len
        # 两侧箭头指向轴线
        for normal_dir in [1, -1]:
            normal = np.array([-tangent[1], tangent[0]]) * normal_dir
            start = p + normal * arrow_len
            ax.annotate("", xy=(p[0], p[1]), xytext=(start[0], start[1]),
                        arrowprops=dict(arrowstyle="->", color=c, lw=0.4),
                        zorder=15)
        d += spacing


# ---------------------------------------------------------------------------
# 其他地质符号
# ---------------------------------------------------------------------------

def draw_fossil_symbol(
    ax: Any,
    x: float,
    y: float,
    size_frac: float = 0.003,
    color: Sequence[int] = (100, 100, 100),
) -> None:
    """化石产地符号（星号标记）。"""
    w, _ = _compute_scale(ax)
    s = w * size_frac
    c = _rgb(color)
    ax.plot(x, y, marker="*", markersize=s * 0.5, color=c, zorder=18)


def draw_mud_volcano(
    ax: Any,
    x: float,
    y: float,
    size_frac: float = 0.003,
    color: Sequence[int] = (150, 75, 0),
) -> None:
    """泥火山符号（三角形标记）。"""
    w, _ = _compute_scale(ax)
    s = w * size_frac
    c = _rgb(color)
    ax.plot(x, y, marker="^", markersize=s * 0.5, color=c, zorder=18)


def draw_geological_boundary(
    ax: Any,
    coords: list[tuple[float, float]],
    color: Sequence[int] = (51, 51, 51),
    width: float = 0.3,
    style: str = "solid",
    zorder: int = 10,
    dash_pattern: Sequence[float] | None = None,
    capstyle: str = "butt",
) -> None:
    """绘制地质界线。

    dash_pattern: (on, off) 自定义断线图案（单位为线宽倍数），
    给出时覆盖 style；capstyle 控制断线端点（"round" 用于圆点线）。
    """
    c = _rgb(color)
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    if dash_pattern:
        ls = (0, tuple(dash_pattern))
    else:
        ls = {"solid": "-", "dashed": "--", "dashdot": "-.", "dotted": ":"}.get(style, "-")
    ax.plot(xs, ys, color=c, linewidth=width, linestyle=ls, zorder=zorder,
            solid_capstyle=capstyle, dash_capstyle=capstyle)
