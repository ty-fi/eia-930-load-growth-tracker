"""
boundaries.py — Build approximate BA and region outlines from EIA-861.

Follows the county-assignment method of PNNL's electricity_entity_boundaries
(Burleyson et al., github.com/IMMM-SFA/electricity_entity_boundaries),
applied to PUDL's EIA-861 tables for the latest final year:

1. EIA-861 lists the counties each utility serves and each utility's retail
   sales by state and balancing authority.
2. Each county goes to the BA with the most retail sales among the utilities
   serving it.
3. Counties are merged into BA outlines, and BA outlines into region outlines
   (PUDL's BA-to-region mapping).

Writes inputs/boundaries.json: simplified GeoJSON outlines plus a label point
for each BA and region. That file is committed, so the site can be rebuilt
without the geometry libraries. Outlines are only drawn on the map; no metric
depends on them.

Usage:
    python boundaries.py
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

INPUTS = Path("inputs")
TERRITORY = INPUTS / "core_eia861__yearly_service_territory.parquet"
SALES = INPUTS / "core_eia861__yearly_sales.parquet"
BA_CODES = INPUTS / "core_eia__codes_balancing_authorities.parquet"
COUNTIES = INPUTS / "cb_2024_us_county_20m.zip"
OUTPUT = INPUTS / "boundaries.json"

NON_CONUS_STATE_FIPS = {"02", "15", "60", "66", "69", "72", "78"}
EQUAL_AREA = "EPSG:5070"         # CONUS Albers, meters
SIMPLIFY_METERS = 4000           # outline detail; larger = smaller file
COORD_DECIMALS = 3               # ~100 m


def county_to_ba(year: int) -> pd.DataFrame:
    """Primary BA for each county: the BA with the most retail sales among the county's utilities."""
    terr = pd.read_parquet(TERRITORY)
    terr = terr[pd.to_datetime(terr.report_date).dt.year == year]
    terr["fips"] = terr.county_id_fips.astype(str).str.zfill(5)

    sales = pd.read_parquet(SALES)
    sales = sales[(pd.to_datetime(sales.report_date).dt.year == year) & (sales.business_model == "retail")]
    sales = sales[sales.balancing_authority_code_eia.notna() & (sales.balancing_authority_code_eia != "UNK")]
    weights = (
        sales.groupby(["utility_id_eia", "state", "balancing_authority_code_eia"], as_index=False)
        .sales_mwh.sum()
    )

    pairs = terr[["fips", "utility_id_eia", "state"]].drop_duplicates().merge(weights, on=["utility_id_eia", "state"])
    by_ba = pairs.groupby(["fips", "balancing_authority_code_eia"], as_index=False).sales_mwh.sum()
    primary = by_ba.sort_values("sales_mwh", ascending=False).drop_duplicates("fips")
    return primary.rename(columns={"balancing_authority_code_eia": "ba_code"})[["fips", "ba_code"]]


def _round_coords(obj, nd=COORD_DECIMALS):
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(v, nd) for v in obj]
        return [_round_coords(o, nd) for o in obj]
    return obj


def _features(gdf: gpd.GeoDataFrame, id_col: str) -> dict:
    """Simplify a non-overlapping set of polygons together, add label points, return GeoJSON."""
    gdf = gdf.copy()
    # Simplify as a coverage so shared borders stay shared (no slivers or gaps)
    gdf["geometry"] = shapely.coverage_simplify(gdf.geometry.values, SIMPLIFY_METERS)
    centroid = gdf.geometry.centroid
    label = centroid.where(centroid.within(gdf.geometry), gdf.geometry.representative_point())
    label = gpd.GeoSeries(label, crs=EQUAL_AREA).to_crs("EPSG:4326")
    out = gdf.to_crs("EPSG:4326")
    feats = []
    for (_, row), pt in zip(out.iterrows(), label):
        geom = row.geometry.__geo_interface__
        feats.append({
            "type": "Feature",
            "properties": {"id": row[id_col], "lat": round(pt.y, 3), "lon": round(pt.x, 3), "counties": int(row.counties)},
            "geometry": {"type": geom["type"], "coordinates": _round_coords(geom["coordinates"])},
        })
    return {"type": "FeatureCollection", "features": feats}


def build_boundaries(keep_bas: set[str] | None = None) -> dict:
    """Build BA and region outlines; keep_bas limits output to BAs shown on the dashboard."""
    terr_years = pd.to_datetime(pd.read_parquet(TERRITORY, columns=["report_date"]).report_date).dt.year
    year = int(terr_years.max())
    print(f"Building outlines from EIA-861 {year} (county method after PNNL)...")

    assign = county_to_ba(year)
    counties = gpd.read_file(COUNTIES)[["GEOID", "STATEFP", "geometry"]]
    counties = counties[~counties.STATEFP.isin(NON_CONUS_STATE_FIPS)].to_crs(EQUAL_AREA)
    counties = counties.merge(assign, left_on="GEOID", right_on="fips", how="left")
    unassigned = counties.ba_code.isna().sum()

    codes = pd.read_parquet(BA_CODES)
    region_of = dict(zip(codes.code, codes.balancing_authority_region_code_eia.str.lower()))

    ba = counties.dropna(subset=["ba_code"]).dissolve(by="ba_code", aggfunc={"GEOID": "count"})
    ba = ba.rename(columns={"GEOID": "counties"}).reset_index()
    if keep_bas is not None:
        dropped = sorted(set(ba.ba_code) - keep_bas)
        ba = ba[ba.ba_code.isin(keep_bas)]
    else:
        dropped = []
    ba["region"] = ba.ba_code.map(region_of)
    region = ba.dropna(subset=["region"]).dissolve(by="region", aggfunc={"counties": "sum"}).reset_index()

    result = {
        "eia861_year": year,
        "ba": _features(ba, "ba_code"),
        "region": _features(region, "region"),
    }
    print(f"  {len(counties):,} CONUS counties, {unassigned} without a BA in EIA-861")
    print(f"  {len(ba)} BA outlines, {len(region)} region outlines"
          + (f"; skipped BAs not on the dashboard: {', '.join(dropped)}" if dropped else ""))
    OUTPUT.write_text(json.dumps(result, separators=(",", ":")))
    print(f"  Saved {OUTPUT} ({OUTPUT.stat().st_size / 1024:,.0f} KB)")
    return result


if __name__ == "__main__":
    build_boundaries()
