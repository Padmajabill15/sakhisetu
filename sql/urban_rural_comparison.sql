-- Reports the distribution of the verified hemoglobin measure by stored residence code.
-- Interpretation requires a reviewed v025 code map and v453 measurement/storage confirmation.
SELECT
    CAST(v025 AS VARCHAR) AS residence_code,
    COUNT(*) AS respondent_records,
    COUNT(v453) AS non_null_hemoglobin_records,
    AVG(v453) AS mean_stored_v453,
    MEDIAN(v453) AS median_stored_v453
FROM woman_records
GROUP BY v025
ORDER BY residence_code;
