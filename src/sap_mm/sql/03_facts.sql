-- =============================================================================
-- 03_facts.sql - fact tables
--   fact_goods_movement      grain: material document line (MSEG)
--   fact_purchase_item       grain: purchase order item (EKPO), with delivery outcome
--   fact_inventory_snapshot  grain: material / plant / storage location (MARD) as of today
--   fact_inventory_monthly   grain: material / plant / month-end, rebuilt from movements
-- =============================================================================

CREATE OR REPLACE TABLE fact_goods_movement AS
SELECT
    g.material_doc,
    g.material_doc_year,
    g.material_doc_item,
    CAST(strftime(g.posting_date, '%Y%m%d') AS INTEGER) AS date_key,
    g.posting_date,
    g.material                AS material_key,
    g.plant                   AS plant_key,
    g.storage_location,
    g.supplier                AS supplier_key,
    g.po_number,
    g.po_item,
    g.movement_type,
    CASE
        WHEN g.movement_type = '101' THEN 'receipt'
        WHEN g.movement_type = '122' THEN 'return_to_vendor'
        WHEN g.movement_type IN ('201', '261') THEN 'issue'
        WHEN g.movement_type = '561' THEN 'initial_stock'
        ELSE 'other'
    END                       AS movement_category,
    g.signed_qty,
    g.signed_amount
FROM stg_goods_movement AS g
-- Lines for materials missing from MARA cannot be valued or classified: they
-- are reported by the data-quality checks and left out here.
JOIN dim_material AS m ON m.material_key = g.material
WHERE g.posting_date <= getvariable('analysis_date');

CREATE OR REPLACE TABLE fact_purchase_item AS
WITH due AS (
    SELECT po_number, po_item, min(delivery_date) AS due_date
    FROM stg_schedule_line
    GROUP BY ALL
),
gr AS (
    SELECT
        f.po_number,
        f.po_item,
        min(f.posting_date) FILTER (WHERE f.movement_type = '101') AS first_gr_date,
        max(f.posting_date) FILTER (WHERE f.movement_type = '101') AS last_gr_date,
        count(*) FILTER (WHERE f.movement_type = '101')            AS gr_count,
        sum(f.signed_qty)                                          AS received_qty,
        sum(f.signed_qty) FILTER (
            WHERE f.posting_date <= d.due_date + CAST(getvariable('grace_days') AS INTEGER)
        )                                                          AS received_by_due_qty
    FROM fact_goods_movement AS f
    JOIN due AS d USING (po_number, po_item)
    WHERE f.movement_type IN ('101', '122')
    GROUP BY ALL
),
base AS (
    SELECT
        i.po_number,
        i.po_item,
        h.supplier                                   AS supplier_key,
        i.material                                   AS material_key,
        i.plant                                      AS plant_key,
        h.purchasing_group,
        h.order_date,
        d.due_date,
        CAST(strftime(h.order_date, '%Y%m%d') AS INTEGER) AS order_date_key,
        CAST(strftime(d.due_date, '%Y%m%d') AS INTEGER)   AS due_date_key,
        i.ordered_qty,
        i.net_price,
        i.net_value,
        i.delivery_completed,
        gr.first_gr_date,
        gr.last_gr_date,
        COALESCE(gr.gr_count, 0)                     AS gr_count,
        COALESCE(gr.received_qty, 0)                 AS received_qty,
        COALESCE(gr.received_by_due_qty, 0)          AS received_by_due_qty,
        mp.planned_delivery_days
    FROM stg_po_item AS i
    JOIN stg_po_header AS h USING (po_number)
    JOIN due AS d USING (po_number, po_item)
    LEFT JOIN gr USING (po_number, po_item)
    LEFT JOIN stg_material_plant AS mp
           ON mp.material = i.material AND mp.plant = i.plant
)
SELECT
    *,
    due_date <= getvariable('analysis_date')                         AS is_due,
    date_diff('day', order_date, due_date)                           AS planned_lead_days,
    date_diff('day', order_date, first_gr_date)                      AS lead_time_days,
    date_diff('day', due_date, first_gr_date)                        AS delay_days,
    first_gr_date IS NOT NULL
        AND first_gr_date <= due_date + CAST(getvariable('grace_days') AS INTEGER)
                                                                     AS on_time,
    received_qty >= getvariable('in_full_tolerance') * ordered_qty   AS in_full,
    received_by_due_qty >= getvariable('in_full_tolerance') * ordered_qty
        AND received_qty >= getvariable('in_full_tolerance') * ordered_qty AS otif
FROM base;

CREATE OR REPLACE TABLE fact_inventory_snapshot AS
SELECT
    s.material                                   AS material_key,
    s.plant                                      AS plant_key,
    s.storage_location,
    s.unrestricted_qty,
    s.quality_inspection_qty,
    s.blocked_qty,
    s.unrestricted_qty + s.quality_inspection_qty + s.blocked_qty AS total_qty,
    v.unit_price,
    (s.unrestricted_qty + s.quality_inspection_qty + s.blocked_qty) * v.unit_price AS stock_value
FROM stg_stock AS s
JOIN dim_material AS m ON m.material_key = s.material
LEFT JOIN stg_valuation AS v ON v.material = s.material AND v.plant = s.plant;

-- Month-end stock is rebuilt by accumulating every movement up to that day
-- (the dataset starts with a 561 opening balance, so the history is complete).
CREATE OR REPLACE TABLE fact_inventory_monthly AS
WITH month_ends AS (
    SELECT "date" AS month_end, year_month
    FROM dim_date
    WHERE is_month_end
      AND "date" BETWEEN getvariable('period_start') AND getvariable('analysis_date')
),
material_plants AS (
    SELECT DISTINCT material_key, plant_key FROM fact_goods_movement
)
SELECT
    mp.material_key,
    mp.plant_key,
    me.year_month,
    me.month_end,
    COALESCE(sum(f.signed_qty), 0)                             AS stock_qty,
    COALESCE(sum(f.signed_qty), 0) * any_value(v.unit_price)   AS stock_value
FROM material_plants AS mp
CROSS JOIN month_ends AS me
LEFT JOIN fact_goods_movement AS f
       ON f.material_key = mp.material_key
      AND f.plant_key = mp.plant_key
      AND f.posting_date <= me.month_end
LEFT JOIN stg_valuation AS v
       ON v.material = mp.material_key AND v.plant = mp.plant_key
GROUP BY ALL;
