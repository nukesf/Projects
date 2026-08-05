# NYC 311 Service Requests — a SQL analysis of where municipal work concentrates

Every city runs a queue. Someone reports a pothole, a broken heater, a rat, and that
report joins millions of others. New York publishes the whole thing: 311 service
requests, every record, going back years.

I wanted to answer four questions with SQL:

1. **Where does the volume actually concentrate?** Not "what are the top complaints" —
   how few categories would you have to address to cover most of the queue.
2. **How long do people wait,** and how different is the typical wait from the bad one?
3. **Which locations report the same problem over and over?** A repeat complaint means
   the first fix didn't hold, and it's invisible in any count grouped only by category.
4. **Can agencies be compared fairly** when they handle different work?

The interesting part turned out to be question 1, and it wasn't the answer — it was
that the data can't support the obvious version of the question until you decide what
to do with the records that are broken.

## Running it

```bash
pip install -r requirements.txt

python run.py --fetch          # pull real data (2023-01-01 → 2024-12-31 by default)
python run.py                  # run the analysis → output/FINDINGS.md
python tests/verify.py         # 27 correctness assertions against a test fixture
```

A [free Socrata app token](https://data.cityofnewyork.us/profile/edit/developer_settings)
avoids throttling on large pulls:

```bash
export SODA_APP_TOKEN=your_token
```

Findings are written to `output/FINDINGS.md` **directly from query results** — no number
in that file is typed by hand. Change the date range and it regenerates.

## What's here

```
sql/00_clean.sql             cleaning view — all judgment calls live here, in one place
sql/01_data_quality.sql      what fraction of the data is usable, and why
sql/02_concentration.sql     Pareto: running totals via SUM() OVER (ORDER BY ...)
sql/03_resolution_time.sql   median and p90 wait by complaint type
sql/04_repeat_locations.sql  chronic addresses via LAG() OVER (PARTITION BY ...)
sql/05_agency_comparison.sql RANK() within complaint type — like-for-like comparison
sql/06_trend.sql             monthly volume, YoY via LAG(n, 12), rolling average
sql/07_backlog_aging.sql     open requests bucketed by age
tests/verify.py              correctness assertions
tests/fixture.csv            small synthetic sample — for testing only, never reported
run.py                       fetch → clean → query → write findings
```

## The three judgment calls

These are decisions, not facts. Someone else could reasonably choose differently, which
is exactly why they're written down in `sql/00_clean.sql` instead of buried in code.

**Records that close before they open.** A meaningful share of rows have a `closed_date`
earlier than their `created_date`. That's impossible. Deleting them would understate how
much work came in; including them would produce negative durations and drag every median
down. So they're **kept in volume counts and excluded from duration math only**, flagged
with `is_invalid_close`. `01_data_quality.sql` reports exactly how many, so the reader can
judge whether that share is small enough to live with.

**Duplicate keys.** `unique_key` is documented as unique and isn't, in the export. First
occurrence per key wins. Every downstream query reads the deduplicated view, so no count
double-reports.

**`borough = 'Unspecified'`.** Kept as its own category rather than dropped or inferred
from ZIP. It's a real gap in how requests get recorded, and reassigning those rows would
invent precision the source doesn't have. It's visible in the output instead.

## What the data does and doesn't cover

- 311 is **reported** demand, not actual demand. Neighbourhoods differ in how much they
  call, and a low complaint count can mean either a working street or a population that
  has stopped bothering. This dataset cannot tell those apart.
- `closed_date` means an agency marked the request closed. It does not mean the problem
  was fixed.
- Complaint categories aren't stable across the full history — agencies rename and
  reorganise them. Comparing a long span means comparing shifting definitions.
- The most recent weeks are incomplete: requests are still open and records still get
  revised, so the final period will always look artificially light.

## On the SQL

The point of the project was to build something where SQL does the analytical work rather
than pulling rows out for pandas to handle. Used throughout: CTEs, `SUM() OVER (ORDER BY
...)` running totals, ratio-to-total windows, `LAG()` with `PARTITION BY` (and `LAG(n, 12)`
for year-over-year), `RANK()` within partitions, `QUANTILE_CONT` percentiles,
`COUNT(*) FILTER (WHERE ...)` conditional aggregation, and `date_diff` arithmetic.

It runs on [DuckDB](https://duckdb.org/), so there's no server to stand up — the queries
read the file directly, and the same SQL ports to Postgres with minor changes.

**Two bugs the test suite caught,** both of which would have produced plausible-looking
wrong answers rather than errors:

1. `04_repeat_locations.sql` partitioned its window by `(address, complaint_type)` but
   grouped the outer query by `(address, borough, complaint_type)`. Adding `borough` split
   groups the window had treated as one, undercounting repeats. The assertion
   `repeat_events == total_complaints - 1` failed and exposed it.
2. `05_agency_comparison.sql` returned zero rows against the original fixture, because the
   fixture gave every complaint type exactly one agency and the query filters to types
   handled by more than one. The SQL was right; the test data was wrong. Worth noting
   because "the query ran and returned nothing" is the failure mode that gets shipped.

That's the reason `tests/verify.py` asserts on properties rather than just executing
queries. A query that runs is not a query that's correct.

## Data source

[NYC 311 Service Requests](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2010-to-Present/erm2-nwe9),
NYC Open Data, dataset `erm2-nwe9`. Public domain.

---

*Nick Sanchez · [nukesf.github.io](https://nukesf.github.io) · [LinkedIn](https://linkedin.com/in/nick-sanchez-983669347)*
