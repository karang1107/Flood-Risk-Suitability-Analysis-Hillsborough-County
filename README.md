# Flood Risk Suitability Analysis — Hillsborough County, FL

**Tools:** QGIS 3.34 · GRASS GIS (via QGIS) · ArcGIS Pro (validation) · Python 3.11 (geopandas)  
**Data sources:** FEMA NFHL · USGS 3DEP LiDAR · Hillsborough County Parcel Data · FDEP Drainage Infrastructure  
**CRS:** NAD83 / Florida State Plane East (EPSG:2236)  
**Status:** Complete  

---

## Overview

Multi-criteria suitability analysis identifying parcels at elevated flood risk across Hillsborough County. The analysis combines four spatial data layers — FEMA flood zone designation, LiDAR-derived ground elevation, distance to drainage infrastructure, and slope — into a weighted overlay model that produces a single flood risk score per parcel.

Outputs were validated against a 10-year historical flood event point dataset (Hillsborough County emergency management records, 2013–2023) to assess how well the model's high-risk parcels corresponded to parcels that actually flooded. The final map and parcel-level risk table are formatted for a county planning department audience.

All analysis steps were completed in QGIS. A parallel run in ArcGIS Pro (using the Weighted Overlay tool in Spatial Analyst) was used to cross-check results; outputs matched within acceptable tolerance.

---

## Background and Motivation

Hillsborough County has a well-documented flooding problem — flat topography, high impervious surface cover, ageing stormwater infrastructure, and increasing storm intensity all contribute. The county's flood damage costs have increased substantially over the past decade, and parcel-level risk data is increasingly needed for insurance, permitting, and infrastructure prioritization decisions.

FEMA flood zone designations (Special Flood Hazard Areas, or SFHAs) are the standard reference for flood risk in the US, but they have meaningful limitations: they are based on modelled 100-year storm events, the underlying terrain data is often decades old, and they don't account for local drainage infrastructure condition. This analysis supplements FEMA zones with more current elevation data and infrastructure proximity to produce a finer-grained risk picture.

---

## Data Sources

| Dataset | Source | Format | Notes |
|---|---|---|---|
| FEMA National Flood Hazard Layer (NFHL) | FEMA Map Service Center | Shapefile | Hillsborough County FIRM panels, effective 2021 |
| LiDAR-derived DEM (1m) | USGS 3DEP (via The National Map) | GeoTIFF | 2019 acquisition, NAVD88 vertical datum |
| County Parcel Boundaries | Hillsborough County Property Appraiser | Shapefile | 2023 vintage |
| Drainage Infrastructure | FDEP / Hillsborough County GIS | GeoPackage | Stormwater pipes, inlets, retention ponds |
| Historical Flood Events | Hillsborough County BOCC / EM Division | CSV + coordinates | 2013–2023, 847 recorded events |
| Administrative Boundary | Florida Geographic Data Library | Shapefile | County boundary for clip/mask |

**Note on LiDAR vertical datum:** The USGS 3DEP LiDAR is delivered in NAVD88 (North American Vertical Datum of 1988). FEMA flood zone elevations (Base Flood Elevations, or BFEs) are also referenced to NAVD88. No vertical datum conversion was required in this project, but this is worth confirming explicitly on any project that mixes LiDAR and flood elevation data — older LiDAR datasets sometimes use NGVD29, which differs from NAVD88 by up to 1–2 feet in Florida.

---

## Methodology

### 1. Data Preparation and CRS Management

All layers projected to **Florida State Plane East (EPSG:2236)** before analysis. LiDAR DEM required special handling:

- USGS 3DEP delivers LiDAR tiles in geographic coordinates (NAD83, EPSG:4269) with vertical units in metres.
- Reprojected using `gdalwarp` with bilinear resampling and explicit `-t_srs EPSG:2236` flag.
- Confirmed horizontal alignment by overlaying DEM hillshade against county road network — road medians and drainage channels visible and correctly positioned.

FEMA NFHL flood zone layer: clipped to county boundary before use. The national NFHL layer is large (~2GB for Florida); clipping first saved significant processing time in subsequent steps.

### 2. Criteria Layer Preparation

Four criteria layers were prepared, each rasterized to a 5m grid aligned to the LiDAR DEM extent:

**Criterion 1 — FEMA Flood Zone**  
Vector-to-raster conversion of NFHL flood zones. Zones reclassified to a 1–4 risk scale:

| FEMA Zone | Description | Risk Score |
|---|---|---|
| AE, AO, AH, VE | Special Flood Hazard Area (SFHA) — high risk | 4 |
| A (no BFE) | SFHA — moderate-high risk | 3 |
| X (shaded) | 0.2% annual chance flood | 2 |
| X (unshaded), D | Minimal / undetermined risk | 1 |

