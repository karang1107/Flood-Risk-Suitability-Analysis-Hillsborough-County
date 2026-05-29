"""
dem_preprocessing.py
--------------------
Prepares the USGS 3DEP LiDAR-derived DEM for use in the flood risk
weighted overlay:

  1. Mosaics multiple LiDAR tiles covering Hillsborough County
  2. Reprojects from NAD83 geographic (EPSG:4269) to Florida State
     Plane East (EPSG:2236), resampling to 5m resolution
  3. Clips to county boundary
  4. Calculates relative elevation (each cell minus neighbourhood mean)
     using a 200m radius focal mean — this highlights topographic lows
     that collect water regardless of absolute elevation

Vertical datum note:
    The USGS 3DEP LiDAR for this area is in NAVD88 (metres). FEMA BFEs
    are also NAVD88. No vertical datum conversion is required.
    If you're using older LiDAR (pre-2000), check whether it's NGVD29 —
    the difference in Florida ranges from 0.3m to 1.1m and matters for
    flood elevation comparisons.

Usage:
    python dem_preprocessing.py

Dependencies:
    - GDAL/OGR Python bindings
    - numpy
    - scipy (for focal mean)
"""

import os
import glob
import numpy as np
from scipy.ndimage import uniform_filter
from osgeo import gdal, ogr

# ── CONFIG ────────────────────────────────────────────────────────────────────

LIDAR_DIR       = "data/raw/lidar/"
COUNTY_BOUNDARY = "data/raw/admin/hillsborough_county_boundary.shp"
OUTPUT_DEM      = "data/processed/dem_statep_ft.tif"
OUTPUT_REL_ELEV = "data/processed/dem_relative_elevation.tif"

TARGET_EPSG    = 2236
OUTPUT_RES_M   = 5          # 5m output resolution
FOCAL_RADIUS_M = 200        # radius for neighbourhood mean (metres)
NODATA_OUT     = -9999.0

# ── HELPERS ───────────────────────────────────────────────────────────────────

def mosaic_tiles(tile_dir: str, out_path: str) -> str:
    """
    Find all GeoTIFF tiles in tile_dir and mosaic them into a single VRT,
    then translate to GeoTIFF. Returns path to mosaicked file.
    """
    tiles = glob.glob(os.path.join(tile_dir, "*.tif")) + \
            glob.glob(os.path.join(tile_dir, "*.TIF"))

    if not tiles:
        raise FileNotFoundError(f"No GeoTIFF tiles found in {tile_dir}")

    print(f"  Found {len(tiles)} LiDAR tiles")

    vrt_path = out_path.replace(".tif", "_mosaic.vrt")
    vrt_opts = gdal.BuildVRTOptions(resampleAlg="bilinear")
    gdal.BuildVRT(vrt_path, tiles, options=vrt_opts)

    # Translate VRT to compressed GeoTIFF
    translate_opts = gdal.TranslateOptions(
        format="GTiff",
        creationOptions=["COMPRESS=LZW", "TILED=YES", "BIGTIFF=YES"]
    )
    gdal.Translate(out_path, vrt_path, options=translate_opts)
    os.remove(vrt_path)

    print(f"  Mosaic written → {out_path}")
    return out_path


def reproject_and_clip(src_path: str, dst_path: str, boundary_shp: str,
                       epsg: int, res_m: float) -> None:
    """
    Reproject raster to target EPSG at specified resolution, then clip
    to the county boundary polygon using gdalwarp cutline.
    """
    warp_opts = gdal.WarpOptions(
        dstSRS=f"EPSG:{epsg}",
        xRes=res_m,
        yRes=res_m,
        resampleAlg=gdal.GRA_Bilinear,
        cutlineDSName=boundary_shp,
        cropToCutline=True,
        dstNodata=NODATA_OUT,
        creationOptions=["COMPRESS=LZW", "TILED=YES", "BIGTIFF=YES"]
    )
    gdal.Warp(dst_path, src_path, options=warp_opts)
    print(f"  Reprojected and clipped → {dst_path}")


