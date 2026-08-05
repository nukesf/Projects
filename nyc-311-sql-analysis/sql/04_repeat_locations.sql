-- 04_repeat_locations.sql — chronic addresses: same address, same complaint type, again.
-- Skills: LAG() with PARTITION BY + ORDER BY, date_diff on the lagged value, nested CTEs.
-- A one-off complaint is noise. The same complaint at the same address five times is a
-- condition nobody fixed, and it is invisible in any count grouped only by type.
--
-- NOTE on grouping: the window partitions by (address, complaint_type). The outer
-- aggregate must group by exactly those two keys — adding borough would split a group
-- the window treated as one, silently undercounting repeats. Borough is carried through
-- with ANY_VALUE instead. (Caught by the assertion in tests/verify.py.)
WITH seq AS (
    SELECT
        incident_address,
        borough,
        complaint_type,
        created_date,
        LAG(created_date) OVER (
            PARTITION BY incident_address, complaint_type
            ORDER BY created_date
        ) AS prev_created
    FROM requests
    WHERE incident_address IS NOT NULL
),
gaps AS (
    SELECT
        incident_address,
        borough,
        complaint_type,
        created_date,
        date_diff('day', prev_created, created_date) AS days_since_prev
    FROM seq
)
SELECT
    incident_address,
    complaint_type,
    ANY_VALUE(borough)                                  AS borough,
    COUNT(*)                                            AS total_complaints,
    COUNT(*) FILTER (WHERE days_since_prev IS NOT NULL) AS repeat_events,
    ROUND(AVG(days_since_prev), 1)                      AS avg_days_between,
    MIN(created_date)                                   AS first_seen,
    MAX(created_date)                                   AS last_seen
FROM gaps
GROUP BY incident_address, complaint_type
HAVING COUNT(*) >= 3
ORDER BY total_complaints DESC, avg_days_between
LIMIT 40;
