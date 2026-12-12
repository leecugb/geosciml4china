"""DZ/T 0179 色表加载与查询。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# 地层代号中年代前缀的正则
_ERA_RE = re.compile(r"([A-Za-z]+)")

# 年代前缀到标准 era key 的映射
_ERA_ALIASES = {
    "Qh": "Q", "Qp": "Q", "Q": "Q",
    "N": "N",
    "E": "E", "EK": "E",
    "K": "K",
    "J": "J",
    "T": "T",
    "P": "P",
    "C": "C",
    "D": "D",
    "S": "S",
    "O": "O",
    "Cm": "Cm", "ε": "Cm",
    "Pt": "Pt", "Ch": "Pt",
    "Ar": "Ar",
}


class DZT0179Palette:
    """DZ/T 0179 色表查询器。

    优先按地层代号精确匹配，其次按年代前缀回退到 era_base_colors。
    """

    def __init__(self, data: dict[str, Any]):
        self._data = data
        self._formal = data.get("formal_strata", {}).get("colors", {})
        self._cross_era = data.get("cross_era_strata", {}).get("colors", {})
        self._intrusive = data.get("intrusive_rocks", {}).get("colors", {})
        self._faults = data.get("faults", {}).get("colors", {})
        self._attitude = data.get("attitude_symbols", {}).get("colors", {})
        self._era_base = data.get("era_base_colors", {})

    def lookup_stratum(self, code: str) -> tuple[list[int], str] | None:
        """按地层代号查色，返回 (rgb, name) 或 None。"""
        key = self._normalize_code(code)
        # 精确匹配
        for table in (self._formal, self._cross_era, self._intrusive):
            if key in table:
                entry = table[key]
                return list(entry["rgb"]), entry.get("name", key)
        # 年代前缀回退
        era = self._extract_era(key)
        if era and era in self._era_base:
            return list(self._era_base[era]), f"{era}(默认色)"
        return None

    def lookup_fault(self, fault_type: str) -> dict[str, Any] | None:
        return self._faults.get(fault_type)

    def lookup_attitude(self, element: str) -> dict[str, Any] | None:
        return self._attitude.get(element)

    def all_stratum_codes(self) -> list[str]:
        return list(self._formal.keys()) + list(self._cross_era.keys()) + list(self._intrusive.keys())

    @staticmethod
    def _normalize_code(code: str) -> str:
        """清理 MapGIS 代号中的控制符，转为标准 key。

        例如 '→D↓2→t' → 'D2t', '→Qh↑al' → 'Qhal', '→γοC↓2' → 'γοC2'
        """
        c = code.replace("→", "").replace("↓", "").replace("↑", "")
        c = c.replace(" ", "").strip()
        return c

    @staticmethod
    def _extract_era(code: str) -> str | None:
        m = _ERA_RE.match(code)
        if not m:
            return None
        prefix = m.group(1)
        return _ERA_ALIASES.get(prefix, prefix)


def load_palette(path: str | Path = "data/dz_t_0179_colors.json") -> DZT0179Palette:
    """从 JSON 文件加载色表。"""
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return DZT0179Palette(data)
