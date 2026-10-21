-- Counts pairs of verified positive indicators per respondent key.
-- No indicator values or final composite high-risk label are constructed here.
SELECT
    left_indicator.indicator_name AS indicator_one,
    right_indicator.indicator_name AS indicator_two,
    COUNT(*) AS respondents_with_both
FROM risk_indicator_observations AS left_indicator
JOIN risk_indicator_observations AS right_indicator
  ON CAST(left_indicator.v001 AS VARCHAR) = CAST(right_indicator.v001 AS VARCHAR)
 AND CAST(left_indicator.v002 AS VARCHAR) = CAST(right_indicator.v002 AS VARCHAR)
 AND CAST(left_indicator.v003 AS VARCHAR) = CAST(right_indicator.v003 AS VARCHAR)
 AND left_indicator.indicator_name < right_indicator.indicator_name
WHERE left_indicator.indicator_value = TRUE
  AND right_indicator.indicator_value = TRUE
  AND left_indicator.data_origin IN ('verified_cleaned_individual', 'synthetic_test_fixture')
  AND right_indicator.data_origin IN ('verified_cleaned_individual', 'synthetic_test_fixture')
GROUP BY indicator_one, indicator_two
ORDER BY respondents_with_both DESC, indicator_one, indicator_two;
