-- Requires verified district geography, an approved risk outcome, and reviewed risk-rate aggregates.
-- This query does not join district codes to individual records or infer geography.
SELECT
    geography_level,
    geography_name,
    geography_code,
    geography_code_system,
    indicator_value AS risk_rate,
    denominator,
    source_document,
    source_sha256,
    source_url,
    source_page,
    source_table
FROM district_aggregates
WHERE extraction_status = 'verified'
  AND data_origin IN ('verified_public_aggregate', 'synthetic_test_fixture')
  AND indicator_name = 'verified_high_risk_rate'
ORDER BY geography_level, geography_name;
