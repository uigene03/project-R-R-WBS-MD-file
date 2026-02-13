CREATE SCHEMA IF NOT EXISTS marts;

CREATE OR REPLACE VIEW marts.v_ssot_ledger_normalized AS
SELECT
    run_id,
    source_schema,
    source_table,
    source_pk,
    party_name_norm,
    memo_norm,
    created_at
FROM raw.ledger_normalized_stage;
