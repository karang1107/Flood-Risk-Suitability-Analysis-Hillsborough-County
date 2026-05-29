"""
criteria_rasterize.py
---------------------
Prepares the two vector-based criteria layers for the weighted overlay:

  1. FEMA flood zones → rasterized to 1-4 risk scale
  2. Drainage infrastructure → Euclidean distance raster, inverted + scaled

Also reclassifies the DEM-derived criteria (relative elevation, slope)
from continuous values to the 1-4 integer scale used in the overlay.

All output rasters are snapped to the same grid as the DEM
(origin, resolution, extent) to ensure pixel-perfect alignment in the
weighted overlay step.

Usage:
    python criteria_rasterize.py

Dependencies:
    - GDAL/OGR
    - numpy
"""

import os
import numpy as np
from osgeo import gdal, ogr

# ── CONFIG ────────────────────────────────────────────────────────────────────

# Reference grid (all outputs snapped to this)
REFERENCE_DEM    = "data/processed/dem_statep_ft.tif"

# Inputs
FEMA_ZONES_SHP   = "data/raw/fema/S_Fld_Haz_Ar.shp"          # NFHL flood zone polygons
DRAINAGE_SHP     = "data/raw/admin/drainage_infrastructure.gpkg"
REL_ELEV_RASTER  = "data/processed/dem_relative_elevation.tif"
SLOPE_RASTER     = "data/processed/slope_pct.tif"             # from GRASS r.slope.aspect

# Outputs
OUT_FEMA         = "data/processed/fema_zones_raster.tif"
OUT_DRAINAGE     = "data/processed/drainage_distance_inv.tif"
OUT_REL_ELEV_RC  = "data/processed/rel_elev_reclassified.tif"
OUT_SLOPE_RC     = "data/processed/slope_reclassified.tif"

NODATA_OUT = 0   # Using 0 so NoData cells don't carry weight in overlay

# FEMA zone → risk score mapping
# FLD_ZONE field values from NFHL attribute table
FEMA_ZONE_SCORES = {
    "AE": 4, "AO": 4, "AH": 4, "VE": 4, "V": 4,  # SFHA high risk
    "A":  3,                                         # SFHA no BFE
    "X":  2,                                         # 0.2% annual chance (shaded X)
    "D":  1,                                         # undetermined
}
# Default for unshaded X and anything else
FEMA_DEFAULT_SCORE = 1

# ── HELPERS ───────────────────────────────────────────────────────────────────

def get_reference_grid(ref_path: str):
    """Return (geotransform, projection, cols, rows) from reference raster."""
    ds = gdal.Open(ref_path)
    gt   = ds.GetGeoTransform()
    proj = ds.GetProjection()
    cols = ds.RasterXSize
    rows = ds.RasterYSize
    ds = None
    return gt, proj, cols, rows


def rasterize_fema(shp_path: str, out_path: str, gt, proj, cols, rows) -> None:
    """
    Rasterize FEMA flood zone polygons to 1-4 risk scale.
    Uses GDAL RasterizeLayer with ATTRIBUTE option — requires a pre-calculated
    integer score field on the vector layer.
    First adds a 'risk_score' field, populates it, then rasterizes.
    """
    # Open source
    src_ds = ogr.Open(shp_path, 1)  # 1 = update mode
    layer  = src_ds.GetLayer()

    # Add risk_score field if not present
    field_names = [field.GetName() for field in layer.schema]
    if "risk_score" not in field_names:
        field_defn = ogr.FieldDefn("risk_score", ogr.OFTInteger)
        layer.CreateField(field_defn)

    # Populate risk_score based on FLD_ZONE
    layer.ResetReading()
    for feature in layer:
        zone = feature.GetField("FLD_ZONE")
        if zone is None:
            score = FEMA_DEFAULT_SCORE
        else:
            zone_clean = zone.strip().upper().split()[0]  # handle "X Protected"
            # Distinguish shaded X (0.2% flood) from unshaded X (minimal risk)
            # NFHL uses ZONE_SUBTY field for this distinction
            subty = feature.GetField("ZONE_SUBTY") or ""
            if zone_clean == "X" and "0.2" in subty:
                score = 2
            else:
                score = FEMA_ZONE_SCORES.get(zone_clean, FEMA_DEFAULT_SCORE)
        feature.SetField("risk_score", score)
        layer.SetFeature(feature)

    src_ds.SyncToDisk()

    # Rasterize
    driver = gdal.GetDriverByName("GTiff")
    out_ds = driver.Create(out_path, cols, rows, 1, gdal.GDT_Byte,
                           options=["COMPRESS=LZW"])
    out_ds.SetGeoTransform(gt)
    out_ds.SetProjection(proj)
    out_ds.GetRasterBand(1).Fill(FEMA_DEFAULT_SCORE)  # fill with default before rasterize
    out_ds.GetRasterBand(1).SetNoDataValue(NODATA_OUT)

    gdal.RasterizeLayer(out_ds, [1], layer, options=["ATTRIBUTE=risk_score"])
    out_ds = None
    src_ds = None

    print(f"  FEMA zones rasterized → {out_path}")


