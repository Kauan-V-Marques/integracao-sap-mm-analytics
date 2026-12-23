-- =============================================================================
-- 04_kpis.sql - KPI views on top of the star schema
-- Parameters come from DuckDB variables set by etl.py (see config.py).
-- =============================================================================

-- Supplier OTIF: only lines whose scheduled date (EKET-EINDT) is on/before the analysis date.
--   on time  = first goods receipt on/before the scheduled date (+ grace days)
--   in full  = net received qty (101 - 122) >= tolerance x ordered qty
--   OTIF     = qty received by the scheduled date >= tolerance x ordered qty, and still
--              in full afterwards (a later return to vendor breaks OTIF)
CREATE OR REPLACE VIEW kpi_supplier_otif AS
SELECT
    s.supplier_key,
    s.supplier_name,
    s.country,
    count(*)                                         AS lines_due,
    count(*) FILTER (WHERE f.on_time)                AS lines_on_time,
    count(*) FILTER (WHERE f.in_full)                AS lines_in_full,
    count(*) FILTER (WHERE f.otif)                   AS lines_otif,
    round(avg(CAST(f.on_time AS INTEGER)), 4)        AS on_time_rate,
    round(avg(CAST(f.in_full AS INTEGER)), 4)        AS in_full_rate,
    round(avg(CAST(f.otif AS INTEGER)), 4)           AS otif_rate,
    round(avg(f.delay_days) FILTER (WHERE f.delay_days > 0), 1) AS avg_days_late_when_late,
    round(sum(f.net_value), 2)                       AS ordered_value
FROM fact_purchase_item AS f
JOIN dim_supplier AS s USING (supplier_key)
WHERE f.is_due
GROUP BY ALL
ORDER BY otif_rate, lines_due DESC;

CREATE OR REPLACE VIEW kpi_otif_monthly AS
SELECT
    d.year_month,
    count(*)                                      AS lines_due,
    round(avg(CAST(f.otif AS INTEGER)), 4)        AS otif_rate,
    round(avg(CAST(f.on_time AS INTEGER)), 4)     AS on_time_rate,
    round(avg(CAST(f.in_full AS INTEGER)), 4)     AS in_full_rate
FROM fact_purchase_item AS f
JOIN dim_date AS d ON d.date_key = f.due_date_key
WHERE f.is_due
GROUP BY ALL
ORDER BY d.year_month;

-- Purchase lead time: order date (EKKO-BEDAT) -> first goods receipt (101).
CREATE OR REPLACE VIEW kpi_supplier_lead_time AS
SELECT
    s.supplier_key,
    s.supplier_name,
    s.country,
    count(*)                                               AS received_lines,
    round(avg(f.planned_lead_days), 1)                     AS planned_lead_days,
    round(avg(f.lead_time_days), 1)                        AS avg_lead_days,
    quantile_cont(f.lead_time_days, 0.5)                   AS p50_lead_days,
    quantile_cont(f.lead_time_days, 0.9)                   AS p90_lead_days,
    round(avg(f.lead_time_days - f.planned_lead_days), 1)  AS avg_deviation_days,
    round(stddev_samp(f.lead_time_days), 1)                AS std_lead_days
FROM fact_purchase_item AS f
JOIN dim_supplier AS s USING (supplier_key)
WHERE f.first_gr_date IS NOT NULL
GROUP BY ALL
ORDER BY avg_deviation_days DESC;

-- Inventory turnover and coverage per material / plant.
--   turnover      = 12-month consumption value / average month-end stock value
--   coverage_days = current stock qty / average daily consumption of the last 90 days
CREATE OR REPLACE VIEW kpi_inventory_turnover AS
WITH consumption AS (
    SELECT
        material_key,
        plant_key,
        -sum(signed_qty)                                     AS consumption_qty_12m,
        -sum(signed_amount)                                  AS consumption_value_12m,
        -COALESCE(sum(signed_qty) FILTER (
            WHERE posting_date > getvariable('analysis_date') - 90), 0) AS consumption_qty_90d,
        max(posting_date)                                    AS last_issue_date
    FROM fact_goods_movement
    WHERE movement_category = 'issue'
      AND posting_date > getvariable('analysis_date') - INTERVAL 12 MONTH
    GROUP BY ALL
),
avg_stock AS (
    SELECT material_key, plant_key,
           avg(stock_qty) AS avg_stock_qty, avg(stock_value) AS avg_stock_value
    FROM fact_inventory_monthly
    GROUP BY ALL
),
snapshot AS (
    SELECT material_key, plant_key,
           sum(total_qty) AS stock_qty, sum(stock_value) AS stock_value
    FROM fact_inventory_snapshot
    GROUP BY ALL
)
SELECT
    material_key,
    m.description,
    m.material_type,
    plant_key,
    sn.stock_qty,
    round(sn.stock_value, 2)                                   AS stock_value,
    COALESCE(c.consumption_qty_12m, 0)                         AS consumption_qty_12m,
    round(COALESCE(c.consumption_value_12m, 0), 2)             AS consumption_value_12m,
    round(a.avg_stock_value, 2)                                AS avg_stock_value,
    round(COALESCE(c.consumption_value_12m, 0) / NULLIF(a.avg_stock_value, 0), 2) AS turnover,
    round(sn.stock_qty / NULLIF(COALESCE(c.consumption_qty_90d, 0) / 90.0, 0), 1) AS coverage_days,
    c.last_issue_date
FROM snapshot AS sn
JOIN dim_material AS m USING (material_key)
LEFT JOIN consumption AS c USING (material_key, plant_key)
LEFT JOIN avg_stock AS a USING (material_key, plant_key);

