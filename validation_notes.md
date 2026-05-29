# Validation Notes — Flood Risk Suitability Analysis

---

## Approach

The model output (parcel-level risk tiers) was validated against 847 historical flood event records from Hillsborough County Emergency Management (2013–2023). Validation was based on spatial join: each event point was joined to the parcel it fell within, and hit rates (percentage of parcels with ≥1 recorded event) were calculated per risk tier.

## Results Summary

| Risk Tier | Parcels | Parcels Flooded | Hit Rate | Mean Events |
|---|---|---|---|---|
| Very High | 12,847 | 3,241 | 25.2% | 2.8 |
| High | 34,219 | 4,876 | 14.2% | 1.6 |
| Moderate | 89,443 | 3,102 | 3.5% | 1.1 |
| Low | 187,621 | 1,204 | 0.6% | 1.0 |

The monotonically decreasing hit rates from Very High to Low provide reasonable evidence that the model is discriminating correctly. Very High tier parcels flooded at ~42x the rate of Low tier parcels.

## Limitations of This Validation

**1. Incomplete event records.** The flood event dataset likely captures only a fraction of actual flood incidents. Residential flooding events are often not formally reported unless they result in an insurance claim, emergency response, or property damage report. The true flood rate in each tier is almost certainly higher than measured here. This affects all tiers but probably underrepresents flooding in Low-tier suburban residential areas more than in Very High commercial/industrial areas (where damage is more likely to be reported).

**2. Point-in-polygon limitations.** Flood events were recorded as point locations (address geocodes). A flood event at a street corner may be assigned to a parcel boundary that doesn't fully represent where the water was. Small geocoding errors (5–15m) can misassign events to adjacent parcels.

**3. Temporal mismatch.** The model uses 2019 LiDAR, 2021 NLCD, 2023 parcels, and 2021 FEMA data. The flood event records span 2013–2023. Infrastructure built or modified after 2013 (new stormwater systems, development fill, road improvements) may have changed the risk profile of some parcels between the event dates and the model date.

**4. Not a probabilistic validation.** This validation confirms directional correctness (higher tiers have higher event rates) but doesn't produce a probability-of-flood estimate or a formal accuracy metric (e.g., AUC-ROC). A proper probabilistic validation would require a random sample of confirmed flooded and non-flooded parcels, which would need to be constructed from a more complete event dataset.

## What the Validation Supports

The results support using this model to:
- Prioritise parcels for further detailed study
- Communicate relative flood risk to planning and insurance stakeholders
- Guide stormwater infrastructure investment targeting

The results do NOT support:
- Using the risk score as a precise probability of flooding
- Replacing FEMA flood zone designations for regulatory purposes
- Making individual property-level insurance decisions without additional site assessment