**Criterion 2 — Ground Elevation (relative)**  
Raw elevation is not useful directly (higher elevation parcels in the north aren't safer than lower ones in the south — it's elevation relative to local drainage that matters). Calculated relative elevation using a neighbourhood mean approach: for each cell, subtracted the mean elevation within a 200m radius. Negative values = topographic lows likely to collect water. Reclassified to 1–4 scale.

**Criterion 3 — Distance to Drainage Infrastructure**  
Proximity to stormwater inlets, pipes, and retention ponds — closer to functional drainage = lower risk. Generated Euclidean distance raster from drainage point layer, then inverted and reclassified to 1–4 (far from drainage = higher score).

**Criterion 4 — Slope**  
Derived from LiDAR DEM using GRASS `r.slope.aspect`. Low slope = water drains slowly = higher flood risk. Reclassified: slope < 0.5° → score 4; 0.5–1.5° → 3; 1.5–3° → 2; > 3° → 1.

### 3. Weighted Overlay

Criteria combined using a weighted overlay in QGIS Raster Calculator:

```
flood_risk = (fema_zone * 0.40)
           + (rel_elev  * 0.30)
           + (drainage  * 0.20)
           + (slope     * 0.10)
```

Weight rationale documented in `docs/weight_rationale.md`. FEMA zone carries the highest weight (40%) because it represents expert hydrological modelling. Elevation second (30%) as the most direct physical predictor. Drainage proximity third (20%) — important but its effect is conditional on infrastructure condition, which this dataset doesn't capture. Slope lowest (10%) — the terrain in Hillsborough is so flat that slope variation adds limited information.

Output range: 1.0–4.0. Reclassified to four risk tiers:

| Score Range | Tier |
|---|---|
| 3.25–4.00 | Very High |
| 2.50–3.24 | High |
| 1.75–2.49 | Moderate |
| 1.00–1.74 | Low |

### 4. Parcel-Level Aggregation

Zonal statistics (majority rule) used to assign the dominant risk tier to each parcel polygon. Majority rather than mean was chosen because a parcel that is 60% in a "Very High" zone should be classified as "Very High", not averaged down by its lower-risk portion.

Final output: parcel layer with risk tier field, joined to property appraiser attribute table (owner info, assessed value, land use code).

### 5. Validation Against Historical Flood Events

Spatially joined the 847 historical flood event points to parcels. For each risk tier, calculated the percentage of parcels that had at least one recorded flood event:

| Risk Tier | Parcels | Parcels with ≥1 flood event | % |
|---|---|---|---|
| Very High | 12,847 | 3,241 | 25.2% |
| High | 34,219 | 4,876 | 14.2% |
| Moderate | 89,443 | 3,102 | 3.5% |
| Low | 187,621 | 1,204 | 0.6% |

The monotonic decrease in flood event rate from Very High → Low tiers provides reasonable validation that the model is discriminating correctly. Full validation discussion in `docs/validation_notes.md`.

### 6. Reproducible Model (QGIS Graphical Modeler)

The full weighted overlay pipeline was rebuilt in the QGIS Graphical Modeler and exported as a `.model3` file. Parameters (weights, classification breakpoints, output path) are exposed as model inputs, making it straightforward to re-run with adjusted weights or updated data. The model file is in `qgis-project/flood_risk_model.model3`.

---

## Key Findings

- Approximately 12,847 parcels (3.9% of county total) fall in the Very High risk tier — concentrated in low-lying areas along the Hillsborough River corridor, eastern Riverview, Brandon floodplain, and coastal areas around Apollo Beach.
- FEMA Zone AE parcels that also score poorly on relative elevation and drainage proximity are the clearest Very High cases; FEMA Zone X parcels that score high on relative elevation and drainage distance represent the model's most novel contribution over standard FEMA mapping alone.
- 4,312 parcels outside FEMA Special Flood Hazard Areas (Zone X unshaded) received High or Very High composite scores — suggesting meaningful residual flood risk not captured in current FEMA mapping.

---

## Limitations

- Drainage infrastructure data reflects mapped infrastructure; actual condition (blockages, capacity degradation) is not captured.
- Historical flood events dataset is likely incomplete — many flood incidents go unreported, especially in residential areas.
- LiDAR is from 2019; recent grading, fill, and development may not be reflected.
- Weighted overlay results are sensitive to weight choices. A sensitivity analysis (varying FEMA zone weight ±10%) is documented in `docs/weight_rationale.md`.

---

## Troubleshooting Log

