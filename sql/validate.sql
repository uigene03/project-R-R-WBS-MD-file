DROP TABLE IF EXISTS temp_validation_metrics;

CREATE TEMP TABLE temp_validation_metrics (
    cc_id text NOT NULL,
    scope text NOT NULL,
    check_item text NOT NULL,
    metric_name text NOT NULL,
    metric_value bigint NOT NULL,
    evidence_file text NOT NULL
) ON COMMIT DROP;

WITH target AS (
    SELECT
        COALESCE(NULLIF(current_setting('finauto.source_schema', true), ''), 'raw') AS schema_name,
        COALESCE(NULLIF(current_setting('finauto.source_table', true), ''), 'records') AS table_name
),
required(column_name) AS (
    VALUES
        ('batch_id'),
        ('source_id'),
        ('source_file'),
        ('sheet_name'),
        ('row_number'),
        ('parsing_failed_date'),
        ('payload')
)
INSERT INTO temp_validation_metrics (cc_id, scope, check_item, metric_name, metric_value, evidence_file)
SELECT
    'CC-001',
    'common',
    'common_required_column_exists',
    'exists_flag',
    CASE
        WHEN EXISTS (
            SELECT 1
            FROM information_schema.columns c
            JOIN target t
              ON c.table_schema = t.schema_name
             AND c.table_name = t.table_name
            WHERE c.column_name = r.column_name
        ) THEN 1
        ELSE 0
    END,
    'CC-001-001_common_required_columns.csv'
FROM required r;

WITH source_ids(source_id) AS (
    VALUES
        ('S01_매입전자계산서목록_xls'),
        ('S02_매출전자세금계산서목록_xls'),
        ('S03_거래처등록_xlsx'),
        ('S04_청구명세서조회_xls'),
        ('S05_기업은행_거래내역조회_주거래_xlsx'),
        ('S06_삼성생명_적립금입출금내역_xls'),
        ('S07_우리은행_거래내역조회_xlsx'),
        ('S08_한국투자증권_전체거래내역_xlsx'),
        ('S09_계정별원장_xls')
)
INSERT INTO temp_validation_metrics (cc_id, scope, check_item, metric_name, metric_value, evidence_file)
SELECT
    'CC-002',
    split_part(s.source_id, '_', 1),
    'source_required_identifier_exists',
    'exists_flag',
    CASE
        WHEN EXISTS (
            SELECT 1
            FROM temp_validation_target t
            WHERE t.source_id = s.source_id
              AND t.source_file IS NOT NULL
              AND btrim(t.source_file) <> ''
              AND t.sheet_name IS NOT NULL
              AND btrim(t.sheet_name) <> ''
              AND t.row_number IS NOT NULL
        ) THEN 1
        ELSE 0
    END,
    format('CC-002_%s_identifiers.csv', split_part(s.source_id, '_', 1))
FROM source_ids s;

INSERT INTO temp_validation_metrics (cc_id, scope, check_item, metric_name, metric_value, evidence_file)
SELECT 'CC-003', 'common', 'not_null_batch_id', 'null_cnt', count(*), 'CC-003-001_null_common.csv'
FROM temp_validation_target
WHERE batch_id IS NULL OR btrim(batch_id) = ''
UNION ALL
SELECT 'CC-003', 'common', 'not_null_source_id', 'null_cnt', count(*), 'CC-003-001_null_common.csv'
FROM temp_validation_target
WHERE source_id IS NULL OR btrim(source_id) = ''
UNION ALL
SELECT 'CC-003', 'common', 'not_null_source_file', 'null_cnt', count(*), 'CC-003-001_null_common.csv'
FROM temp_validation_target
WHERE source_file IS NULL OR btrim(source_file) = ''
UNION ALL
SELECT 'CC-003', 'common', 'not_null_sheet_name', 'null_cnt', count(*), 'CC-003-001_null_common.csv'
FROM temp_validation_target
WHERE sheet_name IS NULL OR btrim(sheet_name) = ''
UNION ALL
SELECT 'CC-003', 'common', 'not_null_row_number', 'null_cnt', count(*), 'CC-003-001_null_common.csv'
FROM temp_validation_target
WHERE row_number IS NULL
UNION ALL
SELECT 'CC-003', 'common', 'not_null_parsing_failed_date', 'null_cnt', count(*), 'CC-003-001_null_common.csv'
FROM temp_validation_target
WHERE parsing_failed_date IS NULL
UNION ALL
SELECT 'CC-003', 'common', 'not_null_payload', 'null_cnt', count(*), 'CC-003-001_null_common.csv'
FROM temp_validation_target
WHERE payload IS NULL;

