# Weight Rationale — Flood Risk Weighted Overlay

Documents the weight choices for each criterion and a basic sensitivity analysis.

---

## Final Weights

| Criterion | Weight | Notes |
|---|---|---|
| FEMA flood zone | 40% | Expert hydrological modelling; regulatory standard |
| Relative elevation | 30% | Direct physical predictor of inundation potential |
| Distance to drainage | 20% | Mitigating factor; conditional on infrastructure condition |
| Slope | 10% | Limited range in Hillsborough; low additional information |

Weights sum to 1.0. All criteria reclassified to 1–4 integer scale before overlay.

---

## Rationale by Criterion

**FEMA flood zone (40%):** FEMA NFHL zones represent the output of full hydraulic modelling (HEC-RAS or equivalent) by licensed engineers. Zone AE boundaries are based on detailed hydrology studies. Giving this criterion the highest weight reflects confidence in the underlying modelling methodology. The main weakness is data currency — some Hillsborough panels haven't been updated in 10+ years — but it remains the strongest single predictor available.

**Relative elevation (30%):** The most physically direct criterion. Areas that are topographically low relative to their surroundings collect surface runoff and are the first to inundate. Relative elevation rather than absolute elevation is used because the county's gentle gradient means an area at 2m elevation in the northwest is not directly comparable to an area at 2m elevation in the southeast. The neighbourhood-mean approach (200m radius) captures local drainage context effectively.

**Distance to drainage infrastructure (20%):** Proximity to stormwater inlets and retention infrastructure reduces flood risk, but this effect is conditional on infrastructure capacity and condition — a blocked inlet or undersized pipe provides little benefit. Because the dataset reflects mapped infrastructure rather than operational condition, this criterion carries lower weight than its theoretical importance would suggest. If infrastructure condition data became available, this weight would increase.

**Slope (10%):** Slope is correlated with drainage speed — steeper = faster drainage = lower flood risk. However, Hillsborough County's terrain is exceptionally flat (median slope < 0.8°), so slope variation adds limited discriminating power compared to the other three criteria. A 10% weight reflects its marginal contribution in this specific landscape; the same criterion would carry more weight in a hilly watershed.

---

## Sensitivity Analysis

Tested three alternative weight scenarios to assess output stability:

**Scenario A — Upweight FEMA (50/25/15/10):**
Gives more authority to the regulatory flood zone designation.
Result: ~4% of parcels shifted tier (mostly Very High → High and Moderate → Low at zone boundaries). Core pattern unchanged.

**Scenario B — Upweight elevation (30/40/20/10):**
Prioritises terrain over regulatory designation.
Result: ~7% of parcels shifted tier. More parcels outside FEMA SFHA moved into High/Very High tiers. This scenario better captures residual risk in areas with outdated FEMA mapping.

**Scenario C — Equal weights (25/25/25/25):**
No expert weighting.
Result: ~11% of parcels shifted tier compared to the final model. Slope and drainage distance have outsized influence in flat areas, producing some counterintuitive results (e.g., parcels inside FEMA AE zones scoring Moderate due to nearby drainage infrastructure).

**Conclusion:** The final weights (40/30/20/10) produced the most physically interpretable results and the best correspondence with historical flood event data in the validation step. The sensitivity analysis shows the model is reasonably stable — the 40% FEMA weight can vary by ±10% with less than 5% change in parcel tier assignments.
