"""DecisionStore-aware mirror contact filtering regressions."""
from types import SimpleNamespace

import geopandas as gpd
from shapely.geometry import LineString

from geosciml4china.calibrate.decisions import DecisionRecord
from geosciml4china.render.mirror import filter_contact_l1


def _row(idx, code, label, verdict="标定通过", status="normal"):
    return {"_src_id": idx, "GZBD_eff": code, "sem_label": label,
            "verdict": verdict, "status": status,
            "geometry": LineString([(idx, 0), (idx + 0.001, 0.001)])}


def test_mirror_filter_retains_unresolved_and_earned_semantics(tmp_path):
    rows = [
        _row(0, "10", "断层接触存疑（重合不足）", "分歧未裁定"),
        _row(1, "00", "水体边界"),
        _row(2, "81", "冰雪区界线"),
        _row(3, "00", "水体边界"),
        _row(4, "01", "整合接触"),
        _row(5, "01", "整合接触", verdict=None),
        _row(6, "10", "断层接触（断裂界线）"),
        _row(7, "81", "水体边界"),
    ]
    semantics = ["", "侵入接触", "冰雪区界线", "水体边界", "整合接触",
                 "整合接触", "断层接触（断裂界线）", "第四系界线"]
    records = {}
    products = {}
    for row, semantic in zip(rows, semantics):
        idx = row["_src_id"]
        status = "unresolved" if idx == 0 else "resolved"
        record = DecisionRecord(
            domain="GZBD", feature_id=idx, native_code=row["GZBD_eff"],
            calibrated_code=row["GZBD_eff"], semantic=semantic, status=status,
            candidates=("整合接触", "侵入接触") if idx == 0 else (semantic,),
            source="unresolved" if idx == 0 else "self_support",
            review_required=idx == 0).with_hash()
        records[idx] = record
        from geosciml4china.calibrate.codebook import _project_record_product
        products[str(idx)] = _project_record_product(record, {"GZBD": {}})

    def require(domain, idx):
        if domain != "GZBD" or idx not in records:
            raise ValueError(f"DecisionRecord missing {domain} idx={idx}")
        return records[idx]

    store = SimpleNamespace(get=lambda domain, idx: records[idx], require=require)
    cb = {"codes": {"GZBD": {}}, "decision_products": {"GZBD": products}}
    frame = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
    filtered = filter_contact_l1(frame, "mirrorfilter", tmp_path, store=store, cb=cb)
    assert filtered["_src_id"].tolist() == [0, 1, 4, 7]
