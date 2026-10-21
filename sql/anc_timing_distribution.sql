-- Distribution of the stored m13 timing values for the verified MIDX reference population.
-- This query preserves values as stored and does not reinterpret special codes.
SELECT
    CAST(m13 AS VARCHAR) AS stored_months_from_pregnancy_start,
    COUNT(*) AS record_count
FROM woman_records
WHERE m13 IS NOT NULL
GROUP BY m13
ORDER BY m13;
