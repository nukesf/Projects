-- 05_agency_comparison.sql — comparing agencies fairly.
-- Skills: RANK() OVER (PARTITION BY ...), CTE chaining, join back to a CTE.
-- The naive version ("which agency is slowest?") is misleading, because agencies
-- handle different work. This ranks WITHIN complaint type, so only agencies doing
-- the same job are compared, then aggregates those ranks.
WITH per_pair AS (
    SELECT
        complaint_type,
        agency,
        COUNT(*)                                     AS n,
        QUANTILE_CONT(days_to_close, 0.50)           AS median_days
    FROM requests
    WHERE days_to_close IS NOT NULL
    GROUP BY complaint_type, agency
    HAVING COUNT(*) >= 25
),
contested AS (   -- only complaint types handled by more than one agency
    SELECT complaint_type
    FROM per_pair
    GROUP BY complaint_type
    HAVING COUNT(DISTINCT agency) > 1
),
ranked AS (
    SELECT
        p.complaint_type,
        p.agency,
        p.n,
        ROUND(p.median_days, 1) AS median_days,
        RANK() OVER (PARTITION BY p.complaint_type ORDER BY p.median_days) AS rank_in_type,
        COUNT(*) OVER (PARTITION BY p.complaint_type)                      AS agencies_in_type
    FROM per_pair p
    JOIN contested c USING (complaint_type)
)
SELECT * FROM ranked
ORDER BY complaint_type, rank_in_type;
