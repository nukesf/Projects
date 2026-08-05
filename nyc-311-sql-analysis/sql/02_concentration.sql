-- 02_concentration.sql — Pareto: how few complaint types carry most of the volume.
-- Skills: CTE, SUM() OVER (ORDER BY ...) running total, ratio-to-total window,
--         ROW_NUMBER for rank. This is the query the whole project exists to run.
WITH by_type AS (
    SELECT complaint_type, COUNT(*) AS n
    FROM requests
    GROUP BY complaint_type
),
ranked AS (
    SELECT
        complaint_type,
        n,
        ROW_NUMBER() OVER (ORDER BY n DESC)                              AS rank,
        ROUND(100.0 * n / SUM(n) OVER (), 2)                             AS pct_of_total,
        ROUND(100.0 * SUM(n) OVER (ORDER BY n DESC
                                   ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
              / SUM(n) OVER (), 2)                                       AS cumulative_pct
    FROM by_type
)
SELECT * FROM ranked ORDER BY rank;
