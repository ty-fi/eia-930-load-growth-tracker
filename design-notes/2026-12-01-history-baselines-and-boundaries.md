# Longer history, baseline choice, data-quality flags and map outlines

*Design note, December 2026. Records what we changed in the dashboard and why, including approaches we tried and rejected.*

## Starting point

The dashboard compared demand against one fixed baseline year, April 2022 – March 2023, at three geography levels: the 13 EIA regions, balancing authorities (BAs) and BA subregions. We wanted to:

1. show history before 2022,
2. let viewers choose the baseline year,
3. gray out comparisons that are probably not accurate,
4. draw BA and region outlines on the map,
5. fix reference data (names, positions, region assignments) that review showed was wrong.

## What the source data supports

All demand data come from EIA Form 930, as cleaned by PUDL (Catalyst Cooperative).

| Level | Data starts | Notes |
|---|---|---|
| BAs | July 2015 | 53–56 BAs reporting each year |
| Regions and Lower 48 | July 2015 | PUDL sums BAs into regions |
| Subregions | July 2018 | About 76 subregions from 2019 |

Two things decide how far back a comparison can be trusted:

- **Data quality.** PUDL fills in missing or implausible hours and marks each one it estimated. The share of estimated hours is high for some BAs in some years, for example Puget Sound Energy at 44–75% in 2018–2021 and Seminole at 18–84% in 2017–2022.
- **Boundary changes.** BAs gain and lose territory when utilities change BAs, BAs merge, or BAs join or leave an RTO. When that happens, a BA's demand series jumps even though nobody's electricity use changed. Examples: FPL absorbing Gulf Power (around mid-2022), and WAPA Rocky Mountain (WACM) and Upper Great Plains West (WAUW) retiring on April 1, 2026, when SPP's RTO expanded west.

Boundary changes are the hard part. A long baseline at the BA level is only meaningful if the BA covered the same territory in both periods.

## How we handled boundary changes

### Rejected: flag any BA whose demand changed more than ±20%

This was the first idea. It can't tell a boundary change from real fast growth. Several BAs grew more than 20% honestly between 2019 and 2025, many because of data centers: Arizona Public Service +35%, ERCOT +27%, Grant County PUD +27%. Over a long enough baseline, whole regions will pass any fixed threshold.

### Tried and rejected: statistical step detection

The idea: a boundary change is a step on a specific date that persists, while growth builds over months. We prototyped this:

1. Monthly average demand per BA.
2. Remove weather and seasons: compare each BA's same-month-last-year growth with the same figure for the other BAs in its region, using only neighbors with data in both months.
3. At each month, compare the median of the following 12 months with the preceding 12 and with the 12 after that. A boundary change shows as "up for 12 months, then back to normal", while sustained growth stays elevated.
4. Threshold: a step of at least 8%, or 3× that BA's normal noise.

What we learned:

- **It does find real events.** FPL showed a +11% step in June 2022, matching the Gulf Power consolidation. WACM, SPA, OVEC, Seminole and Chelan PUD showed steps of 25–150%.
- **It leaves fast growers alone.** Arizona Public Service, ERCOT, Grant County PUD, Portland General, SPP and Bonneville weren't flagged.
- **Implementation details can create false steps.** A first version compared daily data with "365 days ago" and summed neighbors regardless of missing data. It flagged nearly every Northwest BA in January 2020 and January 2021, caused by the leap year and by one neighbor missing data.
- **It still needed many judgment calls.** 27 of 57 BAs had at least one candidate step since 2016, many of them moderate (8–25%) on small, erratic BAs. Each case would need tiers, corroboration rules and a known-events list, and every flag would need defending. Demand data alone also can't tell a boundary change from one very large load coming online at once, like a big data center energized in a single month.

We also considered using EIA-861 county reassignments, meaning counties that move from one BA to another between years, as corroboration. It's better evidence than demand jumps, but it adds its own thresholds: how many counties, and weighted how.

### Adopted: use geographies where boundary changes cancel out

Most boundary changes move territory between BAs in the same region. **A region's total doesn't change when territory moves between its BAs.** We confirmed that PUDL builds each region's total by adding up its BAs using one current BA-to-region mapping for every year. So a BA that changed regions has its whole history counted in its current region, and moves between regions don't create jumps either.

We ran the same step test on the 13 region totals against the rest of the U.S. Most regions' largest step is under 10%, and several of the biggest fall in fall 2016, the least mature months of EIA 930. The largest later ones are the Northwest (+15.5%, January 2021), Florida (−9%, December 2020) and the Southeast (+9%, July 2023). That compares with 40–150% at the BA level.

So the rules are:

