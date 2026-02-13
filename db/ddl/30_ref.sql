CREATE TABLE IF NOT EXISTS ref.counterparty (
    id bigserial PRIMARY KEY,
    counterparty_name text NOT NULL UNIQUE,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ref.account (
    account_code text PRIMARY KEY,
    account_name text NOT NULL,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ref.mapping_rule (
    id bigserial PRIMARY KEY,
    rule_name text NOT NULL UNIQUE,
    priority integer NOT NULL,
    when_field text NOT NULL,
    operator text NOT NULL,
    match_value text NOT NULL,
    account_code text NOT NULL REFERENCES ref.account(account_code),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ref.calendar (
    dt date PRIMARY KEY,
    year_no integer NOT NULL,
    quarter_no integer NOT NULL,
    month_no integer NOT NULL,
    week_no integer NOT NULL,
    weekday_no integer NOT NULL,
    is_month_end boolean NOT NULL,
    is_quarter_end boolean NOT NULL,
    is_year_end boolean NOT NULL
);

CREATE TABLE IF NOT EXISTS ref.definition_version (
    version_id text PRIMARY KEY,
    description text,
    created_at timestamptz NOT NULL DEFAULT now()
);
