CREATE SCHEMA IF NOT EXISTS marts;

CREATE OR REPLACE VIEW marts.v_report_ledger_normalize_summary AS
SELECT
    run_id,
    count(*) AS row_count,
    min(created_at) AS first_seen_at,
    max(created_at) AS last_seen_at
FROM raw.ledger_normalized_stage
GROUP BY run_id;
