WITH params AS (
    SELECT NULLIF(current_setting('finance_auto.batch_id', true), '') AS batch_id
),
base AS (
    SELECT r.id AS raw_record_id
    FROM raw.raw_record r
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR r.batch_id = p.batch_id
),
mapped AS (
    SELECT DISTINCT jl.raw_record_id
    FROM ssot.journal_line jl
    JOIN ssot.journal j ON j.id = jl.journal_id
    CROSS JOIN params p
    WHERE jl.line_no = 1
      AND (p.batch_id IS NULL OR j.batch_id = p.batch_id)
      AND jl.mapping_rule_id IS NOT NULL
),
stats AS (
    SELECT
        count(*)::bigint AS total_rows,
        count(m.raw_record_id)::bigint AS mapped_rows
    FROM base b
    LEFT JOIN mapped m ON m.raw_record_id = b.raw_record_id
)
SELECT
    '02_mapping_coverage' AS check_id,
    CASE
        WHEN total_rows = 0 THEN true
        ELSE (mapped_rows::numeric / total_rows::numeric) >= 0.95
    END AS pass,
    total_rows,
    mapped_rows,
    CASE
        WHEN total_rows = 0 THEN 1.0::numeric
        ELSE round(mapped_rows::numeric / total_rows::numeric, 6)
    END AS coverage_ratio
FROM stats;
