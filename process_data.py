"""
process_data.py — Turn PUDL's EIA 930 hourly demand into dashboard metrics.

Steps:
  1. Fetch source data from PUDL (fetch_data.py), unless --skip-download.
  2. Build BA and region outlines from EIA-861 (boundaries.py).
  3. Summarize hourly demand by month for every region, BA and subregion,
     plus the Lower 48: hours present, total demand, the share of demand PUDL
     estimated (imputed) rather than took as reported, and the peak hour with
     the share of that hour PUDL estimated.
  4. Derive quarterly average and peak demand (all quarters with three
     complete months) and rolling 12-month peak and total load (recent vs
     prior 12 months).
  5. Write inputs/growth_metrics.csv (one row per geography per level),
     inputs/quarterly_metrics.csv (long format) and inputs/metadata.json,
     then rebuild the static dashboard (build_site.py).

Growth against a baseline year and the data-quality status of every value
are computed on the page from these outputs, using the thresholds and
baseline rules exported in metadata.json. See
design-notes/2026-12-01-history-baselines-and-boundaries.md for the reasoning.

Usage:
    python process_data.py                    # fetch PUDL stable data if newer, then process
    python process_data.py --release nightly  # use PUDL nightly build
    python process_data.py --skip-download    # use files already in inputs/
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from boundaries import build_boundaries
from build_site import build_site
from fetch_data import RELEASES, fetch_pudl

# ---------------------------------------------------------------------------
# Configuration: every judgment call lives here
# ---------------------------------------------------------------------------
MIN_HOURS_FOR_COMPLETE_MONTH = 672   # 28 days x 24 hours
ESTIMATED_CAUTION = 0.10             # > 10% of demand estimated by PUDL -> Caution
ESTIMATED_UNRELIABLE = 0.50          # > 50% -> Unreliable
FIXED_BASELINE_YEAR = 2022           # Apr 2022 - Mar 2023: the only baseline for BAs and subregions
LONG_BASELINE_FIRST_YEAR = 2017      # regions and Lower 48 may use any baseline from Apr 2017 on
HISTORY_START = "2015-07-01"         # first EIA 930 data

INPUTS = Path("inputs")
OPERATIONS = INPUTS / "out_eia930__hourly_operations.parquet"
SUBREGION = INPUTS / "out_eia930__hourly_subregion_demand.parquet"
AGGREGATED = INPUTS / "out_eia930__hourly_aggregated_demand.parquet"
BA_CODES = INPUTS / "core_eia__codes_balancing_authorities.parquet"
SUBREGION_CODES = INPUTS / "core_eia__codes_balancing_authority_subregions.parquet"
BA_POSITIONS = INPUTS / "ba_centroids.csv"              # fallback map positions (BAs without an outline)
SUBREGION_POSITIONS = INPUTS / "ba_subregion_centroids.csv"
BOUNDARIES = INPUTS / "boundaries.json"
OUTPUT_ENTITIES = INPUTS / "growth_metrics.csv"
OUTPUT_QUARTERLY = INPUTS / "quarterly_metrics.csv"
OUTPUT_METADATA = INPUTS / "metadata.json"

LOWER48_ID = "US48"


# ---------------------------------------------------------------------------
# Loading: hourly demand plus the MWh PUDL estimated, per entity and hour
# ---------------------------------------------------------------------------
def _with_estimates(df: pd.DataFrame) -> pd.DataFrame:
    df["demand_mwh"] = df.demand_imputed_pudl_mwh.fillna(df.demand_reported_mwh)
    df["est_mwh"] = df.demand_mwh.where(df.demand_imputed_pudl_mwh_imputation_code.notna(), 0.0)
    return df.dropna(subset=["demand_mwh"])


def load_ba_hourly() -> pd.DataFrame:
    cols = ["datetime_utc", "balancing_authority_code_eia", "demand_reported_mwh",
            "demand_imputed_pudl_mwh", "demand_imputed_pudl_mwh_imputation_code"]
    df = _with_estimates(pd.read_parquet(OPERATIONS, columns=cols))
    return df.rename(columns={"balancing_authority_code_eia": "entity_id"})[
        ["datetime_utc", "entity_id", "demand_mwh", "est_mwh"]]


def load_subregion_hourly() -> tuple[pd.DataFrame, dict[str, str]]:
    cols = ["datetime_utc", "balancing_authority_code_eia", "balancing_authority_subregion_code_eia",
            "demand_reported_mwh", "demand_imputed_pudl_mwh", "demand_imputed_pudl_mwh_imputation_code"]
    df = _with_estimates(pd.read_parquet(SUBREGION, columns=cols))
    # Parent BA as reported in the demand data itself (most recent assignment)
    parent = (df.sort_values("datetime_utc")
              .drop_duplicates("balancing_authority_subregion_code_eia", keep="last")
              .set_index("balancing_authority_subregion_code_eia").balancing_authority_code_eia.to_dict())
    df = df.rename(columns={"balancing_authority_subregion_code_eia": "entity_id"})
    return df[["datetime_utc", "entity_id", "demand_mwh", "est_mwh"]], parent


def load_aggregate_hourly(level: str, ba_all: pd.DataFrame, region_of: dict[str, str]) -> pd.DataFrame:
    """
    Region or Lower 48 totals from PUDL (already summed from BAs), with the
    estimated MWh in each hour summed from member BAs using the same mapping.
    """
    df = pd.read_parquet(AGGREGATED)
    df = df[df.aggregation_level == level]
    df = df.rename(columns={"aggregation_group": "entity_id", "demand_imputed_pudl_mwh": "demand_mwh"})
    if level == "conus":
        df["entity_id"] = LOWER48_ID
        est = ba_all.groupby("datetime_utc", as_index=False).est_mwh.sum().assign(entity_id=LOWER48_ID)
    else:
        est = (ba_all.assign(entity_id=ba_all.entity_id.map(region_of)).dropna(subset=["entity_id"])
               .groupby(["entity_id", "datetime_utc"], as_index=False).est_mwh.sum())
    df = df.dropna(subset=["demand_mwh"])[["datetime_utc", "entity_id", "demand_mwh"]]
    df = df.merge(est, on=["entity_id", "datetime_utc"], how="left")
    df["est_mwh"] = df.est_mwh.fillna(0.0).clip(upper=df.demand_mwh)
    return df


# ---------------------------------------------------------------------------
# Monthly building blocks
# ---------------------------------------------------------------------------
def monthly(df: pd.DataFrame) -> pd.DataFrame:
    """
    One row per entity-month: hours present, total demand, MWh in estimated
    hours, the peak hour (time, MWh, and the share of that hour PUDL
    estimated), and whether the month is complete.
    """
    df = df[df.datetime_utc >= HISTORY_START].copy()
    df["month"] = df.datetime_utc.dt.to_period("M")
    g = df.groupby(["entity_id", "month"])
    out = g.agg(hours=("datetime_utc", "nunique"), mwh=("demand_mwh", "sum"), est_mwh=("est_mwh", "sum"))
    peak = df.loc[g.demand_mwh.idxmax()].set_index(["entity_id", "month"])
    out["peak_mwh"] = peak.demand_mwh
    out["peak_est_share"] = (peak.est_mwh / peak.demand_mwh).where(peak.demand_mwh > 0, 0.0)
    out["peak_time"] = peak.datetime_utc
    out = out.reset_index()
    out["complete"] = out.hours >= MIN_HOURS_FOR_COMPLETE_MONTH
    return out


def _peak_of(rows: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """The month holding the highest peak within each group."""
    return rows.loc[rows.groupby(keys).peak_mwh.idxmax()].set_index(keys)


def quarterly(m: pd.DataFrame) -> pd.DataFrame:
    """
    Quarterly average and peak demand (GW) with estimated shares; only
    quarters with three complete months.
    """
    c = m[m.complete].copy()
    c["quarter"] = c.month.dt.asfreq("Q").astype(str)
    keys = ["entity_id", "quarter"]
    q = c.groupby(keys).agg(n=("month", "nunique"), mwh=("mwh", "sum"), hours=("hours", "sum"), est_mwh=("est_mwh", "sum"))
    pk = _peak_of(c, keys)
    q["peak_demand_gw"] = pk.peak_mwh / 1000
    q["peak_estimated_share"] = pk.peak_est_share
    q["peak_hour_utc"] = pk.peak_time.dt.strftime("%Y-%m-%d %H:00")
    q = q[q.n == 3].reset_index()
    q["avg_demand_gw"] = q.mwh / q.hours / 1000
    q["estimated_share"] = q.est_mwh / q.mwh
    return q[keys + ["avg_demand_gw", "estimated_share", "peak_demand_gw", "peak_estimated_share", "peak_hour_utc"]]


def rolling_windows(m: pd.DataFrame, last_month: pd.Period) -> pd.DataFrame:
    """Peak and total load in the recent 12 complete months vs the prior 12, with coverage."""
    out = []
    for label, end in (("recent", last_month), ("prior", last_month - 12)):
        w = m[(m.month > end - 12) & (m.month <= end) & m.complete]
        s = w.groupby("entity_id").agg(months=("month", "nunique"), mwh=("mwh", "sum"), est=("est_mwh", "sum"))
        pk = _peak_of(w, ["entity_id"])
        out.append(pd.DataFrame({
            f"peak_demand_gw_{label}": pk.peak_mwh / 1000,
            f"peak_hour_utc_{label}": pk.peak_time.dt.strftime("%Y-%m-%d %H:00"),
            f"peak_estimated_share_{label}": pk.peak_est_share,
            f"total_load_twh_{label}": s.mwh / 1e6,
            f"complete_months_{label}": s.months,
            f"estimated_share_{label}": s.est / s.mwh,
        }))
    r = out[0].join(out[1], how="outer")
    r["peak_demand_growth_gw"] = r.peak_demand_gw_recent - r.peak_demand_gw_prior
    r["peak_demand_growth_pct"] = r.peak_demand_growth_gw / r.peak_demand_gw_prior * 100
    r["total_load_growth_twh"] = r.total_load_twh_recent - r.total_load_twh_prior
    r["total_load_growth_pct"] = r.total_load_growth_twh / r.total_load_twh_prior * 100
    r[["complete_months_recent", "complete_months_prior"]] = r[["complete_months_recent", "complete_months_prior"]].fillna(0)
    return r.reset_index()


# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Build dashboard metrics from PUDL EIA 930 data.")
    parser.add_argument("--release", choices=RELEASES, default="stable", help="PUDL release to fetch")
    parser.add_argument("--skip-download", action="store_true", help="use files already in inputs/")
    args = parser.parse_args()

    print("=" * 60 + "\nEIA 930 Load Growth Data Processing\n" + "=" * 60)
    if not args.skip_download:
        fetch_pudl(args.release)
        print()

    # Reference data from PUDL
    codes = pd.read_parquet(BA_CODES)
    gen_only = set(codes[codes.is_generation_only.fillna(False)].code)
    ba_name = codes.set_index("code").description.to_dict()
    region_of = codes.set_index("code").balancing_authority_region_code_eia.str.lower().dropna().to_dict()
    region_name = (codes.dropna(subset=["balancing_authority_region_code_eia"])
                   .assign(r=lambda d: d.balancing_authority_region_code_eia.str.lower())
                   .drop_duplicates("r").set_index("r").balancing_authority_region_name_eia.to_dict())
    sub_codes = pd.read_parquet(SUBREGION_CODES)
    sub_name = sub_codes.set_index("balancing_authority_subregion_code_eia").balancing_authority_subregion_name_eia.to_dict()
    retired = codes.set_index("code").balancing_authority_retirement_date.dropna().astype(str).to_dict()
    print(f"Excluding {len(gen_only)} generation-only BAs: {', '.join(sorted(gen_only))}")

    # Hourly data -> monthly building blocks
    print("Loading hourly demand...")
    ba_all = load_ba_hourly()                         # all BAs: PUDL's region totals include them
    sub, sub_parent = load_subregion_hourly()
    print("Summarizing by month...")
    m_ba = monthly(ba_all[~ba_all.entity_id.isin(gen_only)])
    m_sub = monthly(sub)
    m_reg = monthly(load_aggregate_hourly("region", ba_all, region_of))
    m_us = monthly(load_aggregate_hourly("conus", ba_all, region_of))

    last_month = m_ba[m_ba.complete].month.max()
    print(f"  Last complete month: {last_month}")

    # Outlines (also give label points for BA and region bubbles)
    outlines = build_boundaries(keep_bas=set(m_ba.entity_id))
    ba_pts = {f["properties"]["id"]: (f["properties"]["lat"], f["properties"]["lon"]) for f in outlines["ba"]["features"]}
    reg_pts = {f["properties"]["id"]: (f["properties"]["lat"], f["properties"]["lon"]) for f in outlines["region"]["features"]}
    ba_fallback = pd.read_csv(BA_POSITIONS).set_index("ba_code")[["latitude", "longitude"]].apply(tuple, axis=1).to_dict()
    sub_pos = pd.read_csv(SUBREGION_POSITIONS).set_index("subregion_code")[["latitude", "longitude"]].apply(tuple, axis=1).to_dict()

    # Entity tables
    entity_types = {"region": m_reg, "conus": m_us, "ba": m_ba, "subregion": m_sub}
    quarterly_rows, windows = [], {}
    for etype, m in entity_types.items():
        q = quarterly(m).assign(entity_type=etype)
        quarterly_rows.append(q)
        windows[etype] = rolling_windows(m, last_month).set_index("entity_id")

    def entity_row(level, etype, eid):
        w = windows[etype].loc[eid].to_dict() if eid in windows[etype].index else {}
        if etype == "region":
            name, parent, region, pos = region_name.get(eid, eid.upper()), "", eid, reg_pts.get(eid)
        elif etype == "conus":
            name, parent, region, pos = "Lower 48 states", "", "", None
        elif etype == "ba":
            name, parent, region = ba_name.get(eid, eid), "", region_of.get(eid, "")
            pos = ba_pts.get(eid) or ba_fallback.get(eid)
        else:
            parent = sub_parent.get(eid, "")
            name, region, pos = sub_name.get(eid, eid), region_of.get(parent, ""), sub_pos.get(eid)
        return {
            "agg_level": level, "entity_type": etype, "entity_id": eid, "display_name": name,
            "parent_ba": parent, "region": region,
            "latitude": pos[0] if pos else None, "longitude": pos[1] if pos else None,
            "has_outline": (etype == "region" and eid in reg_pts) or (etype == "ba" and eid in ba_pts),
            "retired": retired.get(eid, "") if etype == "ba" else "",
            **w,
        }

    bas = sorted(m_ba.entity_id.unique())
    subs = sorted(m_sub.entity_id.unique())
    bas_with_subs = {sub_parent[s] for s in subs if s in sub_parent}
    rows = (
        [entity_row("most_aggregated", "region", r) for r in sorted(m_reg.entity_id.unique())]
        + [entity_row("most_aggregated", "conus", LOWER48_ID)]
        + [entity_row("middle_aggregated", "ba", b) for b in bas]
        + [entity_row("least_aggregated", "subregion", s) for s in subs]
        + [entity_row("least_aggregated", "ba", b) for b in bas if b not in bas_with_subs]
    )
    entities = pd.DataFrame(rows)
    entities.to_csv(OUTPUT_ENTITIES, index=False)
    qdf = pd.concat(quarterly_rows, ignore_index=True)[
        ["entity_type", "entity_id", "quarter", "avg_demand_gw", "estimated_share",
         "peak_demand_gw", "peak_estimated_share", "peak_hour_utc"]]
    qdf.to_csv(OUTPUT_QUARTERLY, index=False)
    print(f"\nSaved {len(entities)} rows to {OUTPUT_ENTITIES} and {len(qdf):,} entity-quarters to {OUTPUT_QUARTERLY}")
    for level, n in entities.agg_level.value_counts().items():
        print(f"  {level}: {n}")

    # Sanity check: subregion positions should fall inside their parent BA's outline
    try:
        from shapely.geometry import Point, shape
        polys = {f["properties"]["id"]: shape(f["geometry"]) for f in outlines["ba"]["features"]}
        outside = [s for s in subs if sub_parent.get(s) in polys and s in sub_pos
                   and not polys[sub_parent[s]].buffer(0.5).contains(Point(sub_pos[s][1], sub_pos[s][0]))]
        if outside:
            print(f"  Note: subregion positions outside their parent BA outline: {', '.join(outside)}")
    except ImportError:
        pass

    # Metadata for the page
    pudl_updated = max(pd.Timestamp(p.stat().st_mtime, unit="s") for p in (OPERATIONS, SUBREGION, AGGREGATED))
    metadata = {
        "pudl_release": "local files" if args.skip_download else args.release,
        "pudl_updated": pudl_updated.date().isoformat(),
        "last_complete_month": str(last_month),
        "recent_window": [str(last_month - 11), str(last_month)],
        "prior_window": [str(last_month - 23), str(last_month - 12)],
        "eia861_year": outlines["eia861_year"],
        "processed": pd.Timestamp.now().date().isoformat(),
        "thresholds": {"estimated_caution": ESTIMATED_CAUTION, "estimated_unreliable": ESTIMATED_UNRELIABLE},
        "baselines": {
            "fixed_year": FIXED_BASELINE_YEAR,
            "long_first_year": LONG_BASELINE_FIRST_YEAR,
            "long_baseline_types": ["region", "conus"],
        },
    }
    OUTPUT_METADATA.write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Saved run metadata to {OUTPUT_METADATA}\n")
    build_site()


if __name__ == "__main__":
    main()
