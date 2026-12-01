# Peak demand alongside average demand, and the automated monthly refresh

*Design note, December 2026. Follows [2026-12-01-history-baselines-and-boundaries.md](2026-12-01-history-baselines-and-boundaries.md).*

## Peak demand as a second measure

### What we added

The "growth over time" view had only average demand. It now has a **Measure** switch: **Average demand** or **Peak demand**. Every option works with either measure: quarterly or yearly, growth in % or GW, or the level itself.

| Measure | Quarter | April–March year |
|---|---|---|
| Average demand | Mean of hourly demand over the quarter | Mean of the four quarterly averages |
| Peak demand | The single highest hour in the quarter | The highest of the four quarterly peaks |

Growth works the same way for both. Each quarter is compared with the same quarter of the baseline year, and each year with the baseline year, under the same baseline rules (selectable for regions and the Lower 48, fixed 2022–23 for BAs and subregions).

### Why both measures matter

Average demand tracks energy use. Peak demand drives how much generation and transmission capacity is needed. The two can diverge. For example, with data through October 2026, Lower 48 average demand in 2026Q3 was **9.3%** above 2022Q3, but the 2026Q3 peak hour was only **1.5%** above the 2022Q3 peak. Demand is growing more in off-peak hours than at the peak, which is consistent with round-the-clock loads like data centers. Showing the two side by side makes that visible.

### Choices made

- **Peaks are hourly averages.** EIA 930 reports demand by hour, so a peak here is the highest hourly value. It's slightly below the instantaneous peak in utility or FERC Form 714 reports. Spot checks match public figures: ERCOT's 2023 record of about 85.5 GW, PJM around 152–154 GW in 2024–25, and the Lower 48 around 745–760 GW.
- **A peak is sensitive to weather in a single hour.** Quarterly peak growth is noisier than average growth, because one heat wave sets a quarter's peak. The chart note says the yearly view is steadier.
- **We record when each peak happened.** `quarterly_metrics.csv` has `peak_hour_utc`, and the page shows it in chart tooltips and table cells, e.g. "Peak hour: Jul 2, 2026, 10 PM UTC".
- **Flags for peaks check the peak hour itself.** PUDL marks every hour it estimated. A peak value takes the worse of two statuses, using the same 10% / 50% thresholds as before:
  1. the share of the whole period's demand that was estimated, as for averages, which catches periods where the true peak may have fallen in a gap, and
  2. the share of the peak hour's demand that was estimated, which catches peaks that are themselves an estimate.
- For regions and the Lower 48, the peak hour's estimated share is the share of that hour's demand coming from member BAs whose value was estimated. It uses the same BA-to-region mapping PUDL uses to build the totals.

With current data, the peak hour was more than 10% estimated in about 1.4% of BA quarters, 1.4% of region quarters and 9% of subregion quarters. Those values show up flagged.

The map already showed rolling 12-month peak demand. Its flags for the peak metric now also include the peak-hour rule, and its tooltip shows the peak hour.

### Pipeline changes

The hourly data now carries estimated MWh for every geography, not just a monthly total. For regions and the Lower 48, that's the sum of member BAs' estimated MWh in each hour. Each month records its peak hour, peak MWh, and the share of the peak hour that was estimated. Quarterly and yearly peaks pick the month with the highest peak, so the timing and the flag come along with it.

## Automated monthly refresh

### What runs

| Workflow | Trigger | Steps |
|---|---|---|
| `refresh-data.yml` | 09:17 UTC on the 8th of each month, or by hand | Install dependencies → `python process_data.py --release nightly` → commit outputs if the data changed → call the deploy workflow |
| `deploy-pages.yml` | Push to `main` touching `docs/`, by hand, or called by the refresh | Publish `docs/` to GitHub Pages |

### Choices made

- **PUDL nightly, not stable.** Stable releases come out every few months, so a monthly run against stable would usually find nothing new. Nightly picks up new EIA 930 data as soon as PUDL processes it. The trade-off is that a nightly build can occasionally be broken. If so, the run fails, nothing is committed, the live site stays as it was, and GitHub emails the repository owner. A run can be started by hand with `stable` instead. Each committed CSV is the reproducible record of what was shown.
- **The 8th of the month** gives PUDL a week to bring in the previous month's EIA data.
- **Commit only when data changed.** `metadata.json` and the page always change because they carry the run date. The workflow commits only when `growth_metrics.csv`, `quarterly_metrics.csv` or `boundaries.json` changed, so quiet months leave no empty commits.
- **The site is deployed by GitHub Actions, not straight from the `docs/` folder.** A commit pushed with a workflow's built-in token doesn't trigger other workflows, and may not trigger a folder-based Pages build either. So the refresh calls the deploy workflow directly, and Pages is set to deploy from Actions. Hand-made pushes that change `docs/` trigger the same deploy workflow.
- **No EIA API.** Considered for filling months PUDL hasn't processed yet, and set aside. PUDL's cleaned and gap-filled data stays the single source, and a month or so of lag is acceptable for this dashboard.

### Known caveat

GitHub turns off scheduled workflows in a public repository after 60 days without activity in the repository. The refresh's own commits in months when the data changes should keep the repository active, but this hasn't been confirmed. If the schedule is ever turned off, GitHub shows a banner in the Actions tab, and it can be re-enabled with one click.