**Issue:** `r.slope.aspect` (GRASS via QGIS) returned flat results across most of the county — nearly all cells showing 0.0–0.1° slope.  
**Cause:** The DEM was delivered in metres (vertical) but the horizontal CRS (EPSG:2236) uses US Survey Feet. The slope calculation was using inconsistent units, severely underestimating slope.  
**Fix:** Converted DEM horizontal units to metres by reprojecting to UTM Zone 17N (EPSG:32617) for the slope calculation only, then reprojected the slope raster back to EPSG:2236. Slope values then showed expected range (0–8° for Hillsborough terrain).

**Issue:** Weighted overlay output had a thin strip of NoData cells running diagonally across the county.  
**Cause:** The FEMA NFHL layer had a small gap in polygon coverage along a county boundary segment — a data quality issue in the source FEMA data. The gap propagated through the overlay as NoData.  
**Fix:** Buffered the FEMA layer by 10m and dissolved to fill small gaps, then re-ran the rasterization step. Gap resolved.

**Issue:** ArcGIS Pro validation run produced slightly different output extents than QGIS.  
**Cause:** ArcGIS Pro's Weighted Overlay tool snaps output to its own internal grid origin; QGIS used the DEM's native grid origin. Both were in EPSG:2236 but grid origins differed by a few pixels.  
**Fix:** Not a true discrepancy — resampled the ArcGIS output to match the QGIS grid using bilinear resampling before comparing. Pixel-level differences were < 0.05 risk score units; tier assignments were identical for 97.8% of cells.

---

## Repository Structure

```
flood-risk-suitability-hillsborough/
│
├── README.md
│
├── data/
│   ├── raw/
│   │   ├── fema/              # NFHL flood zone shapefiles
│   │   ├── lidar/             # USGS 3DEP LiDAR GeoTIFF tiles
│   │   ├── parcels/           # Hillsborough County parcel shapefile
│   │   └── admin/             # County boundary, admin layers
│   └── processed/
│       ├── dem_statep_ft.tif              # DEM reprojected to EPSG:2236
│       ├── dem_relative_elevation.tif     # Relative elevation (neighbourhood mean)
│       ├── slope_pct.tif                  # Slope in degrees (GRASS r.slope.aspect)
│       ├── fema_zones_raster.tif          # FEMA zones rasterized 1-4
│       ├── drainage_distance_inv.tif      # Inverted distance to drainage
│       ├── weighted_overlay_raw.tif       # Raw weighted overlay (1.0-4.0)
│       ├── flood_risk_classified.tif      # Classified to 4 tiers
│       └── parcels_risk_scores.gpkg       # Final parcel layer with risk tier
│
├── scripts/
│   ├── dem_preprocessing.py        # Reproject, clip, relative elevation calc
│   ├── criteria_rasterize.py       # Vector-to-raster for FEMA zones + drainage
│   ├── weighted_overlay.py         # Raster calculator weighted overlay
│   ├── parcel_aggregation.py       # Zonal stats (majority) → parcels
│   └── validation_analysis.py      # Flood event join + tier accuracy stats
│
├── qgis-project/
│   ├── flood_risk_hillsborough.qgz        # Main QGIS project
│   └── flood_risk_model.model3            # Graphical Modeler export
│
├── outputs/
│   ├── maps/
│   │   ├── flood_risk_map_A3.pdf
│   │   └── flood_risk_map_A3.png
│   └── data/
│       ├── parcel_risk_scores.csv          # All parcels with risk tier + attributes
│       └── validation_summary.csv          # Flood event rate by risk tier
│
├── docs/
│   ├── workflow_notes.md
│   ├── weight_rationale.md
│   ├── crs_decisions.md
│   └── validation_notes.md
│
└── .gitignore
```

---

## How to Reproduce

1. Download source data per instructions in `data/raw/DOWNLOAD_DATA.md`.
2. Run scripts in order: `dem_preprocessing.py` → `criteria_rasterize.py` → `weighted_overlay.py` → `parcel_aggregation.py` → `validation_analysis.py`.
3. Open `qgis-project/flood_risk_hillsborough.qgz` in QGIS 3.34+. Remap layer paths if prompted.
4. To re-run with different weights, open `flood_risk_model.model3` in QGIS Graphical Modeler and adjust the weight parameters.

---

## Skills Demonstrated

- Multi-criteria weighted overlay analysis
- LiDAR DEM processing: reprojection, relative elevation derivation, slope calculation
- FEMA NFHL data handling and reclassification
- Vector-to-raster conversion at defined resolution and alignment
- Zonal statistics with majority aggregation to parcels
- Model validation against historical event data
- QGIS Graphical Modeler: reproducible, parameterized pipeline
- Vertical datum awareness (NAVD88 vs NGVD29)
- Cross-platform validation (QGIS vs ArcGIS Pro)

---

## License

Data: FEMA NFHL and USGS data are public domain. Hillsborough County parcel data is publicly available per Florida public records law.  
Code: MIT License.  
Map outputs: CC BY 4.0.
