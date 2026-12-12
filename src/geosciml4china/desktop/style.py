"""Small Mapbox Style Specification v8 adapter for interactive previews."""
from __future__ import annotations

PALETTE = (
    "#4e79a7", "#e15759", "#59a14f", "#af7aa1", "#f28e2b",
    "#76b7b2", "#edc948", "#b07aa1", "#ff9da7", "#9c755f",
)


def source_id(layer: dict) -> str:
    return f"g4c-{layer['key']}"


def _dash_expression(layer: dict, property_name: str):
    values = sorted({
        feature["properties"].get(property_name) or ""
        for feature in layer["geojson"]["features"]
    } - {""})
    if not values:
        return None
    expression = ["match", ["get", property_name]]
    for value in values:
        expression.extend([
            value,
            ["literal", [float(item) for item in value.split(",") if item != ""]],
        ])
    expression.append(["literal", []])
    return expression


def _selected_color(native_expression):
    return [
        "case", ["boolean", ["feature-state", "selected"], False],
        "#ffbf00", native_expression,
    ]


def _native_paint_layers(layer: dict, base: str) -> list[dict]:
    source = source_id(layer)
    visible = ["==", ["get", "_native_visible"], True]
    kind = layer["kind"]
    if kind == "polygon":
        layers = [{
            "id": f"{source}-fill", "type": "fill", "source": source,
            "filter": visible,
            "paint": {
                "fill-color": ["coalesce", ["get", "_native_fill"], base],
                "fill-opacity": 1.0,
            },
        }]
        if any(feature["properties"].get("_native_fill_pattern") for feature in layer["geojson"]["features"]):
            layers.append({
                "id": f"{source}-pattern", "type": "fill", "source": source,
                "filter": ["all", visible, ["!=", ["get", "_native_fill_pattern"], ""]],
                "paint": {
                    "fill-pattern": ["image", ["get", "_native_fill_pattern"]],
                },
            })
        layers.append({
            "id": f"{source}-selected", "type": "line", "source": source,
            "filter": ["==", ["id"], ""],
            "paint": {"line-color": "#ffbf00", "line-width": 3.0},
        })
        return layers
    if kind == "line":
        native_color = ["coalesce", ["get", "_native_line_color"], base]
        native_width = ["coalesce", ["get", "_native_line_width"], 1.0]
        line = {
            "id": f"{source}-line", "type": "line", "source": source,
            "filter": visible,
            "layout": {"line-cap": "butt", "line-join": "round"},
            "paint": {
                "line-color": _selected_color(native_color),
                "line-width": [
                    "case", ["boolean", ["feature-state", "selected"], False],
                    ["max", 4.0, native_width], native_width,
                ],
            },
        }
        dash = _dash_expression(layer, "_native_dash")
        if dash is not None:
            line["paint"]["line-dasharray"] = dash
        layers = [line]
        if any(feature["properties"].get("_native_has_aux") for feature in layer["geojson"]["features"]):
            aux_color = ["coalesce", ["get", "_native_aux_color"], base]
            aux = {
                "id": f"{source}-aux", "type": "line", "source": source,
                "filter": ["all", visible, ["==", ["get", "_native_has_aux"], True]],
                "layout": {"line-cap": "butt", "line-join": "round"},
                "paint": {
                    "line-color": _selected_color(aux_color),
                    "line-width": ["coalesce", ["get", "_native_aux_width"], 1.0],
                },
            }
            aux_dash = _dash_expression(layer, "_native_aux_dash")
            if aux_dash is not None:
                aux["paint"]["line-dasharray"] = aux_dash
            layers.append(aux)
        return layers
    layers = [{
        "id": f"{source}-halo", "type": "circle", "source": source,
        "filter": visible,
        "paint": {
            "circle-radius": [
                "case", ["boolean", ["feature-state", "selected"], False], 8, 0,
            ],
            "circle-color": "#ffbf00",
        },
    }]
    layers.append({
        "id": f"{source}-circle", "type": "circle", "source": source,
        "filter": ["all", visible, ["==", ["get", "_native_icon"], ""]],
        "paint": {
            "circle-color": _selected_color(["coalesce", ["get", "_native_point_color"], base]),
            "circle-radius": 4,
            "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.2,
        },
    })
    if any(feature["properties"].get("_native_icon") for feature in layer["geojson"]["features"]):
        layers.append({
            "id": f"{source}-symbol", "type": "symbol", "source": source,
            "filter": ["all", visible, ["!=", ["get", "_native_icon"], ""]],
            "layout": {
                "icon-image": ["image", ["get", "_native_icon"]],
                "icon-rotate": ["get", "_native_icon_rotation"],
                "icon-rotation-alignment": "map",
                "icon-pitch-alignment": "map",
                "icon-allow-overlap": True,
                "icon-ignore-placement": True,
            },
        })
    return layers


def paint_layers(layer: dict, index: int) -> list[dict]:
    source = source_id(layer)
    base = PALETTE[index % len(PALETTE)]
    kind = layer["kind"]
    semantic = bool(layer.get("semantic"))
    if not semantic and layer.get("styleMode") == "slib":
        return _native_paint_layers(layer, base)
    if kind == "polygon":
        color = (
            ["coalesce", ["get", "genericSymbolizer"], base]
            if semantic and "geologic_unit" in layer["name"] else base
        )
        return [
            {
                "id": f"{source}-fill", "type": "fill", "source": source,
                "paint": {
                    "fill-color": color, "fill-opacity": 0.58,
                    "fill-outline-color": "#59636e",
                },
            },
            {
                "id": f"{source}-selected", "type": "line", "source": source,
                "filter": ["==", ["id"], ""],
                "paint": {"line-color": "#ffbf00", "line-width": 3.0},
            },
        ]
    if kind == "line":
        line_color = "#b2182b" if semantic and "structure" in layer["name"] else base
        return [
            {
                "id": f"{source}-line", "type": "line", "source": source,
                "layout": {"line-cap": "round", "line-join": "round"},
                "paint": {
                    "line-color": [
                        "case", ["boolean", ["feature-state", "selected"], False],
                        "#ffbf00", line_color,
                    ],
                    "line-width": [
                        "case", ["boolean", ["feature-state", "selected"], False],
                        4.0, 1.6,
                    ],
                },
            }
        ]
    return [{
        "id": f"{source}-circle", "type": "circle", "source": source,
        "paint": {
            "circle-color": [
                "case", ["boolean", ["feature-state", "selected"], False],
                "#ffbf00", base,
            ],
            "circle-radius": [
                "case", ["boolean", ["feature-state", "selected"], False], 7, 4,
            ],
            "circle-stroke-color": "#ffffff",
            "circle-stroke-width": 1.2,
        },
    }]


def build_style(layers: list[dict], *, include_data: bool = True) -> dict:
    sources = {}
    paint = [{
        "id": "background", "type": "background",
        "paint": {"background-color": "#f4f1ea"},
    }]
    for index, layer in enumerate(layers):
        source = {
            "type": "geojson",
            "promoteId": "G4C_ID",
        }
        if include_data:
            source["data"] = layer["geojson"]
        sources[source_id(layer)] = source
        paint.extend(paint_layers(layer, index))
    return {
        "version": 8,
        "metadata": {
            "g4c:preview": True,
            "g4c:notice": "交互近似预览；正式出图以 GeoSciML GeoPDF 流程为准",
        },
        "sources": sources,
        "layers": paint,
    }
