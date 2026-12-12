"""渲染产物像素比对（2026-09-23 架构重构验证用）。

png_diff(a, b)：同尺寸 PNG 逐像素比对（|ΔRGB| 和 >30 记差异），
返回差异数/范围/最大通道差——黄金母版 parity 门（目标 0 差异像素）。
"""
from __future__ import annotations

import numpy as np
from PIL import Image


def png_diff(a_path: str, b_path: str, tol: int = 30) -> dict:
    a = np.asarray(Image.open(a_path).convert("RGB"), dtype=np.int16)
    b = np.asarray(Image.open(b_path).convert("RGB"), dtype=np.int16)
    if a.shape != b.shape:
        return {"identical": False, "shape_mismatch": (a.shape, b.shape),
                "n_diff": None}
    d = np.abs(a - b).sum(axis=2)
    m = d > tol
    out = {"identical": bool(~m.any()), "n_diff": int(m.sum()),
           "max_delta": int(d.max())}
    if m.any():
        ys, xs = np.where(m)
        out["bbox"] = [int(xs.min()), int(ys.min()),
                       int(xs.max()), int(ys.max())]
        # 差异热点（16×12 网格，>20 像素格）
        H, W = m.shape
        hot = []
        for iy in range(12):
            for ix in range(16):
                c = int(m[iy * H // 12:(iy + 1) * H // 12,
                          ix * W // 16:(ix + 1) * W // 16].sum())
                if c > 20:
                    hot.append((c, ix, iy))
        out["hotspots"] = sorted(hot, reverse=True)[:12]
    return out
