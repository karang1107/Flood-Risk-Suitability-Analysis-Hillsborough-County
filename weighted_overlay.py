"""
weighted_overlay.py
-------------------
Combines the four reclassified criteria rasters into a single weighted
composite flood risk score using a simple linear weighted sum:

    flood_risk = (fema_zone    * 0.40)
               + (rel_elev    * 0.30)
               + (drainage    * 0.20)
               + (slope       * 0.10)

Output is a float32 raster (1.0–4.0) and a classified integer raster
(1–4 risk tiers: Low, Moderate, High, Very High).

See docs/weight_rationale.md for full justification of weight choices
and a sensitivity analysis showing how outputs change if weights vary.

Usage:
    python weighted_overlay.py

Dependencies:
    - GDAL/OGR
    - numpy
"""

import os
import numpy as np
from osgeo import gdal

# ── CONFIG ────────────────────────────────────────────────────────────────────

INPUTS = {
    "fema":     ("data/processed/fema_zones_raster.tif",     0.40),
    "rel_elev": ("data/processed/rel_elev_reclassified.tif", 0.30),
    "drainage": ("data/processed/drainage_distance_inv.tif", 0.20),
    "slope":    ("data/processed/slope_reclassified.tif",    0.10),
}

OUTPUT_RAW    = "data/processed/weighted_overlay_raw.tif"
OUTPUT_CLASSED = "data/processed/flood_risk_classified.tif"

NODATA_IN  = 0
NODATA_OUT = -9999.0

# Tier breaks on the 1.0–4.0 scale
TIER_BREAKS = [
    (3.25, 4, "Very High"),
    (2.50, 3, "High"),
    (1.75, 2, "Moderate"),
    (0.00, 1, "Low"),
]

# ── HELPERS ───────────────────────────────────────────────────────────────────

def load_band(path: str) -> tuple:
    """Load raster band as float32 array. Returns (array, dataset)."""
    ds  = gdal.Open(path)
    arr = ds.GetRasterBand(1).ReadAsArray().astype(np.float32)
    return arr, ds


def apply_weighted_overlay(arrays_weights: list, nodata_in: int) -> np.ndarray:
    """
    Compute weighted sum. Any pixel that is NoData in ANY input layer
    is set to NoData in the output — don't want to silently drop a
    criterion for edge pixels.
    """
    result    = np.zeros(arrays_weights[0][0].shape, dtype=np.float32)
    valid_all = np.ones(arrays_weights[0][0].shape, dtype=bool)

    for arr, weight in arrays_weights:
        valid_all &= (arr != nodata_in)
        result    += np.where(arr != nodata_in, arr * weight, 0.0)

    result = np.where(valid_all, result, NODATA_OUT)
    return result


def classify_risk(raw: np.ndarray) -> np.ndarray:
    """Classify continuous 1–4 score into integer tier codes."""
    out = np.full(raw.shape, NODATA_OUT, dtype=np.float32)
    for threshold, tier_code, _ in sorted(TIER_BREAKS, key=lambda x: x[0]):
        out = np.where((raw != NODATA_OUT) & (raw >= threshold), tier_code, out)
    return out.astype(np.uint8)


def write_raster(array: np.ndarray, ref_ds: gdal.Dataset,
                 out_path: str, dtype=gdal.GDT_Float32,
                 nodata=NODATA_OUT) -> None:
    driver = gdal.GetDriverByName("GTiff")
    rows, cols = array.shape
    out_ds = driver.Create(out_path, cols, rows, 1, dtype,
                           options=["COMPRESS=LZW", "TILED=YES"])
    out_ds.SetGeoTransform(ref_ds.GetGeoTransform())
    out_ds.SetProjection(ref_ds.GetProjection())
    band = out_ds.GetRasterBand(1)
    band.WriteArray(array)
    band.SetNoDataValue(nodata)
    band.FlushCache()
    out_ds = None


def print_overlay_stats(raw: np.ndarray, classified: np.ndarray) -> None:
    valid_raw   = raw[raw != NODATA_OUT]
    print(f"\n  Weighted overlay stats (1.0–4.0 scale):")
    print(f"    Min    : {valid_raw.min():.3f}")
    print(f"    Max    : {valid_raw.max():.3f}")
    print(f"    Mean   : {valid_raw.mean():.3f}")
    print(f"    Median : {np.median(valid_raw):.3f}")

    total = (classified != NODATA_OUT).sum()
    print(f"\n  Risk tier pixel distribution:")
    for _, code, label in sorted(TIER_BREAKS, key=lambda x: -x[0]):
        count = (classified == code).sum()
        pct   = count / total * 100 if total > 0 else 0
        bar   = "█" * int(pct / 2)
        print(f"    {label:<12} (tier {code})  {count:>9,} px  ({pct:5.1f}%)  {bar}")


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    print("=== Weighted Overlay: Flood Risk Composite Score ===\n")

    assert abs(sum(w for _, w in INPUTS.values()) - 1.0) < 1e-9, \
        "Weights must sum to 1.0"

    os.makedirs("data/processed", exist_ok=True)

    # Load all criteria
    arrays_weights = []
    ref_ds = None
    for name, (path, weight) in INPUTS.items():
        if not os.path.exists(path):
            raise FileNotFoundError(f"Criterion raster not found: {path}\n"
                                    f"Run criteria_rasterize.py first.")
        arr, ds = load_band(path)
        arrays_weights.append((arr, weight))
        if ref_ds is None:
            ref_ds = ds
        print(f"  Loaded: {name:12s} weight={weight:.2f}  "
              f"valid={((arr != NODATA_IN).sum()):,} pixels")

    # Weighted overlay
    print("\nApplying weighted overlay...")
    raw_overlay = apply_weighted_overlay(arrays_weights, NODATA_IN)

    # Classify
    print("Classifying into risk tiers...")
    classified = classify_risk(raw_overlay)

    # Write outputs
    print(f"\nWriting raw overlay → {OUTPUT_RAW}")
    write_raster(raw_overlay, ref_ds, OUTPUT_RAW,
                 dtype=gdal.GDT_Float32, nodata=NODATA_OUT)

    print(f"Writing classified tiers → {OUTPUT_CLASSED}")
    write_raster(classified, ref_ds, OUTPUT_CLASSED,
                 dtype=gdal.GDT_Byte, nodata=0)

    print_overlay_stats(raw_overlay, classified)

    print(f"\nDone. Next step: run parcel_aggregation.py")


if __name__ == "__main__":
    main()
