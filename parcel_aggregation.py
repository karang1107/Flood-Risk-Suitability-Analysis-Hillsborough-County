"""
parcel_aggregation.py
---------------------
Aggregates the pixel-level flood risk classification to parcel polygons
using a MAJORITY rule zonal statistic.

Majority rule is used instead of mean because a parcel that is mostly
in a Very High risk zone should be labelled Very High — averaging would
understate the risk for parcels that straddle zone boundaries.

Also joins selected property appraiser attribute fields (land use code,
assessed value, owner type) to the risk output so planners can filter
and prioritise by property characteristics.

Output: parcels_risk_scores.gpkg — parcel polygons with risk tier,
raw overlay score, and property attributes.

Usage:
    python parcel_aggregation.py

Dependencies:
    - geopandas
    - rasterstats  (pip install rasterstats)
    - pandas
    - numpy
"""

import os
import numpy as np
import pandas as pd
import geopandas as gpd
from rasterstats import zonal_stats

# ── CONFIG ────────────────────────────────────────────────────────────────────

PARCELS_SHP       = "data/raw/parcels/hillsborough_parcels_2023.shp"
RISK_RASTER_RAW   = "data/processed/weighted_overlay_raw.tif"
RISK_RASTER_CLASS = "data/processed/flood_risk_classified.tif"
OUTPUT_GPKG       = "data/processed/parcels_risk_scores.gpkg"
OUTPUT_CSV        = "outputs/data/parcel_risk_scores.csv"

NODATA_RASTER = -9999.0
TARGET_CRS    = "EPSG:2236"

TIER_LABELS = {4: "Very High", 3: "High", 2: "Moderate", 1: "Low", 0: "No Data"}

# Property appraiser fields to keep in output
PA_FIELDS = [
    "PARCELID",     # Parcel ID
    "OWNNAME",      # Owner name
    "DESCRIPT",     # Land use description
    "JV",           # Just (assessed) value
    "LUC",          # Land use code
    "ACREAGE",      # Parcel area in acres
]

# ── HELPERS ───────────────────────────────────────────────────────────────────

def load_parcels(shp_path: str, target_crs: str) -> gpd.GeoDataFrame:
    """Load parcel shapefile, reproject if needed, drop null geometries."""
    gdf = gpd.read_file(shp_path)
    null_geom = gdf.geometry.isna().sum()
    if null_geom > 0:
        print(f"  WARNING: dropping {null_geom} parcels with null geometry")
        gdf = gdf[~gdf.geometry.isna()].copy()

    if gdf.crs.to_epsg() != int(target_crs.split(":")[1]):
        print(f"  Reprojecting parcels from {gdf.crs} → {target_crs}")
        gdf = gdf.to_crs(target_crs)

    # Fix invalid geometries — common in county parcel data
    invalid = (~gdf.geometry.is_valid).sum()
    if invalid > 0:
        print(f"  Fixing {invalid} invalid geometries with buffer(0)")
        gdf["geometry"] = gdf.geometry.buffer(0)

    print(f"  Parcels loaded: {len(gdf):,}  CRS: {gdf.crs.to_epsg()}")
    return gdf


def run_majority_zonal_stats(gdf: gpd.GeoDataFrame,
                              raster_path: str,
                              prefix: str) -> gpd.GeoDataFrame:
    """
    Run zonal_stats with majority stat.
    rasterstats returns a list of dicts — one per feature.
    """
    print(f"  Running zonal stats (majority) on {raster_path}...")
    stats = zonal_stats(
        gdf,
        raster_path,
        stats=["majority", "mean"],
        nodata=NODATA_RASTER,
        all_touched=False  # only pixels whose centre falls in parcel
    )

    majority_vals = [s.get("majority") for s in stats]
    mean_vals     = [s.get("mean")     for s in stats]

    gdf[f"{prefix}_majority"] = majority_vals
    gdf[f"{prefix}_mean"]     = mean_vals
    return gdf


def assign_tier_labels(gdf: gpd.GeoDataFrame, majority_field: str,
                        label_field: str) -> gpd.GeoDataFrame:
    gdf[label_field] = gdf[majority_field].map(
        lambda v: TIER_LABELS.get(int(v) if v is not None else 0, "No Data")
    )
    return gdf


def print_parcel_summary(gdf: gpd.GeoDataFrame) -> None:
    total = len(gdf)
    print(f"\n  Parcel risk tier distribution (n={total:,}):")
    for code in [4, 3, 2, 1, 0]:
        label = TIER_LABELS[code]
        count = (gdf["risk_tier"] == label).sum()
        pct   = count / total * 100
        bar   = "█" * int(pct / 3)
        print(f"    {label:<12} {count:>8,} parcels  ({pct:5.1f}%)  {bar}")

    # Top 10 highest-value parcels in Very High tier
    vh = gdf[gdf["risk_tier"] == "Very High"].copy()
    if "JV" in vh.columns and len(vh) > 0:
        print(f"\n  Top 5 assessed-value parcels in Very High tier:")
        top = vh.nlargest(5, "JV")[["PARCELID", "DESCRIPT", "JV", "risk_score_mean"]]
        print(top.to_string(index=False))


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    print("=== Parcel Aggregation: Pixel Risk → Parcel Risk ===\n")

    os.makedirs("outputs/data", exist_ok=True)

    # Step 1: Load parcels
    print("Step 1: Loading parcel boundaries...")
    gdf = load_parcels(PARCELS_SHP, TARGET_CRS)

    # Step 2: Majority zonal stats for classified tier
    print("\nStep 2: Zonal statistics — classified risk tier (majority)...")
    gdf = run_majority_zonal_stats(gdf, RISK_RASTER_CLASS, "risk_tier_code")

    # Step 3: Mean zonal stats for raw overlay score
    print("\nStep 3: Zonal statistics — raw overlay score (mean)...")
    stats_raw = zonal_stats(
        gdf, RISK_RASTER_RAW,
        stats=["mean"], nodata=NODATA_RASTER, all_touched=False
    )
    gdf["risk_score_mean"] = [s.get("mean") for s in stats_raw]

    # Step 4: Assign tier labels
    print("\nStep 4: Assigning risk tier labels...")
    gdf = assign_tier_labels(gdf, "risk_tier_code_majority", "risk_tier")

    # Step 5: Keep only relevant fields
    keep_fields = [f for f in PA_FIELDS if f in gdf.columns]
    keep_fields += ["risk_tier_code_majority", "risk_score_mean", "risk_tier", "geometry"]
    gdf = gdf[[f for f in keep_fields if f in gdf.columns]]

    # Rename for clarity
    gdf = gdf.rename(columns={"risk_tier_code_majority": "risk_tier_code"})

    # Step 6: Save GeoPackage
    print(f"\nStep 5: Saving GeoPackage → {OUTPUT_GPKG}")
    gdf.to_file(OUTPUT_GPKG, layer="parcels_risk_scores", driver="GPKG")

    # Step 7: Export CSV (no geometry)
    print(f"Step 6: Exporting CSV → {OUTPUT_CSV}")
    csv_cols = [c for c in gdf.columns if c != "geometry"]
    gdf[csv_cols].to_csv(OUTPUT_CSV, index=False)

    print_parcel_summary(gdf)

    print(f"\nDone.")
    print(f"  GeoPackage : {OUTPUT_GPKG}")
    print(f"  CSV        : {OUTPUT_CSV}")
    print(f"\nNext step: run validation_analysis.py")


if __name__ == "__main__":
    main()
