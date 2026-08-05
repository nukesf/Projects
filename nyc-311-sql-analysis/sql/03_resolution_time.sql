-- 03_resolution_time.sql — how long people actually wait, by complaint type.
-- Skills: QUANTILE_CONT percentiles, conditional aggregation, HAVING on a volume floor.
-- Median AND p90 deliberately: the mean is useless on a right-skewed duration curve,
-- and the p90 is where the complaints come from.
SELECT
    complaint_type,
    COUNT(*)                                                     AS closed_n,
    ROUND(QUANTILE_CONT(days_to_close, 0.50), 1)                 AS median_days,
    ROUND(QUANTILE_CONT(days_to_close, 0.90), 1)                 AS p90_days,
    ROUND(AVG(days_to_close), 1)                                 AS mean_days,
    ROUND(QUANTILE_CONT(days_to_close, 0.90)
          - QUANTILE_CONT(days_to_close, 0.50), 1)               AS p90_minus_median,
    ROUND(100.0 * COUNT(*) FILTER (WHERE days_to_close <= 1) / COUNT(*), 1) AS pct_within_1_day
FROM requests
WHERE days_to_close IS NOT NULL
GROUP BY complaint_type
HAVING COUNT(*) >= 30
ORDER BY closed_n DESC;
