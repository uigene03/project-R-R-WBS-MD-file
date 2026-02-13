CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.ledger_normalized_stage (
    id bigserial PRIMARY KEY,
    approval_id text NOT NULL,
    run_id text NOT NULL,
    source_schema text NOT NULL,
    source_table text NOT NULL,
    source_pk text NOT NULL,
    party_name_raw text,
    memo_raw text,
    party_name_norm text,
    memo_norm text,
    normalized_values jsonb NOT NULL,
    applied_rules jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, source_schema, source_table, source_pk)
);
