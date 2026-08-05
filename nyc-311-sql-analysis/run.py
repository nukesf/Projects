#!/usr/bin/env python3
"""
NYC 311 Service Requests — SQL analysis runner.

Usage
-----
  python run.py --fetch                 # download real data (default: 2023-01-01 to 2024-12-31)
  python run.py                         # run analysis against data/raw.parquet
  python run.py --fixture               # run against tests/fixture.csv (verifies SQL only)
  python run.py --fetch --start 2024-01-01 --end 2024-12-31

Notes
-----
* Data source is NYC Open Data (Socrata), dataset erm2-nwe9.
* A Socrata app token is optional but avoids throttling on large pulls:
  export SODA_APP_TOKEN=your_token
* Findings are written to output/FINDINGS.md directly from query results.
  Nothing in that file is typed by hand.
"""

import argparse
import os
import sys
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).parent
SQL = ROOT / "sql"
OUT = ROOT / "output"
DATA = ROOT / "data"

RESOURCE = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
COLUMNS = [
    "unique_key", "created_date", "closed_date", "agency", "agency_name",
    "complaint_type", "descriptor", "status", "borough", "incident_zip",
    "incident_address", "open_data_channel_type",
]
PAGE = 50_000


def month_windows(start: str, end: str):
    """Yield (from, to) ISO date strings, one calendar month at a time."""
    import datetime as dt
    a = dt.date.fromisoformat(start)
    b = dt.date.fromisoformat(end)
    a = a.replace(day=1)
    while a < b:
        nxt = (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield a.isoformat(), min(nxt, b).isoformat()
        a = nxt


def fetch(start: str, end: str) -> Path:
    """
    Fetch month by month, one parquet part per month.

    Socrata degrades badly on deep offset pagination -- past roughly 200k rows the
    requests slow to a crawl and then time out. Chunking by month keeps every offset
    small. It also makes the whole thing resumable: completed months are skipped, so
    an interrupted run picks up where it stopped instead of starting over.
    """
    import pandas as pd
    import requests
    from io import StringIO

    parts_dir = DATA / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)

    headers = {
        "User-Agent": "nyc311-sql-analysis/1.0 (+https://github.com/nukesf)",
        "Accept": "text/csv",
    }
    token = (os.environ.get("SODA_APP_TOKEN") or "").strip().strip('"').strip("'")
    if token:
        headers["X-App-Token"] = token
        print(f"Using app token ending ...{token[-4:]}")
    else:
        print("! No SODA_APP_TOKEN set — works, but slower. Not required.\n")

    windows = list(month_windows(start, end))
    print(f"{len(windows)} month(s) to fetch: {windows[0][0]} → {windows[-1][1]}\n")

    for i, (w_from, w_to) in enumerate(windows, 1):
        part = parts_dir / f"{w_from[:7]}.parquet"
        if part.exists():
            print(f"[{i}/{len(windows)}] {w_from[:7]}  already downloaded, skipping")
            continue

        rows, offset = [], 0
        while True:
            params = {
                "$select": ",".join(COLUMNS),
                "$where": (f"created_date >= '{w_from}T00:00:00' "
                           f"AND created_date < '{w_to}T00:00:00'"),
                "$order": "unique_key",
                "$limit": PAGE,
                "$offset": offset,
            }
            for attempt in range(5):
                try:
                    r = requests.get(RESOURCE, params=params, headers=headers, timeout=300)
                    if r.status_code in (401, 403):
                        print(f"\n  HTTP {r.status_code}: {r.text[:300]}")
                        if "X-App-Token" in headers:
                            print("  Dropping the app token and retrying (invalid token → 403).")
                            headers.pop("X-App-Token")
                            continue
                        sys.exit("Refused without a token — check network/VPN.")
                    if r.status_code == 429:
                        raise RuntimeError("rate limited (429)")
                    r.raise_for_status()
                    break
                except Exception as exc:
                    if attempt == 4:
                        raise
                    wait = 2 ** attempt * 5
                    print(f"    retry in {wait}s ({type(exc).__name__})")
                    time.sleep(wait)

            chunk = pd.read_csv(StringIO(r.text), dtype=str)
            if chunk.empty:
                break
            rows.append(chunk)
            offset += PAGE
            if len(chunk) < PAGE:
                break

        if rows:
            df = pd.concat(rows, ignore_index=True)
            df.to_parquet(part, index=False)
            print(f"[{i}/{len(windows)}] {w_from[:7]}  {len(df):>7,} rows → {part.name}")
        else:
            print(f"[{i}/{len(windows)}] {w_from[:7]}  no rows")

    parts = sorted(parts_dir.glob("*.parquet"))
    if not parts:
        sys.exit("Nothing downloaded — check your date range.")

    df = pd.concat([pd.read_parquet(f) for f in parts], ignore_index=True)
    path = DATA / "raw.parquet"
    df.to_parquet(path, index=False)
    print(f"\n✓ combined {len(parts)} month(s), {len(df):,} rows → {path}")
    print(f"  (month parts kept in {parts_dir} — delete to force a re-download)")
    return path


