"""
build_site.py — Build the static dashboard (docs/index.html).

Embeds the pipeline outputs into site/template.html, producing one
self-contained page that GitHub Pages serves from docs/:

- inputs/growth_metrics.csv    one row per geography per level (rolling 12-month metrics)
- inputs/quarterly_metrics.csv quarterly average and peak demand, with estimated shares
- inputs/boundaries.json       simplified BA and region outlines
- inputs/metadata.json         data dates, thresholds and baseline rules

process_data.py calls this automatically. Run it on its own after editing
the template:

    python build_site.py
"""

import json
import math
from pathlib import Path

import pandas as pd

INPUTS = Path("inputs")
ENTITIES_CSV = INPUTS / "growth_metrics.csv"
QUARTERLY_CSV = INPUTS / "quarterly_metrics.csv"
BOUNDARIES_JSON = INPUTS / "boundaries.json"
METADATA_JSON = INPUTS / "metadata.json"
TEMPLATE = Path("site/template.html")
OUTPUT = Path("docs/index.html")
PLACEHOLDER = "/*__DASHBOARD_DATA__*/null"
PEAK_EPOCH = "2015-01-01T00:00:00Z"


def _clean(value, digits=4):
    """JSON-safe value: NaN -> None, floats rounded to keep the page small."""
    if isinstance(value, float):
        return None if math.isnan(value) else round(value, digits)
    if isinstance(value, (bool,)):
        return value
    return value


def build_site() -> Path:
    entities = pd.read_csv(ENTITIES_CSV, dtype={"entity_id": str})
    rows = []
    for rec in entities.to_dict(orient="records"):
        row = {k: _clean(v) for k, v in rec.items()}
        rows.append({k: v for k, v in row.items() if v is not None and v != ""})

    # Quarterly series as compact arrays aligned to one shared quarter list
    q = pd.read_csv(QUARTERLY_CSV, dtype={"entity_id": str})
    quarters = sorted(q.quarter.unique())
    idx = {k: i for i, k in enumerate(quarters)}
    # Peak hours as whole hours since PEAK_EPOCH (compact; decoded on the page)
    epoch = pd.Timestamp(PEAK_EPOCH).tz_localize(None)   # peak_hour_utc values are naive UTC
    q["peak_hour_n"] = ((pd.to_datetime(q.peak_hour_utc) - epoch) / pd.Timedelta(hours=1)).round().astype("Int64")
    series = {}
    for (etype, eid), g in q.groupby(["entity_type", "entity_id"]):
        cols = {k: [None] * len(quarters) for k in ("avg", "est", "peak", "pest", "ph")}
        for r in g.itertuples():
            i = idx[r.quarter]
            cols["avg"][i] = _clean(r.avg_demand_gw, 3)
            cols["est"][i] = _clean(r.estimated_share, 3)
            cols["peak"][i] = _clean(r.peak_demand_gw, 3)
            cols["pest"][i] = _clean(r.peak_estimated_share, 3)
            cols["ph"][i] = None if pd.isna(r.peak_hour_n) else int(r.peak_hour_n)
        series[f"{etype}:{eid}"] = cols

    outlines = json.loads(BOUNDARIES_JSON.read_text()) if BOUNDARIES_JSON.exists() else None
    meta = json.loads(METADATA_JSON.read_text()) if METADATA_JSON.exists() else {}
    payload = json.dumps(
        {"meta": meta, "rows": rows, "quarters": quarters, "series": series, "outlines": outlines,
         "peak_epoch": PEAK_EPOCH},
        separators=(",", ":"),
    )
    payload = payload.replace("</", "<\\/")   # keep the JSON from closing the <script> element

    template = TEMPLATE.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise ValueError(f"{TEMPLATE} is missing the data placeholder {PLACEHOLDER!r}")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(template.replace(PLACEHOLDER, payload), encoding="utf-8")
    (OUTPUT.parent / ".nojekyll").touch()
    print(f"Built {OUTPUT} ({OUTPUT.stat().st_size / 1024:,.0f} KB, {len(rows)} rows, {len(quarters)} quarters)")
    return OUTPUT


if __name__ == "__main__":
    build_site()