- **Long baselines (2017–18 onward) only for regions and the Lower 48 total.** Viewers choose the baseline at the region level.
- **BAs and subregions keep the recent baseline (2022–23) only.** Fewer boundary changes fall in a short window, and those that do are caught by the objective data-coverage rules below, as with WACM's retirement.
- **History starts in April 2017 for baselines.** 2015–16 is excluded because that's where most of the region-level steps sit. The average-demand chart still shows every quarter from 2015 onward, because it plots raw values without making a comparison.
- **No per-BA boundary judgments anywhere.** The methods note on the page says why the long view is regions-only.

What we give up: long-run growth for individual BAs and subregions. If that's needed later, the step-detection prototype above is the starting point.

## Data-quality flags: objective rules only

Every value on the dashboard gets a status: **OK**, **Caution** or **Unreliable**. The rules use only facts recorded in the data, with no inference about demand behavior:

| Rule | Caution | Unreliable |
|---|---|---|
| Share of hours PUDL estimated, in the period or its baseline | More than 10% | More than 50% |
| Complete months available in each 12-month map window | n/a | Fewer than 12 in either window |

- A growth value takes the worse status of the period and its baseline period.
- For regions and the Lower 48, the estimated share is load-weighted across member BAs.
- A quarter needs all three months complete (at least 28 days of hourly data each), otherwise it has no value at all.
- The thresholds are in one config block in `process_data.py`.

On the page, flagged values are grayed, with an icon, a label and a reason, e.g. "62% of 2019Q3 hours estimated by PUDL". A checkbox, on by default, keeps flagged areas out of the medians, counts and top-10 lists. Flagged lines are dashed, and flagged map bubbles are hollow.

## Reference data fixes

Review against PUDL's official code tables found problems in the hand-made reference files:

- **Wrong BA names, about 10.** Examples: GRMA is Gila River Power, not Grand River Dam Authority; GWA is NaturEner Power Watch, not Golden Spread; TPWR is the City of Tacoma, not Transource. Names now come from PUDL's `core_eia__codes_balancing_authorities`, and subregion names from `core_eia__codes_balancing_authority_subregions`.
- **Wrong region assignments, 14 BAs.** Examples: PSCO, PACE, WACM and Tacoma belong to the Northwest region, and AECI and LG&E-KU to the Midwest. These only affected labels, because region totals already came from PUDL, but they now use PUDL's mapping too.
- **Generation-only BAs.** Eleven BAs (AVRN, DEAA, GLHB, GRID, GRIF, GRMA, GWA, HGMA, SEPA, WWA, YAD) run power plants but serve no customers. Their "demand" was 100% estimated. They're now dropped using PUDL's `is_generation_only` flag.
- **Map positions.** BA and region bubbles are now placed at the center of their outline (next section), not at hand-entered points. Hand-entered points remain only as a fallback, and for subregions, which have no outlines.

## Map outlines

There's no current, public, official file of BA boundaries. We compared:

| Source | Verdict |
|---|---|
| HIFLD Control Areas (2017–2019 shapes) | Name-only matching to our codes; outlines overlap and leave gaps by the publisher's own description |
| EIA Balancing Authorities layer (ArcGIS) | Now requires a login |
| PNNL `electricity_entity_boundaries` (county-to-BA mapping, 2016–2018) | Clean method, codes match, but dated |
| **PNNL's method applied to PUDL's EIA-861 tables (2025)** | **Adopted** |

The method, following PNNL (Burleyson et al., `IMMM-SFA/electricity_entity_boundaries`):

1. EIA-861 lists the counties each utility serves (`core_eia861__yearly_service_territory`) and each utility's sales by state and BA (`core_eia861__yearly_sales`).
2. Each county goes to the BA with the most retail sales among the utilities serving it.
3. Counties are merged into BA outlines, and BA outlines into region outlines using PUDL's BA-to-region mapping.

Limits:

- **County-level detail.** Outlines are blocky, especially for large western counties.
- **One BA per county.** Where several BAs serve a county, smaller BAs lose that county from their outline.
- **No subregion outlines.** EIA-861 doesn't record subregions, so subregions stay as dots inside their parent BA's outline.
- **Outlines show the latest EIA-861 year,** not the boundaries in effect during each baseline.

Outlines are drawn as thin lines under the bubbles and don't take part in any calculation.

## Implementation

### Pipeline

- **`fetch_data.py`** downloads the four EIA 930 / code tables and the two EIA-861 tables from PUDL, plus Census county shapes. A file is downloaded only when the remote copy changed.
- **`process_data.py`** summarizes hourly demand by **month** for every region, the Lower 48, every BA and every subregion: hours present, total and peak MWh, and MWh in hours PUDL estimated.
  - Quarterly averages and the rolling 12-month windows are built from complete months.
  - Each 12-month window now covers whole calendar months, ending with the last complete month, instead of exactly 8,760 hours ending at the last data point.
  - All configuration (thresholds, baseline rules, completeness rule) sits in one block at the top of the file and is exported to `metadata.json`, so the page applies the same numbers.
