WITH params AS (
    SELECT NULLIF(current_setting('finance_auto.batch_id', true), '') AS batch_id
),
daily AS (
    SELECT
        d.batch_id,
        d.period_date,
        (d.snapshot ->> 'net_total')::numeric AS net_total
    FROM rpt.daily_report d
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR d.batch_id = p.batch_id
),
month_daily AS (
    SELECT batch_id, date_trunc('month', period_date)::date AS period_start, sum(net_total) AS sum_net
    FROM daily
    GROUP BY batch_id, date_trunc('month', period_date)::date
),
month_rpt AS (
    SELECT
        m.batch_id,
        m.period_start,
        (m.snapshot ->> 'net_total')::numeric AS net_total
    FROM rpt.monthly_report m
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR m.batch_id = p.batch_id
),
month_check AS (
    SELECT
        COALESCE(bool_and(COALESCE(d.sum_net, 0) = COALESCE(r.net_total, 0)), true) AS pass
    FROM month_daily d
    FULL OUTER JOIN month_rpt r
      ON r.batch_id = d.batch_id
     AND r.period_start = d.period_start
),
quarter_daily AS (
    SELECT batch_id, date_trunc('quarter', period_date)::date AS period_start, sum(net_total) AS sum_net
    FROM daily
    GROUP BY batch_id, date_trunc('quarter', period_date)::date
),
quarter_rpt AS (
    SELECT
        q.batch_id,
        q.period_start,
        (q.snapshot ->> 'net_total')::numeric AS net_total
    FROM rpt.quarterly_report q
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR q.batch_id = p.batch_id
),
quarter_check AS (
    SELECT
        COALESCE(bool_and(COALESCE(d.sum_net, 0) = COALESCE(r.net_total, 0)), true) AS pass
    FROM quarter_daily d
    FULL OUTER JOIN quarter_rpt r
      ON r.batch_id = d.batch_id
     AND r.period_start = d.period_start
),
year_daily AS (
    SELECT batch_id, date_trunc('year', period_date)::date AS period_start, sum(net_total) AS sum_net
    FROM daily
    GROUP BY batch_id, date_trunc('year', period_date)::date
),
year_rpt AS (
    SELECT
        y.batch_id,
        y.period_start,
        (y.snapshot ->> 'net_total')::numeric AS net_total
    FROM rpt.yearly_report y
    CROSS JOIN params p
    WHERE p.batch_id IS NULL OR y.batch_id = p.batch_id
),
year_check AS (
    SELECT
        COALESCE(bool_and(COALESCE(d.sum_net, 0) = COALESCE(r.net_total, 0)), true) AS pass
    FROM year_daily d
    FULL OUTER JOIN year_rpt r
      ON r.batch_id = d.batch_id
     AND r.period_start = d.period_start
)
SELECT
    '04_report_recon' AS check_id,
    (SELECT pass FROM month_check)
    AND (SELECT pass FROM quarter_check)
    AND (SELECT pass FROM year_check) AS pass,
    (SELECT pass FROM month_check) AS month_pass,
    (SELECT pass FROM quarter_check) AS quarter_pass,
    (SELECT pass FROM year_check) AS year_pass;
