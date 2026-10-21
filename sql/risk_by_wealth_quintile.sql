-- Risk rates by reviewed NFHS-5 wealth quintile.
-- `high_risk` is a future approved outcome column; this query remains gated until it exists.
SELECT
    CAST(v190 AS VARCHAR) AS wealth_code,
    COUNT(*) AS respondent_records,
    SUM(CASE WHEN high_risk THEN 1 ELSE 0 END) AS high_risk_records,
    AVG(CASE WHEN high_risk THEN 1.0 ELSE 0.0 END) AS high_risk_rate
FROM woman_records
WHERE high_risk IS NOT NULL
GROUP BY v190
ORDER BY v190;