- **`boundaries.py`** builds the outlines. It simplifies the outlines together, so neighboring areas keep exactly the same border, and stores a label point for each outline, which becomes that BA's or region's bubble position.
- **Growth is computed on the page,** not in the CSV. Any baseline can then be chosen without precomputing every combination. The CSVs hold the building blocks: quarterly averages and estimated shares, rolling-window metrics, and month counts.

### Outputs

| File | Contents |
|---|---|
| `inputs/growth_metrics.csv` | One row per geography per level: names, parent BA, region, position, rolling 12-month peak and load with complete-month counts and estimated shares |
| `inputs/quarterly_metrics.csv` | Long format: entity, quarter, average demand (GW), estimated share |
| `inputs/boundaries.json` | 38 BA outlines and 13 region outlines (EIA-861 2025), with label points |
| `inputs/metadata.json` | Data dates, thresholds, baseline rules |

### What the flags catch with current data (through October 2026)

Regions, by baseline year. Each count is the number of regions where some baseline quarter had more than 10% of demand estimated:

| Baseline | Regions flagged |
|---|---|
| 2017–18 | Central (15%) |
| 2018–19 | Central (69% in one quarter), Tennessee (17%) |
| 2019–20 | Central (28%) |
| 2020–21 | none (COVID year, labeled as such) |
| 2021–22 | Florida (14%) |
| 2022–23 | none |
| 2023–24 | Central (20%) |
| 2024–25 | none |

Central's flags trace to SPP's estimated hours. The dropdown shows these counts next to each option.

On the map, these are flagged **Unreliable** because a window is missing months:
- **BA level:** WACM and WAUW (retired April 2026), and BHBA and SWPW (too new to fill the prior 12 months).
- **Subregion level:** the PNM, Black Hills and SPP West subregions, for the same kinds of reasons.

A few small subregions get **Caution** for estimated shares between 10% and 50%. Flagged areas are left out of medians, counts and top-10 lists by default.

### Reference data changes

- **Names:** BA names come from PUDL's `description` field, and subregion names from PUDL's subregion code table. Some PUDL descriptions are dated, e.g. FPC shows as "Progress Energy Florida". They're used as is, so all names come from one source.
- **BA-to-region:** PUDL's mapping. 14 BAs changed region compared with the old hand-made file. `ba_region_mapping.csv` and `region_centroids.csv` were deleted.
- **Generation-only BAs dropped (11):** AVRN, DEAA, GLHB, GRID, GRIF, GRMA, GWA, HGMA, SEPA, WWA, YAD.
- **BA positions:** 38 BAs now sit at their outline's label point. The other BAs, which aren't the main seller in any county, keep a hand-entered position from `ba_centroids.csv`. Four of those were wrong and are fixed: BHBA (Black Hills), DOPD (Douglas County PUD), CPLW (Duke Progress West) and SWPW (SPP West).
- **Subregion positions:** 41 of 90 hand-entered positions were wrong, mostly rows shifted against their names in the ISO-NE, NYISO and MISO zone lists, plus lookalike names such as Independence MO placed at Indianapolis. They were corrected to approximate zone centers. Each corrected row is marked "[corrected 2026-12]" in `ba_subregion_centroids.csv`.
- **Built-in position check:** the pipeline reports any subregion dot outside its parent BA's outline. Two remain, JICA and NTUA. Their positions are right, and the county-based outlines are too coarse there.

### Page changes

- The baseline dropdown appears only at the region level. At other levels, a fixed "2022–23 (fixed at this level)" note with an explanation replaces it.
- Table cells with flagged values are grayed. Unreliable values are also struck through. A "Data" column shows the icon, label and reason for the latest value.
- On the chart, individual flagged points are hollow. A line is dashed only when its latest value is flagged, so one old flagged quarter doesn't mark an entire 11-year series.
- Flagged map bubbles are hollow, dashed for Unreliable, with the reason in the tooltip.
- The Lower 48 total appears as a row, a chart series and a summary tile at the region level. It's left out of medians and counts.

### If this needs revisiting

- **To give BAs long baselines:** start from the step-detection prototype described above, together with EIA-861 county reassignments as corroboration.
- **To tune the flags:** change `ESTIMATED_CAUTION` / `ESTIMATED_UNRELIABLE` in `process_data.py`. The page picks them up on the next build.
- **To move the earliest baseline:** change `LONG_BASELINE_FIRST_YEAR`.