def rasterize_drainage_distance(shp_path: str, out_path: str,
                                 gt, proj, cols, rows) -> None:
    """
    1. Rasterize drainage infrastructure points/lines (proximity source)
    2. Run gdal.ComputeProximity to get Euclidean distance raster
    3. Invert and rescale to 1-4 (far from drainage = higher score = higher risk)
    """
    src_ds = ogr.Open(shp_path)
    layer  = src_ds.GetLayer()

    # Step 1: burn drainage layer as binary source raster
    driver    = gdal.GetDriverByName("MEM")
    source_ds = driver.Create("", cols, rows, 1, gdal.GDT_Byte)
    source_ds.SetGeoTransform(gt)
    source_ds.SetProjection(proj)
    source_ds.GetRasterBand(1).Fill(0)
    gdal.RasterizeLayer(source_ds, [1], layer, burn_values=[1])

    # Step 2: proximity
    prox_driver = gdal.GetDriverByName("MEM")
    prox_ds     = prox_driver.Create("", cols, rows, 1, gdal.GDT_Float32)
    prox_ds.SetGeoTransform(gt)
    prox_ds.SetProjection(proj)

    gdal.ComputeProximity(
        source_ds.GetRasterBand(1),
        prox_ds.GetRasterBand(1),
        options=["DISTUNITS=GEO", "NODATA=-1"]
    )

    dist = prox_ds.GetRasterBand(1).ReadAsArray().astype(np.float32)

    # Step 3: invert + rescale to 1-4
    # Distance range: ~0m (on drainage) to ~2000m+ (far from drainage)
    # Clip at 1500m — beyond this, additional distance adds little risk information
    dist_clipped = np.clip(dist, 0, 1500)
    dist_norm    = dist_clipped / 1500.0                 # 0=near, 1=far
    dist_scaled  = 1 + (dist_norm * 3.0)                 # 1=near(low risk), 4=far(high risk)
    dist_int     = np.round(dist_scaled).astype(np.uint8)
    dist_int     = np.clip(dist_int, 1, 4)

    # Write
    out_driver = gdal.GetDriverByName("GTiff")
    out_ds = out_driver.Create(out_path, cols, rows, 1, gdal.GDT_Byte,
                               options=["COMPRESS=LZW"])
    out_ds.SetGeoTransform(gt)
    out_ds.SetProjection(proj)
    out_band = out_ds.GetRasterBand(1)
    out_band.WriteArray(dist_int)
    out_band.SetNoDataValue(NODATA_OUT)
    out_ds = None

    print(f"  Drainage distance (inverted, 1-4) → {out_path}")


def reclassify_continuous(in_path: str, out_path: str,
                           breaks: list, scores: list) -> None:
    """
    Reclassify a continuous raster using breakpoints.
    breaks: list of upper bounds for each class [b1, b2, b3, b4]
    scores: list of integer scores [s1, s2, s3, s4]
    Values <= breaks[0] → scores[0], etc.
    """
    ds = gdal.Open(in_path)
    arr = ds.GetRasterBand(1).ReadAsArray().astype(np.float32)
    nodata = ds.GetRasterBand(1).GetNoDataValue()

    out = np.full(arr.shape, NODATA_OUT, dtype=np.uint8)
    valid = (arr != nodata) if nodata is not None else np.ones(arr.shape, bool)

    # Apply breaks from lowest to highest score
    for i, (upper, score) in enumerate(zip(breaks, scores)):
        if i == 0:
            mask = valid & (arr <= upper)
        elif i == len(breaks) - 1:
            mask = valid & (arr > breaks[i-1])
        else:
            mask = valid & (arr > breaks[i-1]) & (arr <= upper)
        out = np.where(mask, score, out)

    driver = gdal.GetDriverByName("GTiff")
    rows, cols = out.shape
    out_ds = driver.Create(out_path, cols, rows, 1, gdal.GDT_Byte,
                           options=["COMPRESS=LZW"])
    out_ds.SetGeoTransform(ds.GetGeoTransform())
    out_ds.SetProjection(ds.GetProjection())
    ob = out_ds.GetRasterBand(1)
    ob.WriteArray(out)
    ob.SetNoDataValue(NODATA_OUT)
    out_ds = None
    ds = None
    print(f"  Reclassified → {out_path}")


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    print("=== Criteria Layer Preparation ===\n")

    gt, proj, cols, rows = get_reference_grid(REFERENCE_DEM)
    print(f"Reference grid: {cols}x{rows} pixels, EPSG:2236, 5m resolution\n")

    # Criterion 1: FEMA zones
    print("Criterion 1: Rasterizing FEMA flood zones (1-4 scale)...")
    rasterize_fema(FEMA_ZONES_SHP, OUT_FEMA, gt, proj, cols, rows)

    # Criterion 2: Drainage distance
    print("\nCriterion 2: Drainage infrastructure distance (inverted, 1-4)...")
    rasterize_drainage_distance(DRAINAGE_SHP, OUT_DRAINAGE, gt, proj, cols, rows)

    # Criterion 3: Relative elevation → 1-4
    # Breaks: very low (<-1.5m), low (-1.5 to -0.3m), neutral (-0.3 to 0.5m), high (>0.5m)
    # Higher score = lower elevation relative to surroundings = higher flood risk
    print("\nCriterion 3: Reclassifying relative elevation...")
    reclassify_continuous(
        REL_ELEV_RASTER, OUT_REL_ELEV_RC,
        breaks=[-1.5, -0.3, 0.5, 99],
        scores=[4,     3,    2,   1]
    )

    # Criterion 4: Slope → 1-4
    # Flat terrain drains poorly = higher flood risk
    # Breaks: <0.5°, 0.5-1.5°, 1.5-3°, >3°
    print("\nCriterion 4: Reclassifying slope...")
    reclassify_continuous(
        SLOPE_RASTER, OUT_SLOPE_RC,
        breaks=[0.5, 1.5, 3.0, 999],
        scores=[4,   3,   2,   1]
    )

    print("\nAll criteria layers prepared.")
    print("Next step: run weighted_overlay.py")


if __name__ == "__main__":
    main()