CREATE OR REPLACE VIEW kpi_inventory_turnover_by_type AS
SELECT
    material_type,
    count(*)                                                       AS material_plants,
    round(sum(stock_value), 2)                                     AS stock_value,
    round(sum(consumption_value_12m), 2)                           AS consumption_value_12m,
    round(sum(consumption_value_12m) / NULLIF(sum(avg_stock_value), 0), 2) AS turnover,
    round(365 * sum(avg_stock_value) / NULLIF(sum(consumption_value_12m), 0), 0) AS days_of_inventory
FROM kpi_inventory_turnover
GROUP BY ALL
ORDER BY turnover DESC;

-- ABC (value) x XYZ (demand variability) per material, all plants together.
--   ABC: sort by 12-month consumption value; A while the cumulative share before
--        the item is < A limit, B while < B limit, C otherwise (and no consumption).
--   XYZ: coefficient of variation of the 12 monthly quantities (zeros included).
CREATE OR REPLACE VIEW kpi_abc_xyz AS
WITH months AS (
    SELECT DISTINCT year_month
    FROM dim_date
    WHERE "date" BETWEEN getvariable('period_start') AND getvariable('analysis_date')
),
monthly AS (
    SELECT material_key, strftime(posting_date, '%Y-%m') AS year_month,
           -sum(signed_qty) AS qty, -sum(signed_amount) AS value
    FROM fact_goods_movement
    WHERE movement_category = 'issue'
    GROUP BY ALL
),
grid AS (
    SELECT m.material_key, mo.year_month,
           COALESCE(x.qty, 0) AS qty, COALESCE(x.value, 0) AS value
    FROM dim_material AS m
    CROSS JOIN months AS mo
    LEFT JOIN monthly AS x
           ON x.material_key = m.material_key AND x.year_month = mo.year_month
),
stats AS (
    SELECT material_key,
           sum(value)                     AS annual_value,
           sum(qty)                       AS annual_qty,
           avg(qty)                       AS mean_monthly_qty,
           stddev_pop(qty)                AS std_monthly_qty,
           count(*) FILTER (WHERE qty > 0) AS months_with_demand
    FROM grid
    GROUP BY ALL
),
ranked AS (
    SELECT *,
           annual_value / NULLIF(sum(annual_value) OVER (), 0) AS value_share,
           sum(annual_value) OVER (ORDER BY annual_value DESC, material_key
                                   ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
               / NULLIF(sum(annual_value) OVER (), 0)          AS cum_share_before,
           std_monthly_qty / NULLIF(mean_monthly_qty, 0)        AS cv
    FROM stats
)
SELECT
    r.material_key,
    m.description,
    m.material_type,
    round(r.annual_value, 2)               AS annual_value,
    r.annual_qty,
    round(r.value_share, 4)                AS value_share,
    round(COALESCE(r.cum_share_before, 0) + r.value_share, 4) AS cum_share,
    r.months_with_demand,
    round(r.cv, 3)                         AS cv,
    CASE
        WHEN r.annual_value <= 0 THEN 'C'
        WHEN COALESCE(r.cum_share_before, 0) < getvariable('abc_a') THEN 'A'
        WHEN COALESCE(r.cum_share_before, 0) < getvariable('abc_b') THEN 'B'
        ELSE 'C'
    END                                    AS abc_class,
    CASE
        WHEN r.cv IS NULL THEN 'Z'
        WHEN r.cv <= getvariable('xyz_x') THEN 'X'
        WHEN r.cv <= getvariable('xyz_y') THEN 'Y'
        ELSE 'Z'
    END                                    AS xyz_class
FROM ranked AS r
JOIN dim_material AS m USING (material_key)
ORDER BY r.annual_value DESC, r.material_key;

-- Slow-moving stock: stock on hand and no consumption in the last N days.
CREATE OR REPLACE VIEW kpi_slow_moving AS
SELECT
    t.material_key,
    t.description,
    t.material_type,
    t.plant_key,
    t.stock_qty,
    t.stock_value,
    t.last_issue_date,
    date_diff('day', t.last_issue_date, getvariable('analysis_date')) AS days_since_last_issue
FROM kpi_inventory_turnover AS t
WHERE t.stock_qty > 0
  AND (t.last_issue_date IS NULL
       OR t.last_issue_date < getvariable('analysis_date')
                              - CAST(getvariable('slow_moving_days') AS INTEGER))
ORDER BY t.stock_value DESC;

CREATE OR REPLACE VIEW kpi_overview AS
SELECT
    (SELECT count(*) FROM fact_purchase_item WHERE is_due)                     AS po_lines_due,
    (SELECT round(avg(CAST(otif AS INTEGER)), 4) FROM fact_purchase_item WHERE is_due) AS otif_rate,
    (SELECT round(avg(lead_time_days), 1) FROM fact_purchase_item
      WHERE first_gr_date IS NOT NULL)                                          AS avg_lead_days,
    (SELECT round(sum(net_value), 2) FROM fact_purchase_item)                  AS purchase_value,
    (SELECT round(sum(stock_value), 2) FROM fact_inventory_snapshot)           AS stock_value,
    (SELECT round(sum(consumption_value_12m) / NULLIF(sum(avg_stock_value), 0), 2)
       FROM kpi_inventory_turnover)                                            AS turnover,
    (SELECT round(sum(stock_value), 2) FROM kpi_slow_moving)                   AS slow_moving_value,
    (SELECT round(sum(stock_value) / NULLIF((SELECT sum(stock_value)
                                             FROM fact_inventory_snapshot), 0), 4)
       FROM kpi_slow_moving)                                                   AS slow_moving_share,
    (SELECT count(*) FROM kpi_abc_xyz WHERE abc_class = 'A')                   AS a_items,
    (SELECT count(*) FROM dim_material)                                        AS materials;
