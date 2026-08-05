#!/usr/bin/env python3
"""
Correctness checks for the analysis SQL.

Run:  python tests/verify.py

These assert on properties that must hold regardless of the input data, so they
catch logic errors a "does it run without erroring" check would miss. Two real
bugs were found this way: a GROUP BY that split a window partition, and an
agency-comparison query that silently returned zero rows.
"""

import pathlib
import sys

import duckdb

ROOT = pathlib.Path(__file__).parent.parent
SQL = ROOT / "sql"
FIXTURE = ROOT / "tests" / "fixture.csv"

failures = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name}  {detail}")
        failures.append(name)


def main() -> None:
    con = duckdb.connect()
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_311 AS SELECT
            TRY_CAST(unique_key AS BIGINT)      AS unique_key,
            TRY_CAST(created_date AS TIMESTAMP) AS created_date,
            TRY_CAST(closed_date AS TIMESTAMP)  AS closed_date,
            agency, complaint_type, descriptor, status, borough,
            incident_zip, incident_address, open_data_channel_type
        FROM read_csv_auto('{FIXTURE}', header=true, all_varchar=true)
        WHERE TRY_CAST(created_date AS TIMESTAMP) IS NOT NULL
    """)
    con.execute((SQL / "00_clean.sql").read_text())
    q = lambda f: con.sql((SQL / f).read_text()).df()

    print("\n00_clean.sql — cleaning view")
    raw, dedup = con.execute(
        "SELECT (SELECT COUNT(*) FROM raw_311), (SELECT COUNT(*) FROM requests)"
    ).fetchone()
    check("deduplicates unique_key", dedup < raw, f"raw={raw} kept={dedup}")
    check("unique_key is unique after dedup",
          con.execute("SELECT COUNT(*) FROM (SELECT unique_key FROM requests "
                      "GROUP BY unique_key HAVING COUNT(*) > 1)").fetchone()[0] == 0)
    inv, leaked, mn = con.execute("""
        SELECT COUNT(*) FILTER (WHERE is_invalid_close),
               COUNT(*) FILTER (WHERE is_invalid_close AND days_to_close IS NOT NULL),
               MIN(days_to_close) FROM requests""").fetchone()
    check("impossible closes are retained in volume", inv > 0, f"found {inv}")
    check("impossible closes excluded from duration math", leaked == 0)
    check("no negative durations survive", mn is None or mn >= 0, f"min={mn}")
    check("borough never null", con.execute(
        "SELECT COUNT(*) FROM requests WHERE borough IS NULL").fetchone()[0] == 0)

    print("\n02_concentration.sql — Pareto window")
    d = q("02_concentration.sql")
    check("cumulative share reaches 100%", abs(d.cumulative_pct.iloc[-1] - 100.0) < 0.05,
          f"got {d.cumulative_pct.iloc[-1]}")
    check("cumulative share is monotonic", d.cumulative_pct.is_monotonic_increasing)
    check("rank starts at 1 and is unique", d["rank"].min() == 1 and d["rank"].is_unique)
    check("pct_of_total sums to 100%", abs(d.pct_of_total.sum() - 100.0) < 0.5)

    print("\n03_resolution_time.sql — percentiles")
    r = q("03_resolution_time.sql")
    check("returns rows", len(r) > 0)
    check("median never exceeds p90", (r.median_days <= r.p90_days).all(),
          f"{(r.median_days > r.p90_days).sum()} violations")
    check("volume floor respected", (r.closed_n >= 30).all())
    check("percentiles differ across types", r.median_days.nunique() > 1)

    print("\n04_repeat_locations.sql — LAG partitioning")
    g = q("04_repeat_locations.sql")
    check("returns rows", len(g) > 0)
    check("repeat_events == total_complaints - 1",
          (g.repeat_events == g.total_complaints - 1).all(),
          f"{(g.repeat_events != g.total_complaints - 1).sum()} violations "
          "— outer GROUP BY likely split a window partition")
    check("threshold respected", (g.total_complaints >= 3).all())
    check("first_seen before last_seen", (g.first_seen <= g.last_seen).all())

    print("\n05_agency_comparison.sql — RANK within partition")
    a = q("05_agency_comparison.sql")
    check("returns rows (needs multi-agency complaint types)", len(a) > 0)
    if len(a):
        check("every complaint type has >1 agency",
              (a.groupby("complaint_type").agency.nunique() > 1).all())
        check("rank starts at 1 in every partition",
              (a.groupby("complaint_type").rank_in_type.min() == 1).all())
        check("rank ordering matches median_days",
              all(grp.sort_values("rank_in_type").median_days.is_monotonic_increasing
                  for _, grp in a.groupby("complaint_type")))

    print("\n06_trend.sql — LAG(12) year-over-year")
    t = q("06_trend.sql")
    check("months are ordered", t.created_month.is_monotonic_increasing)
    check("first 12 months have no YoY", t.yoy_pct_change.head(12).isna().all())
    if len(t) > 12:
        check("later months do have YoY", t.yoy_pct_change.iloc[12:].notna().any())
    check("rolling average populated", t.rolling_3mo_avg.notna().all())

    print("\n07_backlog_aging.sql — bucketing")
    b = q("07_backlog_aging.sql")
    if len(b):
        buckets = b[["age_0_30", "age_31_90", "age_91_365", "age_over_365"]].sum(axis=1)
        check("age buckets sum to open_n", (buckets == b.open_n).all())
        check("backlog share never exceeds 100%", b.pct_of_open_backlog.sum() <= 100.5)
    else:
        check("returns rows", False, "no open requests met the volume floor")

    print()
    if failures:
        print(f"{len(failures)} FAILED: {', '.join(failures)}")
        sys.exit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()
