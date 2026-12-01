# EIA 930 Load Growth Tracker

A static dashboard that tracks electricity demand growth across U.S. balancing authorities (BAs), BA subregions and EIA regions, using hourly EIA Form 930 data as cleaned by [PUDL](https://catalyst.coop/pudl/) (Catalyst Cooperative).

**Live dashboard:** https://ty-fi.github.io/eia-930-load-growth-tracker/

It shows two kinds of growth:

- **Growth over time:** **average hourly demand** (GW) by quarter or by year, and growth against a fixed baseline year (April 2022 to March 2023). It has a line chart for up to 8 chosen areas, plus a sortable table of every area.
- **Map:** rolling 12‑month **peak demand** (GW) and **total load** (TWh), comparing the most recent 12 months with the 12 months before. Bubble size is the current value; color is % change (blue = growth, red = decline).

The dashboard is a single HTML file with the data embedded. It needs no server, follows the viewer's light or dark setting, and keeps the current view in the URL, so a link opens the same view.

Each view can be shown at three aggregation levels:

| Level | What each dot or row is |
|---|---|
| Most aggregated | The 13 EIA regions, plus any BA that isn't mapped to a region |
| Balancing authorities | Each BA |
| Least aggregated | BA subregions where EIA reports them (CISO, PJM, MISO, ERCOT, …), otherwise the BA |

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python process_data.py   # download PUDL data if newer, recompute metrics, rebuild docs/index.html
```

Then open `docs/index.html` in a browser. Run commands from the repository root, because file paths are relative.

## Repository layout

```
process_data.py        Pipeline: PUDL parquet files -> inputs/growth_metrics.csv, then builds the site
fetch_data.py          Downloads the PUDL parquet files into inputs/ (called by process_data.py)
build_site.py          Embeds the metrics into site/template.html -> docs/index.html
site/template.html     Dashboard page: layout, styles and JavaScript (edit this, not docs/)
docs/index.html        Built dashboard, served by GitHub Pages (generated; commit it)
requirements.txt       Python dependencies (pandas, pyarrow)
inputs/
  growth_metrics.csv           Pipeline output (committed)
  metadata.json                Run metadata shown on the dashboard: data window, PUDL release, dates
  ba_centroids.csv             BA code, name, lat/lon (hand-curated)
  ba_subregion_centroids.csv   Subregion code, name, parent BA, lat/lon (hand-curated)
  region_centroids.csv         EIA region code, name, lat/lon (hand-curated)
  ba_region_mapping.csv        BA -> EIA region
  month_filter_notes.md        Notes on how many months the completeness filter drops, and why
  *.parquet                    Raw PUDL inputs, downloaded automatically (gitignored, ~135 MB)
```

## Data pipeline

```
PUDL S3 bucket (stable or nightly)
        │  fetch_data.py: download only if missing or the remote copy is newer
        ▼
inputs/*.parquet (gitignored)               reference CSVs (centroids, BA->region)
        │                                              │
        ▼                                              │
process_data.py                                        │
  1. Load demand for three geographies                 │
  2. Drop incomplete months (< 672 hours)              │
  3. Rolling 12-month peak and total load              │
  4. Quarterly average demand and growth vs baseline   │
  5. Build three aggregation levels  ◄─────────────────┘
        │
        ▼
inputs/growth_metrics.csv + metadata.json  (committed; one row per geography per level)
        │
        ▼
build_site.py: embed into site/template.html -> docs/index.html (GitHub Pages)
               the page reads the quarters from the column names and computes yearly averages
```

### 1. Inputs

`fetch_data.py` downloads three PUDL tables from Catalyst Cooperative's public S3 bucket:

| File | Geography | Demand column used |
|---|---|---|
| `out_eia930__hourly_operations.parquet` | BA | `demand_imputed_pudl_mwh`, falling back to `demand_reported_mwh` |
| `out_eia930__hourly_subregion_demand.parquet` | BA subregion | `demand_imputed_pudl_mwh`, falling back to `demand_reported_mwh` |
| `out_eia930__hourly_aggregated_demand.parquet` | EIA region (rows where `aggregation_level == "region"`) | `demand_imputed_pudl_mwh` |

The URL pattern is `https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/{stable|nightly}/<table>.parquet`.

- **stable** (the default) is a versioned PUDL release, so results can be reproduced later.
- **nightly** is rebuilt daily and may include more recent data.

A file is downloaded only if it is missing or the remote copy has changed. The check compares the remote `Last-Modified` time and size with the local file's mtime and size. After a download, the local mtime is set to the remote `Last-Modified`.

```bash
python process_data.py                    # stable, download if newer
python process_data.py --release nightly  # nightly build
python process_data.py --skip-download    # offline: use parquet files already in inputs/
python fetch_data.py --force              # just re-download, no processing
```

### 2. Completeness filter

`filter_complete_months` keeps only entity‑months with at least 672 hourly observations (28 days). This mostly drops the partial current month, plus a handful of isolated reporting gaps. See [inputs/month_filter_notes.md](inputs/month_filter_notes.md). Months are calendar months in UTC.

### 3. Rolling 12‑month metrics (map view)

`compute_windows` takes the latest hour in the BA data (after filtering) and defines:

- **Recent window:** the 12 months ending at that hour
- **Prior window:** the 12 months before that

For each entity, `compute_growth` calculates the hourly peak (`max`) and total load (`sum`) in each window, then absolute and % change.

### 4. Quarterly metrics (chart and table view)

- Quarters are calendar quarters (Q1 = Jan–Mar, …, Q4 = Oct–Dec).
- `compute_quarterly_stats` averages hourly demand by entity and quarter. An entity‑quarter is kept only if all three of its months passed the completeness filter.
- The **baseline year** is 2022Q2 to 2023Q1. Every complete quarter from 2023Q2 onward is compared with the baseline quarter of the same season, so each Q3 is compared with 2022Q3, and so on. The list of comparison quarters is built from the data, so new quarters are added automatically when the pipeline is rerun.
- Years are labeled Q2 through Q1: "2024‑25" is 2024Q2 to 2025Q1. The app averages the four quarters of each year and shows only years with all four quarters.

### 5. Aggregation levels and output

`build_most_aggregated`, `build_middle_aggregated` and `build_least_aggregated` attach names and centroid coordinates from the reference CSVs. The results are stacked into `inputs/growth_metrics.csv` with an `agg_level` column.

Key output columns:

| Column pattern | Meaning |
|---|---|
| `agg_level`, `entity_id`, `display_name`, `entity_type`, `ba_code`, `latitude`, `longitude` | Identity and location |
| `peak_demand_gw_{recent,prior}`, `peak_demand_growth_{gw,pct}` | Rolling 12‑month peak |
| `total_load_twh_{recent,prior}`, `total_load_growth_{twh,pct}` | Rolling 12‑month energy |
| `avg_demand_{YYYYQn}_gw` | Quarterly average hourly demand |
| `load_growth_{recent}_vs_{baseline}_{gw,pct}` | Quarterly growth vs baseline quarter |

## Refreshing the data and deploying

GitHub Pages serves `docs/` from the `main` branch. The raw parquet files stay local and gitignored. To refresh:

1. `python process_data.py`
2. Commit `inputs/growth_metrics.csv`, `inputs/metadata.json` and `docs/index.html`, and push. Pages republishes within a minute or two.

There are no hardcoded dates to edit. The rolling window and the list of quarters both follow the data. To change only the page's look or behavior, edit `site/template.html` and run `python build_site.py`; no data download is needed.

The page loads Plotly (jsDelivr), Leaflet (cdnjs) and Esri gray base-map tiles from the web, so viewers need an internet connection.

## Known limitations

- Total load is a `sum`. If the completeness filter drops a month for an entity in one window but not the other, that entity's load growth is biased.
- All three geography levels use the BA data's latest hour to set the rolling windows.
- Each geography level keeps its own chart selection. If you open a level without one, the chart starts with its three largest movers.
- `ba_centroids.csv`, `ba_subregion_centroids.csv` and `ba_region_mapping.csv` are maintained by hand. A new BA or subregion in EIA 930 appears without a name or map location until it is added there.
