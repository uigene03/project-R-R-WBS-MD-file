WITH params AS (
    SELECT NULLIF(current_setting('finance_auto.batch_id', true), '') AS batch_id
),
src_counts AS (
    SELECT source_id, count(*)::bigint AS src_rows
    FROM src.source_object s
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR s.batch_id = p.batch_id
    GROUP BY source_id
),
raw_counts AS (
    SELECT source_id, count(*)::bigint AS raw_rows
    FROM raw.raw_record r
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR r.batch_id = p.batch_id
    GROUP BY source_id
),
joined AS (
    SELECT
        COALESCE(s.source_id, r.source_id) AS source_id,
        COALESCE(s.src_rows, 0) AS src_rows,
        COALESCE(r.raw_rows, 0) AS raw_rows
    FROM src_counts s
    FULL OUTER JOIN raw_counts r ON r.source_id = s.source_id
)
SELECT
    '01_rowcount' AS check_id,
    COALESCE(bool_and(src_rows = raw_rows), true) AS pass,
    COALESCE(sum(src_rows), 0) AS src_total_rows,
    COALESCE(sum(raw_rows), 0) AS raw_total_rows,
    COALESCE(sum(abs(src_rows - raw_rows)), 0) AS diff_total_rows
FROM joined;
