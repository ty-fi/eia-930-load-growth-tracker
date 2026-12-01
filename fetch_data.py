"""
fetch_data.py — Download source data into inputs/.

- EIA 930 hourly demand, BA/subregion code tables and EIA-861 service
  territory and sales tables, from Catalyst Cooperative's PUDL S3 bucket
- Census cartographic-boundary county shapes (for map outlines)

A file is downloaded only if it is missing locally or the remote copy has
changed (by Last-Modified and size). After a download, the local file's
modification time is set to the remote Last-Modified time. Downloaded files
are gitignored.

Usage:
    python fetch_data.py                    # PUDL stable release (default)
    python fetch_data.py --release nightly  # PUDL nightly build
    python fetch_data.py --force            # re-download everything
"""

import argparse
import os
import shutil
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

PUDL_BASE_URL = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop"
RELEASES = ("stable", "nightly")
INPUT_DIR = Path("inputs")

PUDL_TABLES = [
    "out_eia930__hourly_operations",
    "out_eia930__hourly_subregion_demand",
    "out_eia930__hourly_aggregated_demand",
    "core_eia__codes_balancing_authorities",
    "core_eia__codes_balancing_authority_subregions",
    "core_eia861__yearly_service_territory",
    "core_eia861__yearly_sales",
]

COUNTY_SHAPES_URL = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_county_20m.zip"
COUNTY_SHAPES = INPUT_DIR / "cb_2024_us_county_20m.zip"


def _remote_info(url: str) -> tuple[float, int]:
    """Return (last_modified_epoch, content_length) for a URL via HEAD."""
    req = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(req, timeout=60) as resp:
        last_modified = parsedate_to_datetime(resp.headers["Last-Modified"]).timestamp()
        length = int(resp.headers.get("Content-Length", 0))
    return last_modified, length


def _download(url: str, dest: Path, remote_mtime: float) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as resp, open(tmp, "wb") as f:
        shutil.copyfileobj(resp, f, length=1024 * 1024)
    tmp.replace(dest)
    os.utime(dest, (remote_mtime, remote_mtime))


def fetch(url: str, dest: Path, force: bool = False) -> Path:
    """Download url to dest unless the local copy is already current."""
    remote_mtime, remote_len = _remote_info(url)
    up_to_date = (
        dest.exists()
        and dest.stat().st_size == remote_len
        and abs(dest.stat().st_mtime - remote_mtime) < 1
    )
    if up_to_date and not force:
        print(f"  {dest.name}: up to date")
    else:
        print(f"  {dest.name}: downloading {remote_len / 1e6:,.1f} MB...")
        _download(url, dest, remote_mtime)
    return dest


def fetch_pudl(release: str = "stable", force: bool = False) -> list[Path]:
    """Ensure all source files are present and current in inputs/."""
    if release not in RELEASES:
        raise ValueError(f"release must be one of {RELEASES}, got {release!r}")
    INPUT_DIR.mkdir(exist_ok=True)
    print(f"Checking PUDL {release} release...")
    paths = [
        fetch(f"{PUDL_BASE_URL}/{release}/{t}.parquet", INPUT_DIR / f"{t}.parquet", force)
        for t in PUDL_TABLES
    ]
    print("Checking Census county shapes...")
    paths.append(fetch(COUNTY_SHAPES_URL, COUNTY_SHAPES, force))
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--release", choices=RELEASES, default="stable")
    parser.add_argument("--force", action="store_true", help="re-download even if up to date")
    args = parser.parse_args()
    fetch_pudl(args.release, args.force)


if __name__ == "__main__":
    main()
