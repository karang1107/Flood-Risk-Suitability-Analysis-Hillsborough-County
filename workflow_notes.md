# Workflow Notes — Flood Risk Suitability Analysis

Real-time notes taken during the project. Written as I worked, not cleaned up afterward.

---

## 2023-11-08 — Data sourcing

Getting the FEMA NFHL data was straightforward — downloaded from the FEMA Map Service Center by county. The file for Hillsborough came as a geodatabase (.gdb), not a shapefile, which I wasn't expecting. Opened it in QGIS (File > Open > GeoDatabase) and exported the `S_Fld_Haz_Ar` layer (flood hazard areas) to a shapefile for easier scripting. The .gdb also contains the `S_BFE` layer (base flood elevations as contour lines) which I may use in a follow-up analysis.

LiDAR download: the USGS National Map viewer is finicky. Kept timing out when I tried to download the full county tile set. Eventually used the bulk downloader script from the USGS TNM API instead — much more reliable. Hillsborough County required 12 tiles at 1m resolution; total download ~14GB. Kept the originals in a separate directory outside the project folder (not committing 14GB to git).

---

## 2023-11-09 — Vertical datum issue (the important one)

Spent almost two hours on this. When I overlaid the LiDAR DEM hillshade with the FEMA flood zone polygons, the boundaries didn't line up with the terrain the way I expected. AE zone boundaries were cutting across elevated ridge areas that clearly shouldn't flood.

First thought it was a CRS problem. Checked — both were in EPSG:2236, confirmed by examining the layer properties. The horizontal alignment was fine (roads and rivers matched up).

Then realised I should check the vertical datum. The LiDAR product page said NAVD88 (metres). The FEMA FIRM panel metadata said NGVD29. These are different vertical datums — in Hillsborough County, the difference is about 0.9 feet (0.27m), which is enough to meaningfully affect where a 100-year flood boundary falls.

However: I'm not doing a direct elevation comparison between the LiDAR DEM values and the FEMA Base Flood Elevations (BFEs) in this project. The LiDAR is used for relative elevation and slope only. The FEMA zone is treated as a categorical variable (zone type, not elevation value). So the vertical datum difference doesn't actually affect my outputs here.

Documented this clearly in `docs/crs_decisions.md` because it will matter if this analysis is ever extended to compare actual LiDAR elevations against BFEs (which would require running the VERTCON or NOAA VDatum conversion).

---

## 2023-11-10 — Slope calculation unit mismatch

`r.slope.aspect` in GRASS (called from QGIS Processing Toolbox) returned values of 0.01°–0.08° across most of the county. That's extremely flat — implausibly so even for Hillsborough.

Debugged for a while before realising: the DEM is in EPSG:2236 (US Survey Feet horizontal) but the elevation values are in metres (as delivered by USGS). GRASS assumes horizontal and vertical units match. With feet horizontal and metres vertical, the slope calculation was essentially dividing metre-scale elevation differences by foot-scale distances, making everything look far flatter than it is.

Fix: reprojected the DEM to UTM Zone 17N (EPSG:32617, horizontal units in metres) before running `r.slope.aspect`, then reprojected the slope output back to EPSG:2236 afterward. Slope values then looked realistic (0.1°–6° range, concentrated in the 0.3°–1.5° range which is consistent with published topographic descriptions of Hillsborough County).

This is a known gotcha with GRASS tools and mixed unit CRS. Added a note in `docs/crs_decisions.md`.

---

## 2023-11-11 — FEMA zone data gap

After rasterizing the FEMA zones and running the weighted overlay, noticed a thin diagonal band of NoData cutting through the northeastern part of the county. Opened the FEMA vector layer and zoomed in — there was a small (~150m) gap in polygon coverage along a boundary segment. Looks like a digitizing error in the source FEMA data, possibly a misaligned panel edge between two adjacent FIRM panels.

Options:
1. Leave it — the gap area is small and mostly industrial land.
2. Fill with the adjacent zone value.
3. Buffer and dissolve to close gaps.

Went with option 3 (buffer 10m, dissolve, then re-run rasterization). Resulted in a clean raster with no NoData gaps across the county.

For reference: this kind of panel edge issue is common in NFHL data. The FEMA technical guidance acknowledges that adjacent FIRM panels can have small gaps or overlaps where panel edges meet. Always worth checking the data visually before running analysis.

---

## 2023-11-14 — ArcGIS Pro cross-check

Ran the same weighted overlay in ArcGIS Pro (Spatial Analyst > Weighted Overlay tool) to validate the QGIS result. The inputs, weights, and classification were identical.

Outputs looked almost identical visually. When I ran a raster difference calculation (QGIS output minus ArcGIS output, after resampling to the same grid), ~97.8% of cells showed 0 difference in tier assignment. The ~2.2% difference was entirely along polygon edges and coastlines — classic resampling artifact from the slight grid origin difference between the two software packages.

This is acceptable. The cross-check confirms the QGIS implementation is correct. Documented in README.

---

## 2023-11-15 — Parcel majority vs mean decision

First version of `parcel_aggregation.py` used mean zonal stats. A few anomalous results made me reconsider: a parcel along the Hillsborough River was scored as "Moderate" risk even though visually most of it was sitting inside a FEMA AE zone. Checked the raster — the parcel extended slightly upland, so the mean was being pulled down by the lower-risk upland portion.

Switched to majority rule for the tier assignment. The same parcel was then correctly classified as "Very High." Kept the mean score as a secondary field (useful for sorting and sensitivity analysis) but the primary risk tier label now uses majority.

Also had to decide what to do with parcels where majority returned NULL — happened for very small parcels (< 1 pixel in area) where no pixel centroid fell inside the polygon. Used `all_touched=True` as a fallback for these, which includes any pixel that touches the polygon boundary. About 340 parcels were affected, mostly small road right-of-way parcels.
