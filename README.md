# EIA 930 Load Growth Tracker

A static dashboard that tracks electricity demand growth across U.S. EIA regions, balancing authorities (BAs) and BA subregions, using hourly EIA Form 930 data as cleaned by [PUDL](https://catalyst.coop/pudl/) (Catalyst Cooperative).

**Live dashboard:** https://ty-fi.github.io/eia-930-load-growth-tracker/

It has two views:

- **Growth over time:** **average hourly demand** or **peak hourly demand** (GW) by quarter or by April–March year, back to 2015, and growth against a baseline year. It has a line chart for up to 8 chosen areas, plus a sortable table of every area.
- **Map:** rolling 12‑month **peak demand** (GW) and **total load** (TWh), comparing the most recent 12 complete months with the 12 before. Bubble size is the current value and color is % change (blue = growth, red = decline). Approximate BA or region outlines are drawn underneath.

Each view can be shown at three geography levels:

| Level | What each dot or row is | Baseline year |
|---|---|---|
| EIA regions + Lower 48 | The 13 EIA regions and the Lower 48 total | Selectable, 2017–18 onward |
| Balancing authorities | Each BA that serves customers | Fixed: 2022–23 |
| Subregions + BAs | BA subregions where EIA reports them (CISO, PJM, MISO, ERCOT, …), otherwise the BA | Fixed: 2022–23 |

Why the long baselines are regions-only, and how values get flagged, is explained in [design-notes/2026-12-01-history-baselines-and-boundaries.md](design-notes/2026-12-01-history-baselines-and-boundaries.md). In short:
- Utilities move between BAs over time, and those moves largely cancel out within a region.
- Values are flagged only on objective facts: how much of the demand PUDL had to estimate, and whether a 12-month window is missing months.

The dashboard is a single HTML file with the data embedded. It needs no server, follows the viewer's light or dark setting, and keeps the current view in the URL, so a link opens the same view.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python process_data.py   # download source data if newer, recompute metrics and outlines, rebuild docs/index.html
```

Then open `docs/index.html` in a browser. Run commands from the repository root, because file paths are relative.

## Repository layout

```
process_data.py        Pipeline: source data -> inputs/*.csv, then outlines and site
fetch_data.py          Downloads PUDL tables and Census county shapes into inputs/
boundaries.py          Builds approximate BA and region outlines from EIA-861 (county method after PNNL)
build_site.py          Embeds the outputs into site/template.html -> docs/index.html
site/template.html     Dashboard page: layout, styles and JavaScript (edit this, not docs/)
docs/index.html        Built dashboard, served by GitHub Pages (generated; commit it)
design-notes/          Reasoning behind design decisions, one dated note per topic
requirements.txt       Python dependencies
inputs/
  growth_metrics.csv           One row per geography per level: rolling 12-month metrics, coverage (committed)
  quarterly_metrics.csv        Quarterly average and peak demand, peak hour, estimated shares, all areas (committed)
  boundaries.json              Simplified BA and region outlines with label points (committed)
  metadata.json                Data dates, thresholds and baseline rules shown on the page (committed)
  ba_centroids.csv             Fallback map positions for BAs without an outline (hand-curated)
  ba_subregion_centroids.csv   Map positions for subregions (hand-curated; corrections noted per row)
  month_filter_notes.md        How many months the completeness filter drops, and why
  *.parquet, *.zip             Downloaded source data (gitignored, ~145 MB)
```

## Data pipeline

```
PUDL S3 bucket (stable or nightly)       Census county shapes
        │  fetch_data.py: download only if missing or the remote copy is newer
        ▼
inputs/*.parquet, *.zip (gitignored)
        │
        ▼
process_data.py
  1. Reference data from PUDL: BA and subregion names, BA -> region, generation-only flag
  2. Hourly demand -> monthly blocks per region, Lower 48, BA and subregion:
     hours present, total and peak demand, MWh PUDL estimated
  3. Quarterly average demand + estimated share (quarters with 3 complete months)
  4. Rolling 12-month peak and total load, with complete-month counts and estimated share
  5. boundaries.py: BA and region outlines from EIA-861 (also the BA and region map positions)
        │
        ▼
inputs/growth_metrics.csv, quarterly_metrics.csv, boundaries.json, metadata.json (committed)
        │
        ▼
build_site.py -> docs/index.html (GitHub Pages)
  the page computes growth vs the chosen baseline and each value's data-quality status
```

### Sources

| Table | Used for |
|---|---|
| `out_eia930__hourly_operations` | BA demand (`demand_imputed_pudl_mwh`, falling back to `demand_reported_mwh`) and which hours PUDL estimated |
| `out_eia930__hourly_subregion_demand` | Subregion demand and estimated hours |
| `out_eia930__hourly_aggregated_demand` | Region and Lower 48 (`conus`) totals, which PUDL sums from BAs |
| `core_eia__codes_balancing_authorities` | BA names, BA-to-region mapping, generation-only flag, retirement dates |
| `core_eia__codes_balancing_authority_subregions` | Subregion names |
| `core_eia861__yearly_service_territory`, `core_eia861__yearly_sales` | Counties served by each utility and sales by BA, for outlines |
| Census `cb_2024_us_county_20m` | County shapes, for outlines |

PUDL tables come from `https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/{stable|nightly}/<table>.parquet`. **stable** (the default) is a versioned release, so results can be reproduced later. **nightly** is rebuilt daily.

```bash
python process_data.py                    # stable, download if newer
python process_data.py --release nightly  # nightly build
python process_data.py --skip-download    # offline: use files already in inputs/
python fetch_data.py --force              # just re-download, no processing
python boundaries.py                      # just rebuild outlines
python build_site.py                      # just rebuild the page (no geometry libraries needed)
```

### Method in brief

- **Complete months:** a month counts only if it has at least 672 hours (28 days) of data. See [inputs/month_filter_notes.md](inputs/month_filter_notes.md). Months are calendar months in UTC.
- **Quarters** are calendar quarters, and a quarter needs all three months complete. **Years** run April–March, and a year needs all four quarters.
- **Average vs peak:** average demand is the mean of hourly demand over the period. Peak demand is the single highest hour in it. A year's peak is the highest of its four quarterly peaks.
- **Growth vs baseline:** each quarter is compared with the same quarter of the baseline year, and each year with the baseline year.
- **Rolling 12 months:** the 12 most recent complete months vs the 12 before, measuring the hourly peak and total MWh.
- **Data-quality status:** each value is OK, Caution or Unreliable.
  - **Caution:** more than 10% of the demand in the period, or in its baseline, was estimated by PUDL.
  - **Unreliable:** more than 50% estimated, or a 12-month window has fewer than 12 complete months.
  - Peak values also apply the same 10% / 50% thresholds to the peak hour itself.
  - For regions and the Lower 48, the estimated share is load-weighted across member BAs.
  - The thresholds are set in one config block at the top of `process_data.py`.
- **Generation-only BAs** (they run power plants but serve no customers) are excluded, using PUDL's flag.

## Refreshing the data and deploying

The data refresh is automated with two GitHub Actions workflows:

| Workflow | When it runs | What it does |
|---|---|---|
| [Monthly data refresh](.github/workflows/refresh-data.yml) | 09:17 UTC on the 8th of each month, or by hand from the Actions tab | Runs `process_data.py` against **PUDL nightly**. If the data or outlines changed, it commits the outputs to `main` and redeploys the site. If not, it commits nothing. |
| [Deploy site](.github/workflows/deploy-pages.yml) | Any push to `main` that changes `docs/`, by hand, or called by the refresh | Publishes `docs/` to GitHub Pages |

To run a refresh now: **Actions → Monthly data refresh → Run workflow**, choosing `nightly` or `stable`. GitHub emails the repository owner if a scheduled run fails. A failed run changes nothing on the site.

To refresh by hand instead, run `python process_data.py`, then commit `inputs/*.csv`, `inputs/*.json` and `docs/` and push. The Deploy site workflow publishes it.

There are no hardcoded dates to edit. The rolling window, quarters, years and baseline options all follow the data. The raw source files stay local (or on the Actions runner) and are gitignored.

The page loads Plotly (jsDelivr), Leaflet (cdnjs) and Esri gray base-map tiles from the web, so viewers need an internet connection.

## Known limitations

- **Peaks are hourly averages.** EIA 930 reports hourly demand, so the "peak" is the highest hourly value, slightly below the instantaneous peak in utility or FERC 714 reports.
- **Outlines are approximate.** Each county goes to the one BA with the most retail sales there, so outlines are blocky and small BAs that share counties have no outline. Subregions have no outlines. Outlines show EIA-861's latest year, not the boundaries in effect during each baseline.
- **BA and subregion figures can still include boundary changes** within the 2022–23 to present window. They aren't flagged unless they also leave months missing, as with WACM and WAUW, which retired in April 2026.
- **Positions are hand-entered for subregions and some BAs.** A new subregion in EIA 930 appears without a map position until it's added to `ba_subregion_centroids.csv`.
