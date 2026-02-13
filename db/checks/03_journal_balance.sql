WITH params AS (
    SELECT NULLIF(current_setting('finance_auto.batch_id', true), '') AS batch_id
),
journal_sum AS (
    SELECT
        j.id AS journal_id,
        COALESCE(sum(jl.dr_amount), 0)::numeric(18, 2) AS dr_sum,
        COALESCE(sum(jl.cr_amount), 0)::numeric(18, 2) AS cr_sum
    FROM ssot.journal j
    LEFT JOIN ssot.journal_line jl ON jl.journal_id = j.id
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR j.batch_id = p.batch_id
    GROUP BY j.id
)
SELECT
    '03_journal_balance' AS check_id,
    COALESCE(bool_and(dr_sum = cr_sum), true) AS pass,
    count(*)::bigint AS journal_count,
    COALESCE(sum(CASE WHEN dr_sum <> cr_sum THEN 1 ELSE 0 END), 0)::bigint AS unbalanced_count
FROM journal_sum;
