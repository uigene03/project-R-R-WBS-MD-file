CREATE TABLE IF NOT EXISTS ssot.journal (
    id bigserial PRIMARY KEY,
    batch_id text NOT NULL,
    source_id text NOT NULL,
    source_object_id bigint NOT NULL REFERENCES src.source_object(id) ON DELETE CASCADE,
    tx_date date,
    memo text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, source_id, source_object_id)
);

CREATE INDEX IF NOT EXISTS idx_ssot_journal_batch_source
    ON ssot.journal (batch_id, source_id);

CREATE TABLE IF NOT EXISTS ssot.journal_line (
    id bigserial PRIMARY KEY,
    journal_id bigint NOT NULL REFERENCES ssot.journal(id) ON DELETE CASCADE,
    line_no smallint NOT NULL,
    account_code text NOT NULL REFERENCES ref.account(account_code),
    dr_amount numeric(18, 2) NOT NULL DEFAULT 0,
    cr_amount numeric(18, 2) NOT NULL DEFAULT 0,
    counterparty_id bigint REFERENCES ref.counterparty(id),
    raw_record_id bigint REFERENCES raw.raw_record(id) ON DELETE SET NULL,
    mapping_rule_id bigint REFERENCES ref.mapping_rule(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (journal_id, line_no)
);

CREATE INDEX IF NOT EXISTS idx_ssot_journal_line_journal
    ON ssot.journal_line (journal_id);
