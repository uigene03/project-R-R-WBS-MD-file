CREATE TABLE IF NOT EXISTS src.ingestion_batch (
    batch_id text PRIMARY KEY,
    source_id text NOT NULL,
    status text NOT NULL,
    file_count integer NOT NULL DEFAULT 0,
    row_count integer NOT NULL DEFAULT 0,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    details jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS src.source_object (
    id bigserial PRIMARY KEY,
    batch_id text NOT NULL REFERENCES src.ingestion_batch(batch_id) ON DELETE CASCADE,
    source_id text NOT NULL,
    source_file text NOT NULL,
    sheet_name text NOT NULL,
    row_number integer NOT NULL,
    row_hash text NOT NULL,
    raw_record jsonb NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, source_id, source_file, sheet_name, row_number)
);

CREATE INDEX IF NOT EXISTS idx_source_object_batch_source
    ON src.source_object (batch_id, source_id);
