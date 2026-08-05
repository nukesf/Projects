-- 00_clean.sql
-- Builds the analysis view. Every downstream query reads `requests`, never the raw file,
-- so the cleaning rules live in exactly one place and are auditable.
--
-- JUDGMENT CALLS, stated explicitly:
--   1. Duplicate unique_key rows exist in the export. Keep the first occurrence per key.
--   2. Records whose closed_date precedes created_date are impossible. They are NOT
--      deleted -- they are flagged (`is_invalid_close`) and excluded from duration math
--      only. Deleting them would understate volume; including them would corrupt medians.
--   3. borough = 'Unspecified' is kept as its own category rather than dropped or
--      reassigned. It is a real reporting gap, and hiding it would misstate coverage.

CREATE OR REPLACE VIEW requests AS
WITH deduped AS (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY unique_key ORDER BY created_date) AS rn
    FROM raw_311
)
SELECT
    unique_key,
    created_date,
    closed_date,
    agency,
    complaint_type,
    descriptor,
    status,
    COALESCE(NULLIF(TRIM(borough), ''), 'Unspecified')          AS borough,
    NULLIF(TRIM(incident_zip), '')                              AS incident_zip,
    NULLIF(TRIM(incident_address), '')                          AS incident_address,
    COALESCE(NULLIF(TRIM(open_data_channel_type), ''), 'UNKNOWN') AS channel,

    -- data-quality flags, computed once
    (closed_date IS NOT NULL AND closed_date < created_date)     AS is_invalid_close,
    (closed_date IS NULL)                                       AS is_unclosed,

    -- duration is NULL unless the close is both present and plausible
    CASE WHEN closed_date IS NOT NULL AND closed_date >= created_date
         THEN date_diff('hour', created_date, closed_date) / 24.0
    END                                                          AS days_to_close,

    date_trunc('month', created_date)                            AS created_month,
    EXTRACT(year FROM created_date)                              AS created_year
FROM deduped
WHERE rn = 1;
