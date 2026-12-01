"""
build_site.py — Build the static dashboard (docs/index.html).

Embeds inputs/growth_metrics.csv and inputs/metadata.json into
site/template.html, producing a single self-contained page that GitHub Pages
serves from docs/. process_data.py calls this automatically; run it on its
own after editing the template:

    python build_site.py
"""

import json
import math
from pathlib import Path

import pandas as pd

METRICS_CSV = Path("inputs/growth_metrics.csv")
METADATA_JSON = Path("inputs/metadata.json")
TEMPLATE = Path("site/template.html")
OUTPUT = Path("docs/index.html")
PLACEHOLDER = "/*__DASHBOARD_DATA__*/null"


def _clean(value):
    """JSON-safe value: NaN -> None, floats rounded to keep the page small."""
    if isinstance(value, float):
        if math.isnan(value):
            return None
        return round(value, 4)
    return value


def build_site() -> Path:
    df = pd.read_csv(METRICS_CSV)
    rows = [
        {k: _clean(v) for k, v in rec.items() if _clean(v) is not None}
        for rec in df.to_dict(orient="records")
    ]
    meta = json.loads(METADATA_JSON.read_text()) if METADATA_JSON.exists() else {}
    payload = json.dumps({"meta": meta, "rows": rows}, separators=(",", ":"))
    # Keep the JSON from closing the surrounding <script> element
    payload = payload.replace("</", "<\\/")

    template = TEMPLATE.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise ValueError(f"{TEMPLATE} is missing the data placeholder {PLACEHOLDER!r}")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(template.replace(PLACEHOLDER, payload), encoding="utf-8")
    (OUTPUT.parent / ".nojekyll").touch()
    print(f"Built {OUTPUT} ({OUTPUT.stat().st_size / 1024:,.0f} KB, {len(rows)} rows)")
    return OUTPUT


if __name__ == "__main__":
    build_site()