def load(con: duckdb.DuckDBPyConnection, source: Path, is_fixture: bool) -> None:
    reader = (f"read_csv_auto('{source}', header=true, all_varchar=true)"
              if source.suffix == ".csv" else f"read_parquet('{source}')")
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_311 AS
        SELECT
            TRY_CAST(unique_key AS BIGINT)              AS unique_key,
            TRY_CAST(created_date AS TIMESTAMP)         AS created_date,
            TRY_CAST(closed_date AS TIMESTAMP)          AS closed_date,
            agency, complaint_type, descriptor, status, borough,
            incident_zip, incident_address, open_data_channel_type
        FROM {reader}
        WHERE TRY_CAST(created_date AS TIMESTAMP) IS NOT NULL
    """)
    n = con.execute("SELECT COUNT(*) FROM raw_311").fetchone()[0]
    label = "FIXTURE (synthetic)" if is_fixture else "real data"
    print(f"loaded {n:,} rows from {label}")
    con.execute((SQL / "00_clean.sql").read_text())


def md_table(rel, limit: int) -> str:
    df = rel.df().head(limit)
    if df.empty:
        return "_no rows_\n"
    head = "| " + " | ".join(df.columns) + " |"
    rule = "|" + "|".join("---" for _ in df.columns) + "|"
    body = "\n".join(
        "| " + " | ".join("" if v is None else str(v) for v in row) + " |"
        for row in df.itertuples(index=False)
    )
    return f"{head}\n{rule}\n{body}\n"


STEPS = [
    ("01_data_quality.sql", "Data quality audit", 5,
     "Read this before anything else. Every figure below is computed only from records "
     "that survive these checks."),
    ("02_concentration.sql", "Where the volume concentrates", 20,
     "Cumulative share is the column that matters — it answers how few complaint types "
     "you would need to address to cover most of the queue."),
    ("03_resolution_time.sql", "How long people wait", 20,
     "Median and p90 are both shown deliberately. Duration curves are right-skewed, so "
     "the mean is misleading and the p90 is where dissatisfaction lives."),
    ("07_backlog_aging.sql", "Open backlog by age", 15,
     "A single open count hides the difference between a four-day-old request and a "
     "four-hundred-day-old one."),
    ("04_repeat_locations.sql", "Chronic addresses", 20,
     "Same address, same complaint type, repeatedly. Invisible to any count grouped only "
     "by type, and usually the sign of a condition nobody fixed."),
    ("05_agency_comparison.sql", "Agency comparison, within complaint type", 25,
     "Ranked inside each complaint type so only agencies doing comparable work are "
     "compared. Ranking agencies overall would mostly measure what work they were given."),
    ("06_trend.sql", "Monthly volume and year-over-year change", 30,
     "The first twelve months have no YoY comparison by construction."),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="download real data first")
    ap.add_argument("--fixture", action="store_true", help="run against the synthetic fixture")
    ap.add_argument("--start", default="2023-01-01")
    ap.add_argument("--end", default="2025-01-01")
    args = ap.parse_args()

    OUT.mkdir(exist_ok=True)

    if args.fetch:
        source = fetch(args.start, args.end)
    elif args.fixture:
        source = ROOT / "tests" / "fixture.csv"
    else:
        source = DATA / "raw.parquet"
        if not source.exists():
            sys.exit("No data/raw.parquet. Run:  python run.py --fetch")

    con = duckdb.connect()
    load(con, source, is_fixture=args.fixture)

    parts = [
        "# NYC 311 Service Requests — Findings\n",
        f"Generated by `run.py` on {time.strftime('%Y-%m-%d')} "
        f"from `{source.name}`. Every table below is query output, not hand-written.\n",
    ]
    if args.fixture:
        parts.append(
            "> **⚠ SYNTHETIC FIXTURE RUN.** These numbers come from `tests/fixture.csv`, "
            "which exists only to verify that the SQL executes correctly. They describe "
            "nothing about New York City. Do not publish this file.\n"
        )

    for fname, title, limit, note in STEPS:
        print(f"  → {fname}")
        rel = con.sql((SQL / fname).read_text())
        parts += [f"\n## {title}\n", f"_{note}_\n", f"\n{md_table(rel, limit)}",
                  f"\n<details><summary>SQL</summary>\n\n```sql\n"
                  f"{(SQL / fname).read_text().strip()}\n```\n</details>\n"]

    (OUT / "FINDINGS.md").write_text("\n".join(parts))
    print(f"\n✓ output/FINDINGS.md written")
    if args.fixture:
        print("  (fixture run — numbers are synthetic, do not publish)")


if __name__ == "__main__":
    main()
