"""Test-only profile registration for the generated public synthetic sheet."""
from __future__ import annotations

from pathlib import Path

from geosciml4china.semantics.profile import PROFILES, SheetProfile, write_profile
from geosciml4china.sheets import Sheet, register_sheet


def register_synthetic_sheet(key: str, root: str | Path) -> Sheet:
    root = Path(root).resolve()
    profile = SheetProfile(
        sheet=key, sheet_title="Public synthetic 11-layer sheet",
        center_lat_hint=39.5, bbox_margin_frac=0.05,
        aux_filter="断层辅助点", b_symbol_raw=1894,
        b_dip_offset_deg=0.0, char_dists={}, b_angle_remap_deg=0.0,
        color_mapping=f"output/geosciml/{key}_style_generated.json",
        fault_styles=f"output/geosciml/{key}_fault_styles_generated.json",
        svg_pattern_registry="", assoc_csv=f"fault_aux_{key}.csv",
        entities_csv=f"fault_entities_{key}.csv",
        anomaly_csv="_fault_aux_anomalies.csv",
        render_themes=[], l1_stages=[], verify_stages=[],
    )
    PROFILES[key] = profile
    sheet = Sheet(
        key=key, code="PUBLIC-SYNTHETIC", title="Public synthetic 11-layer sheet",
        root=root, aux_pairs_csv=f"fault_aux_number_1894_pairs_{key}.csv",
        aux_assoc_csv=profile.assoc_csv, aux_triplets_csv=f"_fault_triplets_{key}.csv",
        calibration_csv="_gzbd_calibration_report.csv",
        render_target_crs="EPSG:32643",
    )
    register_sheet(sheet)
    write_profile(key, root)
    return sheet
