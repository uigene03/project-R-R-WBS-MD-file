CREATE TABLE IF NOT EXISTS rpt.daily_report (
    batch_id text NOT NULL,
    period_date date NOT NULL,
    snapshot jsonb NOT NULL,
    definition_version text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, period_date)
);

CREATE TABLE IF NOT EXISTS rpt.weekly_report (
    batch_id text NOT NULL,
    period_start date NOT NULL,
    snapshot jsonb NOT NULL,
    definition_version text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, period_start)
);

CREATE TABLE IF NOT EXISTS rpt.monthly_report (
    batch_id text NOT NULL,
    period_start date NOT NULL,
    snapshot jsonb NOT NULL,
    definition_version text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, period_start)
);

CREATE TABLE IF NOT EXISTS rpt.quarterly_report (
    batch_id text NOT NULL,
    period_start date NOT NULL,
    snapshot jsonb NOT NULL,
    definition_version text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, period_start)
);

CREATE TABLE IF NOT EXISTS rpt.yearly_report (
    batch_id text NOT NULL,
    period_start date NOT NULL,
    snapshot jsonb NOT NULL,
    definition_version text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, period_start)
);
