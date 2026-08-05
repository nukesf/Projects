-- 06_trend.sql — monthly volume with year-over-year change.
-- Skills: date_trunc, LAG() with a 12-period offset for YoY, NULLIF to avoid divide-by-zero.
WITH monthly AS (
    SELECT created_month, COUNT(*) AS n
    FROM requests
    GROUP BY created_month
)
SELECT
    created_month,
    n,
    LAG(n, 12) OVER (ORDER BY created_month)                     AS n_same_month_prior_year,
    ROUND(100.0 * (n - LAG(n, 12) OVER (ORDER BY created_month))
          / NULLIF(LAG(n, 12) OVER (ORDER BY created_month), 0), 1) AS yoy_pct_change,
    ROUND(AVG(n) OVER (ORDER BY created_month
                       ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 0) AS rolling_3mo_avg
FROM monthly
ORDER BY created_month;