def calculate_relative_elevation(dem_path: str, out_path: str,
                                  radius_m: float, res_m: float) -> None:
    """
    Calculate relative elevation = DEM - focal mean(DEM, radius).

    This highlights topographic lows (negative values) and highs
    (positive values) relative to their immediate surroundings —
    much more useful for flood risk than raw elevation.

    The focal mean radius is converted from metres to pixels based on
    the DEM resolution.
    """
    ds = gdal.Open(dem_path)
    band = ds.GetRasterBand(1)
    dem = band.ReadAsArray().astype(np.float32)
    nodata = band.GetNoDataValue() or NODATA_OUT

    valid_mask = dem != nodata

    # Replace nodata with NaN for the focal mean calculation
    dem_nan = np.where(valid_mask, dem, np.nan)

    # Focal mean using uniform filter (square kernel approximation)
    # Convert radius to pixel count
    radius_px = int(radius_m / res_m)
    kernel_size = radius_px * 2 + 1

    print(f"  Focal mean kernel: {kernel_size}x{kernel_size} pixels ({radius_m}m radius)")

    # For NaN-safe focal mean, use a two-pass approach:
    # pass 1: sum of valid values, pass 2: count of valid values
    nan_to_zero = np.where(valid_mask, dem, 0.0)
    valid_float = valid_mask.astype(np.float32)

    focal_sum   = uniform_filter(nan_to_zero, size=kernel_size, mode="reflect")
    focal_count = uniform_filter(valid_float,  size=kernel_size, mode="reflect") * (kernel_size ** 2)

    # Avoid division by zero
    focal_mean = np.where(focal_count > 0, focal_sum * (kernel_size**2) / focal_count, np.nan)

    rel_elev = np.where(valid_mask, dem_nan - focal_mean, NODATA_OUT).astype(np.float32)

    # Write output
    driver = gdal.GetDriverByName("GTiff")
    rows, cols = rel_elev.shape
    out_ds = driver.Create(out_path, cols, rows, 1, gdal.GDT_Float32,
                           options=["COMPRESS=LZW", "TILED=YES"])
    out_ds.SetGeoTransform(ds.GetGeoTransform())
    out_ds.SetProjection(ds.GetProjection())
    out_band = out_ds.GetRasterBand(1)
    out_band.WriteArray(rel_elev)
    out_band.SetNoDataValue(NODATA_OUT)
    out_band.FlushCache()
    out_ds = None

    # Stats
    valid_vals = rel_elev[rel_elev != NODATA_OUT]
    print(f"  Relative elevation stats (metres):")
    print(f"    Min  : {valid_vals.min():.2f}   (topographic low)")
    print(f"    Max  : {valid_vals.max():.2f}   (topographic high)")
    print(f"    Mean : {valid_vals.mean():.2f}")
    print(f"  Written → {out_path}")


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    print("=== DEM Preprocessing: LiDAR → Relative Elevation ===\n")

    os.makedirs("data/processed", exist_ok=True)

    # Step 1: Mosaic tiles
    print("Step 1: Mosaicking LiDAR tiles...")
    mosaic_path = OUTPUT_DEM.replace(".tif", "_raw_mosaic.tif")
    mosaic_tiles(LIDAR_DIR, mosaic_path)

    # Step 2: Reproject and clip
    print("\nStep 2: Reprojecting to EPSG:2236 (5m resolution) and clipping to county...")
    reproject_and_clip(mosaic_path, OUTPUT_DEM, COUNTY_BOUNDARY,
                       TARGET_EPSG, OUTPUT_RES_M)

    # Step 3: Relative elevation
    print("\nStep 3: Calculating relative elevation (200m focal mean)...")
    calculate_relative_elevation(OUTPUT_DEM, OUTPUT_REL_ELEV,
                                  FOCAL_RADIUS_M, OUTPUT_RES_M)

    # Cleanup mosaic
    if os.path.exists(mosaic_path):
        os.remove(mosaic_path)
        print(f"\n  Cleaned up temporary mosaic.")

    print(f"\nDone.")
    print(f"  DEM (projected)       : {OUTPUT_DEM}")
    print(f"  Relative elevation    : {OUTPUT_REL_ELEV}")


if __name__ == "__main__":
    main()
