CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.records (
    id bigserial PRIMARY KEY,
    batch_id text NOT NULL,
    source_id text NOT NULL,
    source_file text NOT NULL,
    sheet_name text NOT NULL,
    row_number integer NOT NULL,
    parsing_failed_date boolean NOT NULL,
    payload jsonb NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now()
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE n.nspname = 'raw'
          AND t.relname = 'records'
          AND c.conname = 'records_batch_source_file_sheet_row_key'
    ) THEN
        ALTER TABLE raw.records
            ADD CONSTRAINT records_batch_source_file_sheet_row_key
            UNIQUE (batch_id, source_id, source_file, sheet_name, row_number);
    END IF;
END
$$;

