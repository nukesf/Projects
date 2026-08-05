-- 01_data_quality.sql — run this FIRST and read it before trusting anything else.
-- Conditional aggregation with COUNT(*) FILTER; no findings are reported without it.
SELECT
    COUNT(*)                                                        AS rows_kept,
    COUNT(*) FILTER (WHERE is_unclosed)                             AS unclosed,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_unclosed) / COUNT(*), 1) AS pct_unclosed,
    COUNT(*) FILTER (WHERE is_invalid_close)                        AS closed_before_created,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_invalid_close) / COUNT(*), 2) AS pct_invalid_close,
    COUNT(*) FILTER (WHERE days_to_close IS NOT NULL)               AS usable_for_duration,
    COUNT(*) FILTER (WHERE borough = 'Unspecified')                 AS borough_unspecified,
    ROUND(100.0 * COUNT(*) FILTER (WHERE borough = 'Unspecified') / COUNT(*), 1) AS pct_borough_unspecified,
    COUNT(*) FILTER (WHERE incident_address IS NULL)                AS null_address,
    COUNT(DISTINCT complaint_type)                                  AS distinct_complaint_types,
    COUNT(DISTINCT agency)                                          AS distinct_agencies,
    MIN(created_date)                                               AS earliest,
    MAX(created_date)                                               AS latest
FROM requests;
