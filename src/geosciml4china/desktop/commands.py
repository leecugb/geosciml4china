"""Pure Python edit commands; Qt is only an adapter for these operations."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GeometryCommand:
    layer: str
    feature_id: str
    before: Any
    after: Any
    label: str = "编辑几何"
    command_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def apply(self, document) -> None:
        document._set_geometry(self.layer, self.feature_id, self.after)

    def undo(self, document) -> None:
        document._set_geometry(self.layer, self.feature_id, self.before)


@dataclass
class PropertiesCommand:
    layer: str
    feature_id: str
    before: dict[str, Any]
    after: dict[str, Any]
    label: str = "编辑属性"
    command_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def apply(self, document) -> None:
        document._set_properties(self.layer, self.feature_id, self.after)

    def undo(self, document) -> None:
        document._set_properties(self.layer, self.feature_id, self.before)
