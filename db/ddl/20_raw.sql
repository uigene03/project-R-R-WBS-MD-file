CREATE TABLE IF NOT EXISTS raw.raw_record (
    id bigserial PRIMARY KEY,
    batch_id text NOT NULL,
    source_id text NOT NULL,
    source_object_id bigint NOT NULL REFERENCES src.source_object(id) ON DELETE CASCADE,
    source_file text NOT NULL,
    sheet_name text NOT NULL,
    row_number integer NOT NULL,
    tx_date date,
    parsing_failed_date boolean NOT NULL DEFAULT false,
    amount numeric(18, 2),
    parsing_failed_amount boolean NOT NULL DEFAULT false,
    counterparty text,
    account_hint text,
    memo text,
    raw_extra jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, source_id, source_file, sheet_name, row_number)
);

CREATE INDEX IF NOT EXISTS idx_raw_record_batch_source
    ON raw.raw_record (batch_id, source_id);

CREATE INDEX IF NOT EXISTS idx_raw_record_tx_date
    ON raw.raw_record (tx_date);
