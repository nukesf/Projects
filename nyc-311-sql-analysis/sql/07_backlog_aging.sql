-- 07_backlog_aging.sql — what is still open, and how old is it.
-- Skills: CASE bucketing, conditional aggregation, ratio-to-total window.
-- Aging buckets are the standard operational view: a 400-day-old open ticket
-- is a different problem from a 4-day-old one, and a single "open count" hides both.
WITH open_reqs AS (
    SELECT
        complaint_type,
        agency,
        date_diff('day', created_date, (SELECT MAX(created_date) FROM requests)) AS age_days
    FROM requests
    WHERE is_unclosed AND status <> 'Closed'
)
SELECT
    complaint_type,
    agency,
    COUNT(*)                                                       AS open_n,
    COUNT(*) FILTER (WHERE age_days <= 30)                         AS age_0_30,
    COUNT(*) FILTER (WHERE age_days BETWEEN 31 AND 90)             AS age_31_90,
    COUNT(*) FILTER (WHERE age_days BETWEEN 91 AND 365)            AS age_91_365,
    COUNT(*) FILTER (WHERE age_days > 365)                         AS age_over_365,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)             AS pct_of_open_backlog,
    ROUND(QUANTILE_CONT(age_days, 0.50), 0)                        AS median_age_days
FROM open_reqs
GROUP BY complaint_type, agency
HAVING COUNT(*) >= 20
ORDER BY open_n DESC
LIMIT 30;
