CREATE SCHEMA IF NOT EXISTS marts;

CREATE TABLE IF NOT EXISTS marts.classification_result (
    id bigserial PRIMARY KEY,
    run_id text NOT NULL,
    source_pk text NOT NULL,
    class_label text,
    created_at timestamptz NOT NULL DEFAULT now()
);