WITH source_ids(source_id) AS (
    VALUES
        ('S01_매입전자계산서목록_xls'),
        ('S02_매출전자세금계산서목록_xls'),
        ('S03_거래처등록_xlsx'),
        ('S04_청구명세서조회_xls'),
        ('S05_기업은행_거래내역조회_주거래_xlsx'),
        ('S06_삼성생명_적립금입출금내역_xls'),
        ('S07_우리은행_거래내역조회_xlsx'),
        ('S08_한국투자증권_전체거래내역_xlsx'),
        ('S09_계정별원장_xls')
),
dup_groups AS (
    SELECT
        d.source_id,
        count(*)::bigint AS dup_groups
    FROM (
        SELECT
            source_id,
            batch_id,
            source_file,
            sheet_name,
            row_number
        FROM temp_validation_target
        GROUP BY source_id, batch_id, source_file, sheet_name, row_number
        HAVING count(*) > 1
    ) d
    GROUP BY d.source_id
)
INSERT INTO temp_validation_metrics (cc_id, scope, check_item, metric_name, metric_value, evidence_file)
SELECT
    'CC-004',
    split_part(s.source_id, '_', 1),
    'source_duplicate_key_groups',
    'dup_groups',
    COALESCE(d.dup_groups, 0),
    format('CC-004_%s_dups.csv', split_part(s.source_id, '_', 1))
FROM source_ids s
LEFT JOIN dup_groups d ON d.source_id = s.source_id;

WITH source_ids(source_id) AS (
    VALUES
        ('S01_매입전자계산서목록_xls'),
        ('S02_매출전자세금계산서목록_xls'),
        ('S03_거래처등록_xlsx'),
        ('S04_청구명세서조회_xls'),
        ('S05_기업은행_거래내역조회_주거래_xlsx'),
        ('S06_삼성생명_적립금입출금내역_xls'),
        ('S07_우리은행_거래내역조회_xlsx'),
        ('S08_한국투자증권_전체거래내역_xlsx'),
        ('S09_계정별원장_xls')
),
date_fail AS (
    SELECT
        t.source_id,
        count(*)::bigint AS fail_cnt
    FROM temp_validation_target t
    WHERE t.parsing_failed_date = TRUE
    GROUP BY t.source_id
)
INSERT INTO temp_validation_metrics (cc_id, scope, check_item, metric_name, metric_value, evidence_file)
SELECT
    'CC-005',
    split_part(s.source_id, '_', 1),
    'source_date_parse_failures',
    'fail_cnt',
    COALESCE(d.fail_cnt, 0),
    format('CC-005_%s_date_parse_fail.csv', split_part(s.source_id, '_', 1))
FROM source_ids s
LEFT JOIN date_fail d ON d.source_id = s.source_id;

WITH source_ids(source_id) AS (
    VALUES
        ('S01_매입전자계산서목록_xls'),
        ('S02_매출전자세금계산서목록_xls'),
        ('S03_거래처등록_xlsx'),
        ('S04_청구명세서조회_xls'),
        ('S05_기업은행_거래내역조회_주거래_xlsx'),
        ('S06_삼성생명_적립금입출금내역_xls'),
        ('S07_우리은행_거래내역조회_xlsx'),
        ('S08_한국투자증권_전체거래내역_xlsx'),
        ('S09_계정별원장_xls')
),
amount_fail AS (
    SELECT
        t.source_id,
        count(*)::bigint AS fail_cnt
    FROM temp_validation_target t
    CROSS JOIN LATERAL jsonb_each_text(COALESCE(t.payload, '{}'::jsonb)) kv(key, value)
    WHERE (kv.key LIKE '%금액%' OR kv.key LIKE '%(원)%' OR kv.key LIKE '%원')
      AND btrim(COALESCE(kv.value, '')) <> ''
      AND lower(btrim(kv.value)) <> 'nan'
      AND regexp_replace(kv.value, '[,원[:space:]]', '', 'g') !~ '^[+-]?[0-9]+([.][0-9]+)?$'
    GROUP BY t.source_id
)
INSERT INTO temp_validation_metrics (cc_id, scope, check_item, metric_name, metric_value, evidence_file)
SELECT
    'CC-006',
    split_part(s.source_id, '_', 1),
    'source_amount_parse_failures',
    'fail_cnt',
    COALESCE(a.fail_cnt, 0),
    format('CC-006_%s_amount_parse_fail.csv', split_part(s.source_id, '_', 1))
FROM source_ids s
LEFT JOIN amount_fail a ON a.source_id = s.source_id;

WITH target AS (
    SELECT
        COALESCE(NULLIF(current_setting('finauto.ssot_schema', true), ''), 'marts') AS schema_name,
        COALESCE(NULLIF(current_setting('finauto.ssot_view', true), ''), 'v_ssot_ledger_normalized') AS view_name
),
required(column_name) AS (
    VALUES
        ('run_id'),
        ('source_schema'),
        ('source_table'),
        ('source_pk'),
        ('party_name_norm'),
        ('memo_norm'),
        ('created_at')
)
INSERT INTO temp_validation_metrics (cc_id, scope, check_item, metric_name, metric_value, evidence_file)
SELECT
    'CC-007',
    'common',
    'ssot_common_column_exists',
    'exists_flag',
    CASE
        WHEN EXISTS (
            SELECT 1
            FROM information_schema.columns c
            JOIN target t
              ON c.table_schema = t.schema_name
             AND c.table_name = t.view_name
            WHERE c.column_name = r.column_name
        ) THEN 1
        ELSE 0
    END,
    'CC-007-001_ssot_common_columns.csv'
FROM required r;
